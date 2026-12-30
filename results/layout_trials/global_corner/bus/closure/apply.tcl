# Apply a bounded list of cuts and insertions to a copy of the GRT DB.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong design"}
set dst $::env(EDGE_DEST)
set tech [ord::get_db_tech]
set master [[ord::get_db] findMaster BUFx2_ASAP7_75t_R]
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
set base [groups $dst/original.tsv]
set plan [groups $dst/trial.tsv]
set start [llength [$db getInsts]]
set count [llength [$db getNets]]
dict for {name expected} $base {
    set net [$db findNet $name]
    if {[$net getWire] ne "NULL" || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]] || [$net getSigType] ne "SIGNAL"} {error "unsuitable $name"}
    set got {}
    foreach g [$net getGuides] {
        set b [$g getBox]
        lappend got [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
    }
    if {[lsort $got] ne [lsort $expected]} {error "guide mismatch $name"}
}
write_verilog -sort -include_pwr_gnd $dst/before.v
set h [open $dst/changes.tsv r]
set cuts 0
set adds 0
set touched {}
set create {}
while {[gets $h line]>=0} {
    set fields [split $line "\t"]
    lassign $fields op name driver target
    set net [$db findNet $name]
    set src [[$db findInst $driver] findITerm Y]
    set dstpin [[$db findInst $target] findITerm A]
    if {[$src getNet] ne $net || ![dict exists $base $name] || [dict exists $touched $name]} {error "input mismatch $name"}
    dict set touched $name 1
    dict set create $name 1
    if {$op eq "CUT"} {
        lassign [lrange $fields 4 end] id out
        set inst [$db findInst $id]
        set drop [$db findNet $out]
        if {[llength $fields]!=6 || [$inst isFixed] || [$inst getMaster] ne $master || ![regexp {^hold\d+$} $id] || ![dict exists $base $out] || [dict exists $touched $out]} {error "unexpected cut $id"}
        if {[[$inst findITerm A] getNet] ne $net || [[$inst findITerm Y] getNet] ne $drop || [$dstpin getNet] ne $drop} {error "cut mismatch $id"}
        $dstpin disconnect
        $dstpin connect $net
        odb::dbInst_destroy $inst
        if {[llength [$drop getITerms]]} {error "other loads on $out"}
        odb::dbNet_destroy $drop
        dict set touched $out 1
        incr cuts
    } elseif {$op eq "ADD"} {
        if {[$dstpin getNet] ne $net || [llength $fields]<5} {error "wrong target $target"}
        $dstpin disconnect
        set prev $net
        foreach stage [lrange $fields 4 end] {
            lassign [split $stage ,] id next x y orient
            if {[$db findInst $id] ne "NULL" || [$db findNet $next] ne "NULL" || $orient ni {MX R0}} {error "bad stage $id"}
            set inst [odb::dbInst_create $db $master $id]
            $inst setOrient $orient
            $inst setLocation $x $y
            $inst setPlacementStatus PLACED
            [$inst findITerm A] connect $prev
            foreach pin {VDD VSS} {[$inst findITerm $pin] connect [$db findNet $pin]}
            set prev [odb::dbNet_create $db $next]
            $prev setSigType SIGNAL
            [$inst findITerm Y] connect $prev
            dict set create $next 1
            incr adds
        }
        $dstpin connect $prev
    } else {error "unknown change $op"}
}
close $h
if {[lsort [dict keys $touched]] ne [lsort [dict keys $base]] || [lsort [dict keys $create]] ne [lsort [dict keys $plan]]} {error "inconsistent change list"}
dict for {name rows} $plan {
    set net [$db findNet $name]
    if {[llength [$net getITerms]]!=2 || [$net getWire] ne "NULL"} {error "connectivity $name"}
    $net clearGuides
    set taps 0
    foreach row $rows {
        lassign $row a b t c x y u v
        if {$c || ($t && ($a ne "M1" || $b ne "M2"))} {error "invalid access $name"}
        set g [odb::dbGuide_create $net $layer($a) $layer($b) [odb::new_Rect $x $y $u $v] $c]
        if {$g eq "NULL"} {error "guide creation $name"}
        $g setIsConnectedToTerm $t
        incr taps $t
    }
    if {$taps!=2} {error "taps $name"}
}
if {$start+$adds-$cuts!=[llength [$db getInsts]] || $count+$adds-$cuts!=[llength [$db getNets]]} {error "accounting"}
puts "EDGE_APPLIED $cuts $adds [dict size $plan]"
check_placement -verbose
puts "BUS_DPL_OK"
write_db $dst/short.odb
puts "BUS_SAVED"
