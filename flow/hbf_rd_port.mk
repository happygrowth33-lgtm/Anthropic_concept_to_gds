# hbf_rd_port as a level-1 macro of hbf_rd_core: AXI and its memories at the top edge, crossbar and directories at the
# bottom (pins/hbf_rd_port_win.txt). Pins in exact places after the power grid.
export IO_CONSTRAINTS =
export POST_PDN_TCL   = /proj/flow/pins_window.tcl
export PINS           = /proj/flow/pins/hbf_rd_port_win.txt
