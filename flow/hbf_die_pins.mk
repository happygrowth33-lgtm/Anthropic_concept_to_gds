# One step of the way to the vertical connections, 321.84 x 604.8 um: registers at both edges, wires with repeaters between them.
export VERILOG_DEFINES = -D HBF_KIT_CELLS
export PDN_TCL         = /proj/flow/hbf_die_pdn.tcl
export POST_PDN_TCL    = /proj/flow/hbf_die_pins_place.tcl
export DONT_BUFFER_PORTS = 1
export IO_CONSTRAINTS = /proj/flow/hbf_die_put.tcl
export PRE_CTS_TCL     = /proj/flow/hbf_die_pins_cts.tcl
# 2,559 wires of 600 um side by side: neighbours make them up to 1.5 times as heavy as the flow estimates (187 slews over the limit in the first
# hbf_die_band after extraction, none before). So repeaters closer together, and long wires on M5 and M7 (hbf_die_pins_grt.tcl).
export SLEW_MARGIN     = 45
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/hbf_die_pins_grt.tcl
