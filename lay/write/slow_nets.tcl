# Nets with pins over the limit of slew on the finished layout with its extracted wires: driver, sinks, size, loads by report_net
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 6_final.odb
read_spef $::env(RESULTS_DIR)/6_final.spef
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set d [$net getFirstOutput]; if {$d eq "NULL"} continue
  set worst 0; set n 0
  foreach t [$net getITerms] { if {$t eq $d} continue; incr n; set s [get_property [get_pins [[$t getInst] getName]/[[$t getMTerm] getName]] slew_max]; if {[string is double -strict $s] && $s > $worst} { set worst $s } }
  if {$worst <= $::env(LIM)} continue
  set bb [$net getTermBBox]; set di [$d getInst]; set ib [$di getBBox]
  puts "[report_net -digits 1 [$net getName]]"
  puts "RESULT [format %.0f $worst] ps [$net getName] <- [$di getName] [[$di getMaster] getName] sinks $n box [expr {([$bb xMax]-[$bb xMin])/$u}]x[expr {([$bb yMax]-[$bb yMin])/$u}] at [expr {[$ib xMin]/$u}],[expr {[$ib yMin]/$u}] type [$net getSigType]"
}
exit
