# Read back placed database and check all boundary pin directions and coordinates.
set child $::env(BLOCK)
read_db /tmp/input/4_cts.odb
set b [ord::get_db_block]
if {[$b getName] ne $child} {error "wrong block"}
check_placement -verbose
set f [open /tmp/out/reloaded.tsv w]
puts $f "pin\tdir\ttype\tlayer\txlo\tylo\txhi\tyhi"
foreach term [$b getBTerms] {
    if {![llength [$term getBPins]]} {error "missing geometry"}
    foreach p [$term getBPins] {
        foreach s [$p getBoxes] {
            puts $f "[$term getName]\t[$term getIoType]\t[$term getSigType]\t[[$s getTechLayer] getName]\t[$s xMin]\t[$s yMin]\t[$s xMax]\t[$s yMax]"
        }
    }
}
close $f
puts "REOPENED $child [llength [$b getInsts]] [llength [$b getBTerms]]"
