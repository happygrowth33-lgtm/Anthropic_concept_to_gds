# dbSWire lists new boxes first. The checked VDD records are supplied in reverse DEF order.
proc recreate_vdd {filename} {
    set tech [ord::get_db_tech]
    set block [ord::get_db_block]
    set net [$block findNet VDD]
    set original [$net getSWires]
    if {[$net getSigType] ne "POWER" || ![$net isSpecial] || [llength $original]!=1} {error "unexpected VDD"}
    set old [lindex $original 0]
    if {[$old getWireType] ne "ROUTED" || [llength [$old getWires]]!=223050} {error "unexpected VDD input"}
    set new [odb::dbSWire_create $net [$old getWireType]]
    set n 0
    set f [open $filename r]
    while {[gets $f op]>=0} {
        lassign $op kind layer style x y a b
        if {![info exists metal($layer)]} {set metal($layer) [$tech findLayer $layer]}
        switch -- $kind {
            via {
                if {[llength $op]!=6} {error "invalid via record"}
                if {![info exists vias($a)]} {
                    set v [$block findVia $a]
                    if {$v eq "NULL"} {set v [$tech findVia $a]}
                    if {$v eq "NULL" || [[$v getBottomLayer] getName] ne $layer} {error "unexpected via $a"}
                    set vias($a) $v
                }
                set made [odb::dbSBox_create $new $vias($a) $x $y $style]
            }
            metal {
                if {[llength $op]!=7 || $a<=$x || $b<=$y} {error "invalid rectangle"}
                set made [odb::dbSBox_create $new $metal($layer) $x $y $a $b $style]
            }
            default {error "unexpected object"}
        }
        if {$made eq "NULL"} {error "failed to create VDD shape $n"}
        incr n
    }
    close $f
    if {$n!=223050 || [llength [$new getWires]]!=$n} {error "incomplete replacement"}
    odb::dbSWire_destroy $old
    if {[llength [$net getSWires]]!=1} {error "unexpected wire count"}
    puts "VDD_REBUILT $n"
}
recreate_vdd /tmp/inputs/boxes.txt
