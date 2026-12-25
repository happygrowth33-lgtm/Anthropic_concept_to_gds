# Edges at the output pins of a block (port_buffers.tcl: no report of the flow shows them); LOADS in fF. STAGE=6_final.odb takes the extracted wires, an earlier one estimates
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
if {$::env(STAGE) eq "6_final.odb"} { read_spef $::env(RESULTS_DIR)/6_final.spef } else { source $::env(PLATFORM_DIR)/setRC.tcl; estimate_parasitics -placement }
source /ports/port_buffers.tcl
foreach l $::env(LOADS) {
  set_load $l [all_outputs]; puts "RESULT load $l fF"; port_edges 100; port_edges 160; port_edges 320
  array unset n
  foreach p [all_outputs] { set v [get_property $p slew_max]; if {[string is double -strict $v] && $v > $::env(OVER)} { set k [regsub -all {\[\d+\]} [get_full_name $p] ""]; if {![info exists n($k)]} { set n($k) {0 0} }; lassign $n($k) c w; set n($k) [list [expr {$c + 1}] [expr {max($w, $v)}]] } }
  foreach k [lsort [array names n]] { puts "RESULT $l fF over $::env(OVER) ps: $k [lindex $n($k) 0] pins, worst [format %.0f [lindex $n($k) 1]]" }
}
exit
