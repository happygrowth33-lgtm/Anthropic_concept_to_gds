# Clock tree and reserves of the write path and the block management, cores and hard macros.
# Strong buffers near to each other, and the end of the tree corrected by hbf_wr_cores_pre_cts.tcl. Measured on finished placements before any
# repair, typical corner, against 15 registers in 20 um with buffers that the program chose itself (x2 at the root, x4 at the leaves):
#   hbf_wr_ctl  skew  92 in place of 113 ps, registers 255 ps behind the pin (343), clock pins with a slew above 160 ps 0 (133), worst hold -61 (-105)
#   hbf_blk     skew 103 (175), registers 317 ps behind the pin (430), slews 0
#   hbf_dat     skew 162 (337 without tree_near), registers 645 ps behind the pin, slews 0, worst hold -28 (-289)
# Clusters of 20 registers in 30 um, 30 in 30, 10 in 12, or none at all are worse in one or the other.
export CTS_ARGS            = -sink_clustering_enable -repair_clock_nets -sink_clustering_size 25 -sink_clustering_max_diameter 20 -buf_list BUFx16f_ASAP7_75t_R -root_buf BUFx16f_ASAP7_75t_R -distance_between_buffers 40
export PRE_CTS_TCL         = /proj/flow/hbf_wr_cores_pre_cts.tcl
# The routed wires are up to 60 ps slower than those of global routing, on which the last repair works; hold at FF is 20 ps worse than at TT
# Pins with a slew over the limit after routing were single wires of 160 um without a repeater: 391 ps extracted, less than 240 ps on the wires of
# global routing with the margin of 25 % that config.mk asks for (hbf_blk, 13 pins)
export SLEW_MARGIN         = 45
export SETUP_SLACK_MARGIN  = 60
export HOLD_SLACK_MARGIN   = 30
