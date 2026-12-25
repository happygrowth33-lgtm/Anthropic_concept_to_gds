# The FP4 tile: four groups on top of each other, 32 rows of four lanes. Control, the registers in
# front of the first row and those of the results stand in the strip above, the addresses of the
# activations in the channel on the left. The run of the group is mounted at /macro.
#   MACRO_RUN=<run of pe_group_fp4> FILES="rtl/pe_row_fp4.sv rtl/pe_group_fp4.sv rtl/mac_tile_fp4.sv" \
#   PARAMS="ROWS 32 XA_W 12" flow/run_orfs.sh mac_tile_fp4_core asap7 1000
export ADDITIONAL_LEFS     = /macro/results/$(NODE)/pe_group_fp4/base/pe_group_fp4.lef
export ADDITIONAL_LIBS     = /macro/results/$(NODE)/pe_group_fp4/base/pe_group_fp4_typ.lib
export ADDITIONAL_GDS      = /macro/results/$(NODE)/pe_group_fp4/base/6_final.gds
export SYNTH_BLACKBOXES    = pe_group_fp4
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 398.736 3009.312
export CORE_AREA           = 0.54 0.54 398.196 3008.772
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/mac_tile_fp4_core_macros.tcl
export PDN_TCL             = /proj/flow/mac_tile_fp4_core_pdn.tcl
export POST_PDN_TCL        = /proj/flow/mac_tile_fp4_core_pins.tcl
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
