# hbf_ecc_dec (bch_dec, TAG_W 7) as a level-1 macro, four of them side by side at the bottom of hbf_rd_core.
# Code words come in at the bottom edge and decoded words leave at the top, bit i of both near the same x, so that the
# delay line of the data runs straight up and the core's wires do not have to cross. Pins after the power grid.
export IO_CONSTRAINTS =
export POST_PDN_TCL = /proj/flow/pins_window.tcl
# The root search is cut into four slices along the pins, every value made from values nearby (rtl/hbf_ecc/gen_root.py): about
# half of the area is cells. The placer has to spread them evenly instead of packing them to its usual 60 %.
export PLACE_DENSITY_LB_ADDON = 0.10
# one clock gate per 512 registers of the delay line: cut by place into gates of at most 40 registers
export PRE_RESIZE_TCL = /proj/flow/split_gates.tcl
# Clock tree of the write path's cores: strong buffers, every end at the nearest last buffer, the neighbours' clock in the middle of the real tree.
# Measured on the placement of d1: registers tick 186 .. 247 ps behind the pin, with the default 198 .. 283.
export CTS_ARGS    = -sink_clustering_enable -repair_clock_nets -sink_clustering_size 25 -sink_clustering_max_diameter 20 -buf_list BUFx16f_ASAP7_75t_R -root_buf BUFx16f_ASAP7_75t_R -distance_between_buffers 40
export PRE_CTS_TCL = /proj/flow/hbf_wr_cores_pre_cts.tcl
# Reserves: d1 (20 ps, +20.2 ps at TT after the clock tree) had -6.4 ps at FF, in front of the output registers
export HOLD_SLACK_MARGIN = 35
export SLEW_MARGIN       = 40
