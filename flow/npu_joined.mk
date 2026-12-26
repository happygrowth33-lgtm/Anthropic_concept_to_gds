# Common to blocks of level 3 that are made of cores alone (npu_strip, attn_tile), without one loose cell. All blocks stand where their pins face each
# other (<block>_place.txt, whose first line has the outline), so every wire is a straight piece, an L or a Z: npu_strip_wires.tcl draws them in
# place of the router, which would need more than 6 GB for 4.3 mm2. The steps that work on cells hand their database on.
export SYNTH_HIERARCHICAL  = 0
export SYNTH_SLANG_ARGS    = -DHARD_MACROS
export DIE_AREA            = 0 0 $(shell awk '/^\# $(DESIGN_NAME) / {print $$3, $$5}' /proj/flow/$(DESIGN_NAME)_place.txt)
export CORE_AREA           = $(DIE_AREA)
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/npu_strip_macros.tcl
export TAPCELL_TCL         = /proj/flow/npu_strip_rows.tcl
export PDN_TCL             = /proj/flow/npu_strip_m8.tcl
export IO_CONSTRAINTS      =
export PRE_GLOBAL_PLACE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_RESIZE_TCL       = /proj/flow/npu_strip_pass.tcl
export PRE_DETAIL_PLACE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_CTS_TCL          = /proj/flow/npu_strip_pass.tcl
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/npu_strip_pass.tcl
export PRE_DETAIL_ROUTE_TCL = /proj/flow/npu_strip_wires.tcl
export PRE_FILLCELL_TCL     = /proj/flow/npu_strip_pass.tcl
export SKIP_ANTENNA_REPAIR_POST_DRT = 1
export MAX_ROUTING_LAYER   = M8
export DONT_BUFFER_PORTS   = 1
export PWR_NETS_VOLTAGES   =
export GND_NETS_VOLTAGES   =
