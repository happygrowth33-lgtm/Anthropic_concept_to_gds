# Shared by all blocks and nodes; run_orfs.sh sets BLOCK, NODE, CLK_PS and, for a
# block with more than one source file, FILES (paths inside the repository).
export DESIGN_NAME   = $(BLOCK)
export DESIGN_NICKNAME = $(BLOCK)
export PLATFORM      = $(NODE)
export VERILOG_FILES = $(if $(strip $(FILES)),$(addprefix /proj/,$(FILES)),/proj/rtl/$(BLOCK).sv)
export SYNTH_HDL_FRONTEND = slang
# the open AXI-over-UCIe core has loops with more steps than the front end allows by itself (4,000)
export SYNTH_SLANG_ARGS   = --unroll-limit=200000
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
else ifeq ($(strip $(HARD)$(wildcard /proj/flow/$(BLOCK).mk)),)
export CORE_UTILIZATION  = $(UTIL)
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN       = 2
endif
ifneq ($(strip $(GATE)),)
# eight or more registers with the same enable share a clock gate
export INFER_CLKGATES              = 1
export INFER_CLKGATES_MIN_NET_SIZE = 8
endif
ifneq ($(strip $(KEEP)),)
# large designs: synthesise module by module, each kind once
export SYNTH_HIERARCHICAL      = 1
export SYNTH_MINIMUM_KEEP_SIZE = $(KEEP)
endif
ifneq ($(strip $(HARD)),)
# a block that a larger one uses as a macro: width and height in HARD, pins in fixed places,
# wires and power up to M5, so that M6 of the larger block can feed it
export DIE_AREA          = 0 0 $(HARD)
export CORE_AREA         = 1.08 1.08 $(shell python3 -c "print(*(round(float(v) - 1.08, 3) for v in '$(HARD)'.split()))")
export IO_CONSTRAINTS    = $(if $(wildcard /proj/flow/pins/$(BLOCK).txt),/proj/flow/pins_by_side.tcl,/proj/flow/$(BLOCK)_pins.tcl)
# GRID is written by `lay.py add` into every new job. Runs that passed the floor plan before it existed keep the recipe of the kit, because
# make would build them again from there.
export PDN_TCL           = $(if $(strip $(GRID)),/proj/flow/pdn.tcl,$(PLATFORM_DIR)/openRoad/pdn/BLOCK_grid_strategy.tcl)
export MAX_ROUTING_LAYER = $(or $(strip $(TOP_LAYER)),M5)
endif
# macros: blocks of ours laid out before (MACRO_RUNS) and memories that are only an outline (RAMS)
ifneq ($(strip $(MACROS)$(wildcard /rams/rams.sv)),)
R = /macros/$(1)/results/$(NODE)/$(1)/base
export ADDITIONAL_LEFS  = $(foreach m,$(MACROS),$(call R,$(m))/$(m).lef) $(wildcard /rams/*.lef)
export ADDITIONAL_LIBS  = $(foreach m,$(MACROS),$(call R,$(m))/$(m)_typ.lib) $(wildcard /rams/*_TT.lib)
export ADDITIONAL_GDS   = $(foreach m,$(MACROS),$(call R,$(m))/6_final.gds)
export SYNTH_BLACKBOXES = $(MACROS)
export GDS_ALLOW_EMPTY  = ram2p_.*
export VERILOG_FILES   += $(wildcard /rams/rams.sv)
endif
# floorplan of a block that is made of hard macros
-include /proj/flow/$(BLOCK).mk
# our power grid is repaired right after it is made; what the block itself wants to do then (e.g. pins_window.tcl) comes behind that
ifneq ($(filter /proj/flow/pdn.tcl,$(PDN_TCL)),)
export AFTER_PDN_TCL    := $(filter-out /proj/flow/pdn_post.tcl,$(POST_PDN_TCL))
export POST_PDN_TCL      = /proj/flow/pdn_post.tcl
endif
export TNS_END_PERCENT   = 100
# Reserves, because the flow repairs with estimated wires and at the typical corner only. Measured on routed blocks: slews up
# to 23 % longer after extraction (hbf_rd_dir: 103 pins over the limit, none before routing); hold 12 to 19 ps shorter at the
# fast corner (hbf_rd_port: +10 ps typical, -2 ps fast).
ifeq ($(NODE),asap7)
export SLEW_MARGIN       ?= 25
export CAP_MARGIN        ?= 10
export HOLD_SLACK_MARGIN ?= 20
endif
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
