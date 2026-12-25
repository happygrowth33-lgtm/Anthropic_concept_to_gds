# After clock_tree_synthesis and the first placement: the delays once more for the places as they are now, then the repair of the ways, of hold also at SS and FF.
cs_apply [cs_run {TT}]
estimate_parasitics -placement
repair_timing_helper
# a fault in this extra step shall not cost the half hour of the tree: it is reported, and hold.tcl measures all corners behind the run anyway
source /proj/flow/corner_hold.tcl; if {[catch { corner_hold {SS FF} 12 } text]} { puts "corner_hold: ERROR $text" }
detailed_placement_helper -quiet
check_placement -placeable -verbose
estimate_parasitics -placement
report_metrics 4 "cts balanced"
