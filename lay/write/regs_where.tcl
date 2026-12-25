# Registers of one kind on a stage: how many, where (x and y: least, median, most). STAGE, MIN: only kinds whose registers stand more than MIN um apart, or WHAT patterns
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
array set X {}; array set Y {}
foreach i [$block getInsts] {
  if {![string match DFF* [[$i getMaster] getName]]} continue
  set k [regsub -all {\d+} [regsub {\$_[A-Z_0-9]+$} [string map {\\ {}} [$i getName]] ""] "#"]; set b [$i getBBox]
  lappend X($k) [expr {[$b xMin] / double($u)}]; lappend Y($k) [expr {[$b yMin] / double($u)}]
}
foreach k [lsort [array names X]] {
  set x [lsort -real $X($k)]; set y [lsort -real $Y($k)]; set n [llength $x]; set m [expr {$n / 2}]
  puts "RESULT [format {%-52s %5d  x %6.1f %6.1f %6.1f  y %6.1f %6.1f %6.1f} $k $n [lindex $x 0] [lindex $x $m] [lindex $x end] [lindex $y 0] [lindex $y $m] [lindex $y end]]"
}
exit
