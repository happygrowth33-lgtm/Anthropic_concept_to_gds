# Validate the physical database in a new session. The RC-only approximation
# has three different nets and must never enter this flow.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
source $plat/liberty_suppressions.tcl
set libs [lsort [glob /tmp/libs/*.blib]]
if {[llength $libs]!=6} {error "wrong TT/PE library set"}
foreach lib $libs {read_liberty $lib}
read_db /tmp/mac/tag5.odb
read_sdc /tmp/mac/mac.sdc
source $plat/setRC.tcl
set_routing_layers -signal M2-M7 -clock M4-M7
set b [ord::get_db_block]
if {[$b getName] ne "mac_tile_fp4_core" || [llength [$b getInsts]]!=56129 ||
    [llength [$b getBTerms]]!=6697 || [llength [$b getNets]]!=50251 ||
    [llength [all_clocks]]!=2 || [$b getDbUnitsPerMicron]!=1000} {error "unexpected MAC checkpoint"}
foreach bus {seg_tag y_tag} {
    for {set i 0} {$i<8} {incr i} {
        set port [$b findBTerm [format {%s[%d]} $bus $i]]
        if {($port eq "NULL")!=($i>=5)} {error "wrong pin $bus $i"}
    }
}
set pes {}
foreach inst [$b getInsts] {
    if {[[$inst getMaster] getName] ne "pe_group_fp4"} {continue}
    set box [$inst getBBox]
    if {[$box xMin]!=8640 || [$box xMax]!=397872 || [$box yMax]-[$box yMin]!=743040 ||
        [$inst getOrient] ne "R0"} {error "PE location [$inst getName]"}
    lappend pes [$box yMin]
}
if {[lsort -integer $pes] ne {3072 747456 1491840 2236224}} {error "PE rows $pes"}
set guides 0
set ng 0
set fixed {}
set missing {}
foreach n [$b getNets] {
    set nr [llength [$n getGuides]]
    incr guides $nr
    if {$nr} {incr ng}
    if {[$n getSigType] in {POWER GROUND}} {continue}
    if {[$n getWire] ne "NULL"} {
        lappend fixed [$n getName]
        if {$nr || [llength [$n getITerms]]!=2 || [llength [$n getBTerms]]} {error "fixed wire [$n getName]"}
    } elseif {!$nr && [llength [$n getITerms]]+[llength [$n getBTerms]]>1} {
        lappend missing [$n getName]
    }
}
if {[lsort $fixed] ne {mac_hidden_seg_tag_5 mac_hidden_seg_tag_6 mac_hidden_seg_tag_7}} {error "tie wires $fixed"}
foreach i {5 6 7} {
    set inst [$b findInst mac_tag_tie_$i]
    if {[$inst getPlacementStatus] ne "LOCKED" ||
        [[$inst findITerm L] getNet] ne [$b findNet mac_hidden_seg_tag_$i]} {error "tie $i"}
    foreach rail {VDD VSS} {
        set t [$inst findITerm $rail]
        if {![$t isSpecial] || [$t getNet] ne [$b findNet $rail]} {error "power pin $i $rail"}
    }
}
puts "MAC_GUIDES $ng $guides fixed=[llength $fixed] unaccounted=[llength $missing]"
if {$guides!=458427 || $ng!=47858 || [llength $missing]} {error "guides mismatch [lrange $missing 0 9]"}
set fp [open /work/ports.txt w]
puts $fp "UNITS [$b getDbUnitsPerMicron]"
puts $fp "SIZE [[$b getDieArea] xMax] [[$b getDieArea] yMax]"
set total 0
foreach port [$b getBTerms] {
    if {[$port getSigType] in {POWER GROUND}} {continue}
    set found 0
    foreach pin [$port getBPins] {
        foreach r [$pin getBoxes] {
            puts $fp "PORT [$port getName] [$port getIoType] [[$r getTechLayer] getName] [$r xMin] [$r yMin] [$r xMax] [$r yMax]"
            incr found
        }
    }
    if {!$found} {error "unplaced [$port getName]"}
    incr total
}
puts $fp "DONE $total"
close $fp
set f [open /work/rows.tsv w]
foreach row [$b getRows] {puts $f "[$row getName] [$row getOrigin] [$row getOrient] [$row getSiteCount] [$row getSpacing]"}
close $f
set f [open /work/cells.tsv w]
foreach inst [$b getInsts] {
    set x [$inst getBBox]
    puts $f "[$inst getName] [[$inst getMaster] getName] [$x xMin] [$x yMin] [$x xMax] [$x yMax] [$inst getOrient] [$inst getPlacementStatus]"
}
close $f
puts "MAC_INPUT_OK 56129 6697 50251 4 2"
flush stdout
