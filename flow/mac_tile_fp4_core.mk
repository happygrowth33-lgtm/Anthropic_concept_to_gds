# The FP4 tile: four groups on top of each other, 32 rows of four lanes. Control, the registers in
# front of the first row and those of the results stand in the strip above, the addresses of the
# activations in the channel on the left.
#   lay.py add mac_tile_fp4_core 1000 FILES=rtl/mac_tile_fp4.sv PARAMS="ROWS 32 XA_W 12" MACROS=<run of pe_group_fp4> IO_LATENCY=1250
export SYNTH_HIERARCHICAL  = 0
# 2.5 um below the last group hold the cells that tie its result inputs to zero: they must stand at their pins
export DIE_AREA            = 0 0 398.736 3011.472
export CORE_AREA           = 0.54 0.54 398.196 3010.932
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/mac_tile_fp4_core_macros.tcl
export PDN_TCL             = /proj/flow/mac_tile_fp4_core_pdn.tcl
export POST_PDN_TCL        = /proj/flow/pdn_post.tcl
export AFTER_PDN_TCL       = /proj/flow/mac_tile_fp4_core_pins.tcl
export PRE_CTS_TCL         = /proj/flow/mac_tile_fp4_core_tree.tcl
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# a strong cell beside every output pin, before the global routing
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/host_ports.tcl
# from the clock pin of a group to the tick of its registers (tree of the group and of the row, typical corner), and what one buffer of a chain takes
export GROUP_PS            = 560
export PAD_PS              = 17
