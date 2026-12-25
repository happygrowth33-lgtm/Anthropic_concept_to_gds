# hbf_rd_dir as a level-1 macro of hbf_rd_core: crossbar and ports at the top edge, the ways across the field of page
# buffers at the bottom (pins/hbf_rd_dir_win.txt). Pins in exact places after the power grid.
export IO_CONSTRAINTS =
export POST_PDN_TCL   = /proj/flow/pins_window.tcl
export PINS           = /proj/flow/pins/hbf_rd_dir_win.txt
