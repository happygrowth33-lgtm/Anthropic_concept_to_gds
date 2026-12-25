# The clock tree of the write path's cores (hbf_wr_cores_pre_cts.tcl), and one step more. The program copies the clock gates, one per cluster of
# registers (141 became 2,534), and all copies hang on the unbuffered enable of the first: up to 191 of them on pl_valid, edges of 1,300 ps. That
# was 96 % of all pins above the slew limit (link/slews.sh). They get their buffers here, before the paths are repaired, and not after global routing.
source /proj/flow/hbf_wr_cores_pre_cts.tcl
if {![llength [info commands tree_only]]} {
  rename tree_after tree_only
  proc tree_after {} { tree_only; repair_design -verbose -slew_margin 25 -cap_margin 10; estimate_parasitics -placement }
}
