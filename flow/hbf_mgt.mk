# Registers, log with its memory of 256 x 128 bits, heat: level 2, because the memory lets nothing but metal 5 and up over it
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_mgt_macros.tcl
export PDN_TCL             = /proj/flow/pdn.tcl
export PDN_TOP             = M7
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
include /proj/flow/host_tree.mk
