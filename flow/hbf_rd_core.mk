# hbf_rd_core, level 2 (430.272 x 1,900.8 in the strip of chan): 4 ports, 4 directories, 4 decoders as macros of level 1,
# 44 memories, crossbar, fills, senses and the registers of the long ways as cells. Macros by hbf_rd_core_place.txt
# (written and checked by lay/read/place.py), power grid of the level-2 cores (M5 over the memories, M6, M7 pins),
# signal pins by pins/hbf_rd_core_win.txt (the windows of chan, lay/plan/pins/hbf_rd_core.txt, and ev_* that the strip
# does not use).
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 430.272 1900.8
export CORE_AREA           = 0.54 0.54 429.732 1900.26
# rows of cells end 0.9 um beside a macro: the gaps of 1.728 um between ports and between decoders get no cells, as no
# pair of M5 stripes fits into them
export MACRO_ROWS_HALO_X   = 0.9
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/hbf_wr_cores_pdn.tcl
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
export PINS                = /proj/flow/pins/hbf_rd_core_win.txt
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# about 20,000 registers in bands between the rows of macros: small clusters (measured by write on hbf_blk: skew 175 in
# place of 213 ps before any repair)
export CTS_ARGS            = -sink_clustering_enable -repair_clock_nets -sink_clustering_size 15 -sink_clustering_max_diameter 20 -sink_buffer_max_cap_derate 0.4
