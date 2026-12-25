# The clock tree of the write path's cores (hbf_wr_cores_pre_cts.tcl), and one step more. The program copies the clock gates, one per cluster of
# registers (141 became 2,534), and all copies hang on the unbuffered enable of the first: up to 191 of them on pl_valid, edges of 1,300 ps. That
# was 96 % of all pins above the slew limit (link/slews.sh). They get their buffers here, before the paths are repaired, and not after global routing.
source /proj/flow/hbf_wr_cores_pre_cts.tcl
if {![llength [info commands tree_only]]} {
  rename tree_after tree_only
  # 30 fF at every output: the wire inside the neighbours up to their first cell (measured on their placements, link/pins_load.sh: adapter up to 90 um,
  # hbf_route up to 36 um) and the 8.6 um between the blocks; nobody can put a repeater into their area
  proc tree_after {} { tree_only; set_load 30 [all_outputs]; repair_design -verbose -slew_margin 45 -cap_margin 10; estimate_parasitics -placement }
}
