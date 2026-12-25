# npu_strip has no cells: a step that places, repairs or routes cells writes the database as it is and ends. Hooks are called by
# source_step_tcl, whose argument says which step this is.
for {set i 1} {$i <= [info level]} {incr i} { set l [info level $i]; if {[lindex $l 0] eq "source_step_tcl"} { set pass_step [lindex $l 2] } }
set pass_name [dict get {GLOBAL_PLACE 3_3_place_gp RESIZE 3_4_place_resized DETAIL_PLACE 3_5_place_dp CTS 4_1_cts GLOBAL_ROUTE 5_1_grt FILLCELL 5_3_fillcell} $pass_step]
puts "npu_strip: nothing to do in $pass_step"
if {$pass_step eq "CTS"} { set_propagated_clock [all_clocks] }
if {$pass_step eq "GLOBAL_ROUTE"} { close [open $::env(RESULTS_DIR)/route.guide w] }
orfs_write_db $::env(RESULTS_DIR)/$pass_name.odb
exit 0
