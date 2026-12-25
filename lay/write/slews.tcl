# The pins with a slew over the limit on a stage, with driver, fan-out and load of the net: STAGE, N
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
if {[string match *_cts* $::env(STAGE)] || [string match 3_* $::env(STAGE)]} { estimate_parasitics -placement }
set block [ord::get_db_block]; set list {}
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set d [$net getFirstOutput]; if {$d eq "NULL"} continue
  set worst 0; set at ""
  foreach t [$net getITerms] { if {$t eq $d} continue; set s [get_property [get_pins [[$t getInst] getName]/[[$t getMTerm] getName]] slew_max]; if {[string is double -strict $s] && $s > $worst} { set worst $s; set at "[$t getInst]" } }
  if {$worst > 320} { set bb [$net getTermBBox]; lappend list [list $worst [$net getName] [[$d getInst] getName] [[[$d getInst] getMaster] getName] [llength [$net getITerms]] [expr {([$bb xMax]-[$bb xMin])/1000}]x[expr {([$bb yMax]-[$bb yMin])/1000}] [$net getSigType]] }
}
set list [lsort -real -decreasing -index 0 $list]
puts "RESULT nets with a slew over 320 ps: [llength $list]"
foreach l [lrange $list 0 $::env(N)-1] { puts "RESULT $l" }
exit
