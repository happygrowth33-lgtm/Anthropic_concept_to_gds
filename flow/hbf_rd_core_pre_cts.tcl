# Clock tree of hbf_rd_core: by plan (clock_plan.tcl, hbf_rd_core_clock.tcl), every branch as late as the ways between them want it (clock_sched.tcl).
# Before every placement of new cells they get free room (room_dpl.tcl). Behind clock_tree_synthesis and before the first placement every copy of a clock
# gate gets its own tie cell, the enables their buffers (as in hbf_link_dev_pre_cts.tcl) and the branches their delays.
source /proj/flow/room_dpl.tcl
# Before the tree looks where the registers are: a buffer at every pin whose driver is far away, cells that the crowd has pushed one channel further go back, the sense
# unit goes to its height, and all these wires get their repeaters. Loads and edges at the pins as agreed for all parts of the die: nobody can put a repeater between two of them.
set_load 30 [all_outputs]; set_input_transition 60 [all_inputs -no_clocks]; source /proj/flow/port_buffers.tcl; port_buffers
set ::env(ROOM_AGAIN) 0.95,0.92,0.8; set ::env(ROOM_HERD) /proj/flow/hbf_rd_core_herd.txt; source /proj/flow/room_again.tcl; unset ::env(ROOM_HERD)
estimate_parasitics -placement; repair_design -verbose -slew_margin 25 -cap_margin 10; source /proj/flow/room_again.tcl
source /proj/flow/hbf_wr_cores_pre_cts.tcl
source /proj/flow/gate_groups.tcl
source /proj/flow/clock_plan.tcl
source /proj/flow/clock_sched.tcl
proc tree_after {} {
  tree_ties; estimate_parasitics -placement; repair_design -verbose -slew_margin 25 -cap_margin 10
  set_propagated_clock [get_clocks clk]; set_clock_latency $::env(CS_PINS) [get_clocks io]
  # hold at the pins is repaired in the strip: only there it is known when the neighbour's registers tick
  set_false_path -hold -from [all_inputs -no_clocks]; set_false_path -hold -to [all_outputs]
  cs_apply [cs_run {TT}]; estimate_parasitics -placement
}
