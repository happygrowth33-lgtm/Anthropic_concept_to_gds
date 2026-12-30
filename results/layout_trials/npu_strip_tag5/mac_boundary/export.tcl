# Set "source_db" to the input path in the calling script. Read in a clean session.
read_db $source_db
set block [ord::get_db_block]
if {[$block getName] ne "mac_tile_fp4_core" || [$block getDbUnitsPerMicron] != 1000} {error "bad checkpoint"}
puts "EXPORT_COUNTS [llength [$block getInsts]] [llength [$block getBTerms]] [llength [$block getNets]]"
set fp [open /work/ports.txt w]
puts $fp "UNITS [$block getDbUnitsPerMicron]"
puts $fp "SIZE [[$block getDieArea] xMax] [[$block getDieArea] yMax]"
set total 0
foreach port [$block getBTerms] {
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
foreach row [$block getRows] {puts $f "[$row getName] [$row getOrigin] [$row getOrient] [$row getSiteCount] [$row getSpacing]"}
close $f
set f [open /work/cells.tsv w]
foreach inst [$block getInsts] {
    set x [$inst getBBox]
    puts $f "[$inst getName] [[$inst getMaster] getName] [$x xMin] [$x yMin] [$x xMax] [$x yMax] [$inst getOrient] [$inst getPlacementStatus]"
}
close $f
write_verilog /work/mac.v
write_abstract_lef -bloat_occupied_layers /work/mac.lef
puts "EXPORT_PINS $total"
set f [open /work/nets.tsv w]
set guides 0
foreach n [$block getNets] {
    set name [$n getName]
    set sig [$n getSigType]
    set nodes {}
    foreach term [$n getITerms] {
        lappend nodes "[[$term getInst] getName]:[[$term getMTerm] getName]"
    }
    foreach term [$n getBTerms] {lappend nodes "port:[$term getName]"}
    set g [$n getGuides]
    set length [llength $g]
    incr guides $length
    puts $f "$name\t$sig\t$length\t[expr {[$n getWire] ne {NULL}}]\t[join [lsort $nodes] { }]"
}
close $f
puts "EXPORT_NETS $guides"
write_guides /work/guides.txt
puts "MAC_EXPORTED"
