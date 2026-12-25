# Trial of hbf_dat_post_grt.tcl on a finished global routing; nothing is written into the results
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input 5_1_grt.odb
set_dont_use $::env(DONT_USE_CELLS)
set_placement_padding -global -left $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT) -right $::env(CELL_PAD_IN_SITES_DETAIL_PLACEMENT)
set allow_congestion -allow_congestion
# in the flow the router has been called with -allow_congestion in the same session and remembers it
global_route -start_incremental -allow_congestion
global_route -end_incremental -allow_congestion
estimate_parasitics -global_routing
proc write_guides {f} { puts "guides would go to $f" }
source $::env(HOOK)
exit
