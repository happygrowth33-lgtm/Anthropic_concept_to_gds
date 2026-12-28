# npu_rd_lane: four memories of 4,096 x 128 bits on top of each other (the page buffer of a read lane), the control between the second and the third
CORE_W = 158.976
CORE_H = 1021.248
include /proj/flow/npu_cores.mk
export PLACE_DENSITY = 0.60
export DETAIL_PLACEMENT_ARGS = -max_displacement {100 100}
export CLOCK_PORT          = clk
export CLOCK_PLAN          = /proj/flow/npu_rd_lane_clock.tcl
export PRE_CTS_TCL         = /proj/flow/npu_rd_lane_pre_cts.tcl
export POST_CTS_TCL        = /proj/flow/npu_rd_lane_post_cts.tcl
export SKIP_CTS_REPAIR_TIMING = 1
export HOLD_SLACK_MARGIN   = 55
