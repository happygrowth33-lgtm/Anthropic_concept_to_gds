# Adapter with its retry buffer: 16 memories of 64 x 127 bits in two rows of eight, the logic in the channels between them.
# The memories carry nothing but metal 5 and up over them and every bit has its write pin on the left and its read pin on the
# right of a memory: that needs metal 6 across, so this is a core of level 2 (signals up to M7, M7 stripes are its power pins).
# One memory pair per 54.432 um keeps bit i of FDI, RDI and buffer at the same place.
export MACRO_PLACEMENT_TCL = /proj/flow/ucie_adapter_wrap_macros.tcl
export PDN_TCL             = /proj/flow/pdn.tcl
export PDN_TOP             = M7
export MACRO_ROWS_HALO_X   = 0.54
export MACRO_ROWS_HALO_Y   = 0.54
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
# four registers of 2,048 bits, each behind one clock gate
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
include /proj/flow/host_tree.mk
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/ucie_adapter_wrap_grt.tcl
