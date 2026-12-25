# npu_spine: 5.184 um wide and as high as the lower strip. Its pins stand opposite those of the blocks: npu_spine_places.txt, written by
# lay/npu/joints.py places. All cells are placed by plan, the clock is made by plan; the tools only do the wires.
CORE_W = 5.184
CORE_H = $(shell awk '$$1 == "height" {print $$2}' /proj/flow/npu_spine_places.txt)
include /proj/flow/npu_cores.mk
export SYNTH_SLANG_ARGS     = -DNPU_KIT_CELLS
export MACRO_PLACEMENT_TCL  =
export PRE_TAPCELL_TCL      = /proj/flow/npu_spine_keep.tcl
export M5_PITCH             = 4.32
export GPL_TIMING_DRIVEN      = 0
export GPL_ROUTABILITY_DRIVEN = 0
export PRE_GLOBAL_PLACE_TCL = /proj/flow/npu_spine_place.tcl
export PRE_RESIZE_TCL       =
export CLOCK_PORT           = clk
export CLOCK_PLAN           = /proj/flow/npu_spine_clock.tcl
export PRE_CTS_TCL          = /proj/flow/clock_plan.tcl
export POST_CTS_TCL         = /proj/flow/npu_spine_post_cts.tcl
export SKIP_CTS_REPAIR_TIMING = 1
# the long lines on the fast metals
export MIN_CLK_ROUTING_LAYER = M6
