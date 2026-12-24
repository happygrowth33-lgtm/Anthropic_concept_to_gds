# Shared by all blocks and nodes; run_orfs.sh sets BLOCK, NODE, CLK_PS.
export DESIGN_NAME   = $(BLOCK)
export DESIGN_NICKNAME = $(BLOCK)
export PLATFORM      = $(NODE)
export VERILOG_FILES = /proj/rtl/$(BLOCK).sv
export SYNTH_HDL_FRONTEND = slang
export SDC_FILE      = /proj/flow/constraint.sdc
# ORFS times ASAP7 at its fastest corner by default. Use typical: 0.7 V, 25 C.
export CORNER       ?= TC
export LEC_CHECK     = 0

export CORE_UTILIZATION  = $(UTIL)
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN       = 2
export TNS_END_PERCENT   = 100
ifneq ($(NODE),asap7)
export PLACE_DENSITY_LB_ADDON = 0.20
endif
ifeq ($(NODE),gt3)
export PLATFORM_DIR = /proj/flow/platforms/gt3
endif
# ASAP7 keeps its own limit, M7: signal wires on M8 and M9 break the rules of its deck.
ifneq ($(NODE),asap7)
export MAX_ROUTING_LAYER = M9
endif
