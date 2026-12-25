source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 4_1_cts.odb
estimate_parasitics -placement
proc look {t} { puts "RESULT $t setup [format %.1f [expr {[worst_slack -max]}]] hold [format %.1f [worst_slack -min]] slews [sta::max_slew_violation_count] caps [sta::max_capacitance_violation_count]"
  with_output_to_variable s {report_clock_skew}; foreach l [split $s \n] { if {[regexp {latency|skew} $l]} { puts "RESULT   $l" } } }
look before
source /work/hbf_wr_cores_post_cts.tcl
look after
exit
