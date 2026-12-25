# Clock tree and the hook behind it on the finished placement, as the flow will do it: what changes in slews, timing, skew
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 3_place.odb
repair_clock_inverters
set_dont_use $::env(DONT_USE_CELLS)
clock_tree_synthesis {*}$::env(ARGS)
set_placement_padding -global -left $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT) -right $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT)
detailed_placement -quiet
estimate_parasitics -placement
set v 0; proc num {} { return "slews [sta::max_slew_violation_count] caps [sta::max_capacitance_violation_count] setup [format %.1f [expr {[sta::worst_slack_cmd max]*1e12}]]" }
puts "RESULT before [num]"
source /work/hbf_wr_cores_post_cts.tcl
puts "RESULT after [num]"
foreach net [[ord::get_db_block] getNets] { if {[$net getSigType] in {POWER GROUND}} continue; set d [$net getFirstOutput]; if {$d eq "NULL"} continue
  if {[string match TIE* [[[$d getInst] getMaster] getName]] && [llength [$net getITerms]] > 2} { puts "RESULT tie net [$net getName] with [expr {[llength [$net getITerms]]-1}] sinks" } }
exit
