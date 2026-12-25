# hard macro at 55 to 60 % after synthesis: the placer has to be allowed more than its usual 60 %
export PLACE_DENSITY_LB_ADDON = 0.08
# power grid that is clean in the kit's own deck: thin M5 stripes on the tracks, no ring (host has written it down for all level-1 blocks)
export PDN_TCL             = /proj/flow/host_l1_pdn.tcl
export POST_PDN_TCL        = /proj/flow/hbf_die_pdn_post.tcl
export IO_CONSTRAINTS      = /proj/flow/hbf_wr_dir_pins.tcl
include /proj/flow/hbf_wr_cores_tree.mk
# laid out for 900 ps, needed at 1,000
export SETUP_SLACK_MARGIN  = 30
