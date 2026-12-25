# The part of the die with the reference clock, 30.24 x 198.72 um, in the middle of the die between two hbf_die_band.
export PDN_TCL   = /proj/flow/hbf_die_pdn.tcl
export PDN_PITCH = 5.4
export POST_PDN_TCL = /proj/flow/hbf_die_pdn_post.tcl
export IO_CONSTRAINTS = /proj/flow/hbf_die_put.tcl
# the pairs of flip-flops of every synchroniser side by side (host's method)
export PRE_FLOORPLAN_TCL    = /proj/flow/sync_pairs.tcl
export PRE_DETAIL_PLACE_TCL = /proj/flow/sync_pairs.tcl
# more reserve: with 25 % one buffer with 30 loads was 9 % over the limit after extraction
export SLEW_MARGIN = 45
