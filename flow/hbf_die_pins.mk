# One step of the way to the vertical connections, 321.84 x 604.8 um: registers at both edges, wires with repeaters between them.
export VERILOG_DEFINES = -D HBF_KIT_CELLS
export PDN_TCL         = /proj/flow/hbf_die_pdn.tcl
export POST_PDN_TCL    = /proj/flow/hbf_die_pins_place.tcl
export DONT_BUFFER_PORTS = 1
export IO_CONSTRAINTS = /proj/flow/hbf_die_put.tcl
