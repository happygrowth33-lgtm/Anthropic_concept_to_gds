# Common to the blocks of the attention tile that only carry wires over a distance: attn_turn, attn_trunk, attn_spine. Pins and cells by plan
# (<block>_put.txt, <block>_cells.txt, written by lay/npu/attn_joints.py), the tools only do the wires. The outline stands in the pin file.
CORE_W = $(shell awk 'NR == 1 {print $$3}' /proj/flow/$(DESIGN_NAME)_put.txt)
CORE_H = $(shell awk 'NR == 1 {print $$5}' /proj/flow/$(DESIGN_NAME)_put.txt)
include /proj/flow/npu_cores.mk
export SYNTH_SLANG_ARGS     = -DNPU_KIT_CELLS
export MACRO_PLACEMENT_TCL  =
export M5_PITCH             = 4.32
export GPL_TIMING_DRIVEN      = 0
export GPL_ROUTABILITY_DRIVEN = 0
export PRE_GLOBAL_PLACE_TCL = /proj/flow/npu_plan.tcl
export PRE_RESIZE_TCL       =
export PRE_CTS_TCL          = /proj/flow/npu_plan_no_cts.tcl
export SKIP_CTS_REPAIR_TIMING = 1
