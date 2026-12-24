# Shared by all blocks and nodes; run_orfs.sh sets BLOCK, NODE, CLK_PS and, for a
# block with more than one source file, FILES (paths inside the repository).
export DESIGN_NAME   = $(BLOCK)
export DESIGN_NICKNAME = $(BLOCK)
export PLATFORM      = $(NODE)
export VERILOG_FILES = $(if $(strip $(FILES)),$(addprefix /proj/,$(FILES)),/proj/rtl/$(BLOCK).sv)
export SYNTH_HDL_FRONTEND = slang
ifneq ($(strip $(PARAMS)),)
export VERILOG_TOP_PARAMS = $(PARAMS)
endif
export SDC_FILE      = /proj/flow/constraint.sdc
# ORFS times ASAP7 at its fastest corner by default. Use typical: 0.7 V, 25 C.
export CORNER       ?= TC
export LEC_CHECK     = 0
# The page-address table of the lane stays in flip-flops, 5.6 kbit with 256 slots.
export SYNTH_MEMORY_MAX_BITS = 16384

ifneq ($(strip $(LENGTH)),)
# noc_wire: a strip of LENGTH x 20.5 um with the pins on its short sides
export DIE_AREA       = 0 0 $(LENGTH) 20.52
export CORE_AREA      = 1.08 1.08 $(shell expr $(LENGTH) - 2) 19.44
export IO_CONSTRAINTS = /proj/flow/wire_pins.tcl
# the first placement, without pins, finds no minimum in a strip that is almost empty
export GPL_PLACE_IOS  = 1
else
export CORE_UTILIZATION  = $(UTIL)
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN       = 2
endif
ifneq ($(strip $(GATE)),)
# eight or more registers with the same enable share a clock gate
export INFER_CLKGATES              = 1
export INFER_CLKGATES_MIN_NET_SIZE = 8
endif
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
