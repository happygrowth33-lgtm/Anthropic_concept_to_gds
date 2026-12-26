# npu_flash_end (level 3): the flash end of a channel strip: adapter, link end and four read lanes as macros, registers beside the adapter and the
# band under the lanes flat. The strip is 649.728 um wide (376 x 1.728): at the left a spine of 5.184 um for the clock,
# then the cores; the FP4 tiles of npu_strip reach up to 0.864 um from the right edge.
# Tools of the base die's strip (hbf_base_die_ch.mk): its clock plan, the legaliser in bands.
export SYNTH_HIERARCHICAL  = 0
export SYNTH_SLANG_ARGS    = --unroll-limit=200000 -DHARD_MACROS
export SYNTH_KEEP_MODULES  = npu_lc_reg
export DIE_AREA            = 0 0 649.728 1346.544
export CORE_AREA           = 0.27 0.27 649.458 1346.274
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/npu_strip_pdn.tcl
# The straps of metal 5 in this file, seen from the core area: npu_edge_pins.tcl lets pins_window.tcl count every place of them.
export M5_OFFSET           = 1.374
export M5_PITCH            = 4.32
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/npu_flash_end_pdn_post.tcl
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
export DP_BANDS            = 3
export PRE_PDN_TCL          = /proj/flow/dp_bands.tcl
export PRE_DETAIL_PLACE_TCL = /proj/flow/dp_bands.tcl
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/dp_bands.tcl
export PRE_FILLCELL_TCL     = /proj/flow/dp_bands.tcl
export GPL_TIMING_DRIVEN   = 0
export GPL_ROUTABILITY_DRIVEN = 0
export PLACE_DENSITY       = 0.35
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
export CLOCK_PORT          = clk
export CLOCK_PLAN          = /proj/flow/npu_flash_end_clock.tcl
export CLOCK_DEPTHS        = /proj/flow/npu_flash_end_depths.txt
export PRE_CTS_TCL         = /proj/flow/hbf_base_die_ch_pre_cts.tcl
export POST_CTS_TCL        = /proj/flow/clock_plan.tcl
export SKIP_CTS_REPAIR_TIMING = 1
