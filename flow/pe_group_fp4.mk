# Four lanes of eight row macros. Wires between rows cross a gap of 1.08 um; cells of the clock and
# reset trees stand in the channel of 5.184 um to the left of every lane, where the clock pins are.
# Steps of 0.432 um in x and y keep the macros on fins, gates and the tracks of M4 and M5.
# The run of the row macro is mounted at /macro.
export ADDITIONAL_LEFS     = /macro/results/$(NODE)/pe_row_fp4/base/pe_row_fp4.lef
export ADDITIONAL_LIBS     = /macro/results/$(NODE)/pe_row_fp4/base/pe_row_fp4_typ.lib
export ADDITIONAL_GDS      = /macro/results/$(NODE)/pe_row_fp4/base/6_final.gds
export SYNTH_BLACKBOXES    = pe_row_fp4
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 389.232 743.04
export CORE_AREA           = 0.54 0.27 388.908 742.77
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/pe_group_fp4_macros.tcl
export PDN_TCL             = /proj/flow/pe_group_fp4_pdn.tcl
export POST_PDN_TCL        = /proj/flow/pe_group_fp4_pins.tcl
export MAX_ROUTING_LAYER   = M6
# signals go straight from the pins into the macros and out of them
export DONT_BUFFER_PORTS   = 1
# 94% macro utilization with 1.08 um inter-row gaps has no room for extra hold padding buffers
export HOLD_SLACK_MARGIN   = 0
