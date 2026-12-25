# Wires between two PHYs and two strips, 1,296 x 198.72 um, and those of the always-on part. No clock and no register.
export PDN_TCL = /proj/flow/hbf_die_pdn.tcl
export SYNTH_HIERARCHICAL = 0
export POST_PDN_TCL = /proj/flow/hbf_die_pdn_post.tcl
export IO_CONSTRAINTS = /proj/flow/hbf_die_put.tcl
# Repeaters about 100 um apart instead of 186: neighbours in the bundle make the wires up to 1.5 times as heavy as the flow estimates.
# There is room (2 % of the area is cells), and the way through the band gets a little shorter in time, too.
export SLEW_MARGIN = 60
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/hbf_die_band_grt.tcl
