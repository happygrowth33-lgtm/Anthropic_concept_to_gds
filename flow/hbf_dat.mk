# hbf_dat: level-2 core, hbf_wr_dat (11 memories, encoders, planes), hbf_cmd and hbf_boot_dat, all logic as flat cells
CORE_W = 209.952
CORE_H = 803.52
include /proj/flow/hbf_wr_cores.mk
# half of the 110 um under the memories are cells
export PLACE_DENSITY_LB_ADDON = 0.08
# registers that belong to the logic below although one end of their chain is at the upper edge
export REG_PLAN              = /proj/flow/hbf_dat_regs.txt
export PRE_GLOBAL_PLACE_TCL  = /proj/flow/hbf_wr_cores_regs.tcl
export POST_GLOBAL_PLACE_TCL = /proj/flow/hbf_wr_cores_regs.tcl
# few wires too many on the grid of the global router are no obstacle for the detailed one (hbf_dat_pre_grt.tcl says where); more than 15 rounds do not pay
export PRE_GLOBAL_ROUTE_TCL  = /proj/flow/hbf_dat_pre_grt.tcl
export GLOBAL_ROUTE_ARGS     = -allow_congestion -congestion_iterations 15 -congestion_report_iter_step 5 -verbose
# the grid of the global router cannot see that the channel between the memories is full: cells for which nothing is left there may go 100 um
export DETAIL_PLACEMENT_ARGS = -max_displacement {1000 400}
# and another round of repair for the wires that this makes long
export POST_GLOBAL_ROUTE_TCL = /proj/flow/hbf_dat_post_grt.tcl
# Wires side by side are extracted with 0.25 fF/um in place of 0.17 (hbf_wr_ctl: hold 20 ps worse than after global routing, -11 ps at FF)
export SETUP_SLACK_MARGIN  = 100
export HOLD_SLACK_MARGIN   = 45
