set leaf $::env(RAM_EXTRA)
set db [ord::get_db_block]
set base [groups $leaf/original.tsv]
set trial [groups $leaf/trial.tsv]
if {[dict size $base]!=2 || [dict size $trial]!=4} {error "wrong leaves"}
foreach name [dict keys $base] {
    set net [$db findNet $name]
    if {[$net getWire] ne "NULL" || [llength [$net getITerms]]!=5} {error "unexpected driver"}
    set old {}
    foreach g [$net getGuides] {
        set bx [$g getBox]
        lappend old [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$bx xMin] [$bx yMin] [$bx xMax] [$bx yMax]]
    }
    if {[lsort $old] ne [lsort [dict get $base $name]]} {error "source guides $name"}
}
set f [open $leaf/add.tsv]
set count 0
while {[gets $f line]>=0} {
    lassign [split $line "\t"] name child endpoint id model x y o a b gy
    set net [$db findNet $name]
    set pin [[$db findInst $endpoint] findITerm clk]
    if {[$pin getNet] ne $net || [$db findInst $id] ne "NULL" || [$db findNet $child] ne "NULL"} {error "wrong leaf $name"}
    set gate [odb::dbInst_create $db [[ord::get_db] findMaster $model] $id]
    $gate setOrient $o
    $gate setLocation $x $y
    $gate setPlacementStatus PLACED
    foreach rail {VDD VSS} {[$gate findITerm $rail] connect [$db findNet $rail]}
    set output [odb::dbNet_create $db $child]
    $output setSigType [$net getSigType]
    $pin disconnect
    $pin connect $output
    [$gate findITerm A] connect $net
    [$gate findITerm Y] connect $output
    foreach port {A Y} tap [list $a $b] {
        lassign [[$gate findITerm $port] getAvgXY] ok xx yy
        if {!$ok || $xx/570!=$tap/570 || $yy/570!=$gy/570} {error "bad access $id/$port at $xx $yy need $tap $gy"}
    }
    incr count
}
close $f
if {$count!=2} {error "bad insertions"}
dict for {name guides} $trial {
    set net [$db findNet $name]
    $net clearGuides
    set taps 0
    foreach row $guides {
        lassign $row a b t c x y u v
        if {$c} {error "congested"}
        set obj [odb::dbGuide_create $net $layer($a) $layer($b) [odb::new_Rect $x $y $u $v] $c]
        $obj setIsConnectedToTerm $t
        incr taps $t
    }
    if {$taps!=[llength [$net getITerms]]} {error "pin mismatch"}
}
puts "SRAM_INSERTED $count"
