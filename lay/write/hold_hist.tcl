# How many ends have how much hold slack on a stage (STAGE): what a larger margin would cost
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
estimate_parasitics -placement
array set h {}
foreach p [find_timing_paths -path_delay min -from [get_clocks clk] -to [get_clocks clk] -group_path_count 60000 -endpoint_path_count 1 -slack_max 70] {
  set k [expr {int(floor([get_property $p slack] / 5.0)) * 5}]; if {[info exists h($k)]} { incr h($k) } else { set h($k) 1 }
}
foreach k [lsort -integer [array names h]] { puts "RESULT hold slack $k .. [expr {$k + 5}] ps: $h($k) ends" }
exit
