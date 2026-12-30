set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong design"}
set dst $::env(BRANCH_PLAN)
set tech [ord::get_db_tech]
for {set i 1} {$i<=7} {incr i} {set layer(M$i) [$tech findLayer M$i]}
proc groups {file} {
    set h [open $file r]
    gets $h header
    set group {}
    while {[gets $h line]>=0} {
        set row [split $line "\t"]
        if {[llength $row]!=9} {error "incomplete row"}
        dict lappend group [lindex $row 0] [lrange $row 1 end]
    }
    close $h
    return $group
}
set baseline [groups $dst/original.tsv]
set planned [groups $dst/trial.tsv]
set lead clknet_1_0_0_clk_regs
set tail clk_edge_a_repeated
set id clk_edge_a_split
set net [$db findNet $lead]
if {[$db findNet $tail] ne "NULL" || [$db findInst $id] ne "NULL" ||
    [$net getWire] ne "NULL" || [$net getSigType] ni {SIGNAL CLOCK} || [llength [$net getBTerms]]} {error "unexpected connectivity"}
set pins {}
foreach term [$net getITerms] {lappend pins "[[$term getInst] getName]/[[$term getMTerm] getName]"}
if {[lsort $pins] ne {clkbuf_1_0_0_clk_regs/Y clkbuf_3_0_0_clk_regs/A clkbuf_3_1_0_clk_regs/A clkbuf_3_2_0_clk_regs/A clkbuf_3_3_0_clk_regs/A}} {error "clock changed"}
set old {}
foreach g [$net getGuides] {
    set box [$g getBox]
    lappend old [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
}
if {[lsort $old] ne [lsort [dict get $baseline $lead]] || [dict size $baseline]!=1 || [dict size $planned]!=2} {error "guide mismatch"}
set file [open $dst/cell.txt]
lassign [gets $file] lib x y orient
close $file
if {![regexp {^BUFx(2|3|4|6f|8|10)_ASAP7_75t_R$} $lib] || $orient ni {MY R180}} {error "invalid cell"}
set master [[ord::get_db] findMaster $lib]
set sink [[$db findInst clkbuf_3_2_0_clk_regs] findITerm A]
set inst [odb::dbInst_create $db $master $id]
$inst setOrient $orient
$inst setLocation $x $y
$inst setPlacementStatus PLACED
set after [odb::dbNet_create $db $tail]
$after setSigType [$net getSigType]
$sink disconnect
$sink connect $after
[$inst findITerm A] connect $net
[$inst findITerm Y] connect $after
foreach pin {VDD VSS} {[$inst findITerm $pin] connect [$db findNet $pin]}
foreach name [list $lead $tail] {
    set net [$db findNet $name]
    $net clearGuides
    set taps 0
    foreach row [dict get $planned $name] {
        lassign $row a b t c x y u v
        if {$c || ($t && ($a ne "M1" || $b ne "M2"))} {error "invalid tap $name"}
        set g [odb::dbGuide_create $net $layer($a) $layer($b) [odb::new_Rect $x $y $u $v] $c]
        if {$g eq "NULL"} {error "failed guide $name"}
        $g setIsConnectedToTerm $t
        incr taps $t
    }
    if {$taps!=[llength [$net getITerms]] || $taps!=($name eq $lead?5:2)} {error "tap count"}
}
puts "SPLIT_APPLIED $lib"
