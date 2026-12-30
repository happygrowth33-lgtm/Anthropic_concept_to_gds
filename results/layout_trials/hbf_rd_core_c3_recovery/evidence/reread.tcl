read_db /tmp/input.odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_rd_core" || [llength [$b getInsts]]!=169254 || [llength [$b getNets]]!=122563 || [llength [$b getBTerms]]!=6829} {error "wrong checkpoint"}
set file [open /work/actual.tsv w]
foreach i [$b getInsts] {
 puts $file [join [list [$i getName] [[$i getMaster] getName] [$i getPlacementStatus] [$i getOrient] {*}[$i getLocation]] "\t"]
}
close $file
if {$::env(CASE) eq "restored"} {
 check_placement -placeable -verbose
 puts "RELOADED_PLACEMENT_CLEAN"
}
set fp [open /work/cells.tsv w]
foreach n [$b getNets] {
 set pins {}
 foreach p [$n getITerms] {lappend pins "i[[$p getInst] getId]/[[$p getMTerm] getName]"}
 foreach p [$n getBTerms] {lappend pins "p[$p getName]"}
 puts $fp [list [$n getName] [$n getSigType] [lsort $pins]]
}
close $fp
set fp [open /work/instances.tsv w]
foreach i [$b getInsts] {puts $fp [list [$i getId] [$i getName] [[$i getMaster] getName]]}
close $fp
write_verilog /work/chip.v
puts "VALIDATED $::env(CASE)"
