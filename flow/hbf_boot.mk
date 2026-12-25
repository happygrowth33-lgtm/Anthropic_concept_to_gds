# start-up, level 1, pins in the windows of the strip
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
include /proj/flow/host_tree.mk
