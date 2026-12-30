# Read only. Collect the pin graph and legal rows of the placed parity cone.
set stem $::env(STEM)
read_db /tmp/in/$stem.odb
set db [ord::get_db_block]
if {[$db getName] ne "hbf_base_die_ch" || [$db getDbUnitsPerMicron]!=1000} {error "wrong block or units"}
set f [open /tmp/out/terminals.tsv w]
puts $f "net\ttype\tdir\tinstance\tmaster\tpin\tx\ty"
set g [open /tmp/out/cells.tsv w]
puts $g "inst\tmaster\tstatus\torient\tx0\ty0\tx1\ty1"
set h [open /tmp/out/rows.tsv w]
puts $h "row\tx0\ty0\tx1\ty1\torient\tpitch"
set nets {}
foreach inst [$db getInsts] {
    set b [$inst getBBox]
    set name [$inst getName]
    puts $g "$name\t[[$inst getMaster] getName]\t[$inst getPlacementStatus]\t[$inst getOrient]\t[$b xMin]\t[$b yMin]\t[$b xMax]\t[$b yMax]"
    if {[regexp {^(_(256[6-8][0-9]|16469|1503[23]|25528|2569[3-5]|25771|258[23]1|162(04|08|09|17|35)|1404[23]|25126|25520|14892|17563)_|wire(447|453|456|489)$|u_sbreg\.|u_rst_ch\.)} $name]} {
        foreach p [$inst getITerms] {
            set n [$p getNet]
            if {$n ne "NULL" && [$n getSigType] ni {POWER GROUND}} {
                dict set nets [$n getName] $n
            }
        }
    }
}
close $g
foreach row [$db getRows] {
    set b [$row getBBox]
    puts $h "[$row getName]\t[$b xMin]\t[$b yMin]\t[$b xMax]\t[$b yMax]\t[$row getOrient]\t[[$row getSite] getWidth]"
}
close $h
set orphan 0
foreach net [$db getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    if {[llength [$net getITerms]]+[llength [$net getBTerms]]<=1} {
        incr orphan
        dict set nets [$net getName] $net
        puts "SPARSE [$net getName] [llength [$net getITerms]] [llength [$net getBTerms]]"
    }
}
dict for {name net} $nets {
    foreach t [$net getITerms] {
        set inst [$t getInst]
        lassign [$t getAvgXY] ok x y
        if {!$ok} {error "no pin coordinate on $name"}
        puts $f "$name\tI\t[[$t getMTerm] getIoType]\t[$inst getName]\t[[$inst getMaster] getName]\t[[$t getMTerm] getName]\t$x\t$y"
    }
    foreach t [$net getBTerms] {
        set b [$t getBBox]
        puts $f "$name\tB\t[$t getIoType]\t-\t-\t[$t getName]\t[expr {([$b xMin]+[$b xMax])/2}]\t[expr {([$b yMin]+[$b yMax])/2}]"
    }
}
close $f
puts "CONE_OK $stem insts=[llength [$db getInsts]] nets=[dict size $nets] sparse=$orphan"
# An STA "floating" warning may refer to special supply nets. Count actual
# power terminal bindings separately, without creating any new connections.
foreach key {VDD VSS} {
    set n [$db findNet $key]
    if {$n eq "NULL"} {error "missing supply $key"}
    set bounds 0
    foreach p [$n getBTerms] {incr bounds [llength [$p getBPins]]}
    puts "RAIL $key [$n getSigType] [llength [$n getITerms]] $bounds [llength [$n getSWires]]"
}
set issues 0
set groups {}
foreach i [$db getInsts] {
    foreach k [$i getITerms] {
        set p [$k getMTerm]
        if {[$p getSigType] ni {POWER GROUND}} {continue}
        set n [$k getNet]
        if {$n eq "NULL" || [$n getSigType] ne [$p getSigType]} {
            if {$issues<6} {puts "RAIL_CHECK [$i getName] [[$i getMaster] getName] [$p getName] [$p getSigType]"}
            dict incr groups [[$i getMaster] getName]
            incr issues
        }
    }
}
puts "RAIL_MISSING $issues [dict size $groups]"
