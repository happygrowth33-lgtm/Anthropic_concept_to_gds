source /proj/flow/hbf_wr_cores_pre_cts.tcl
source /proj/flow/clock_plan.tcl
proc tree_after {} {
  tree_ties
  estimate_parasitics -placement
  repair_design -verbose -slew_margin 35 -cap_margin 10
}
