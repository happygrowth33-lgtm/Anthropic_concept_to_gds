# hbf_rd_core, level 2 (430.272 x 1,900.8 in the strip of chan): 4 ports, 4 directories, 4 decoders as macros of level 1,
# 44 memories, crossbar, fills, senses and the registers of the long ways as cells. Macros by hbf_rd_core_place.txt
# (written and checked by lay/read/place.py), power grid of all blocks (pdn.tcl: M5 over the
# memories, M6, M7 pins), signal pins by pins/hbf_rd_core_win.txt (the windows of chan, lay/plan/pins/hbf_rd_core.txt).
export SYNTH_HIERARCHICAL  = 0
export DIE_AREA            = 0 0 430.272 1900.8
export CORE_AREA           = 0.54 0.54 429.732 1900.26
# rows of cells end 0.54 um beside a macro; the gaps of 1.728 um between ports and between decoders get no cells, as no pair of M5 stripes fits
export MACRO_ROWS_HALO_X   = 0.54
export POST_TAPCELL_TCL    = /proj/flow/narrow_rows.tcl
export NARROW_ROWS         = 0.9
export MACRO_ROWS_HALO_Y   = 0.54
export MACRO_PLACEMENT_TCL = /proj/flow/hbf_wr_cores_macros.tcl
export PDN_TCL             = /proj/flow/pdn.tcl
export PDN_TOP             = M7
# two tracks more than usual, then the narrow piece of rows at the right edge gets a pair of M5 stripes, too (place.py checks it)
export M5_OFFSET           = 0.336
export IO_CONSTRAINTS      =
export POST_PDN_TCL        = /proj/flow/pins_window.tcl
export PINS                = /proj/flow/pins/hbf_rd_core_win.txt
export MAX_ROUTING_LAYER   = M7
export DONT_BUFFER_PORTS   = 1
# one clock gate stands for up to 1,152 registers over the whole width: cut by place into gates of at most 25 registers (the clusters of the tree)
export PRE_RESIZE_TCL      = /proj/flow/split_gates.tcl
export GATE_SINKS          = 25
# The placer of OpenROAD runs away in the narrow channels, with its timing driven steps (36,000 repeaters came at once) and without them (wire
# length 7.4 -> 69 m). Placement by room_place.py instead: rows as bins, wished heights for the registers of the long ways.
export PRE_GLOBAL_PLACE_TCL = /proj/flow/room_place.tcl
export ROOM_WINDOWS        = /proj/flow/hbf_rd_core_rooms.txt
export ROOM_DENSITY        = 0.75,0.7,0.5
# and the repeaters, which are put onto the wires and so over the macros, to the nearest free room; as many as M5 to M7 need, not M2 and M3
export POST_RESIZE_TCL     = /proj/flow/room_again.tcl
export LAYER_PARASITICS_FILE = /proj/flow/long_wires_rc.tcl
export GPL_TIMING_DRIVEN   = 0
# reserves of the level-2 cores of the write path; the clock by plan
include /proj/flow/hbf_wr_cores_tree.mk
export CLOCK_PORT          = clk
export CLOCK_PLAN          = /proj/flow/hbf_rd_core_clock.tcl
export CLOCK_DEPTHS        = /proj/flow/hbf_rd_core_depths.txt
export PRE_CTS_TCL         = /proj/flow/hbf_rd_core_pre_cts.tcl
export POST_CTS_TCL        = /proj/flow/hbf_rd_core_post_cts.tcl
export SKIP_CTS_REPAIR_TIMING = 1
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/hbf_rd_core_pre_grt.tcl
# a cell in the middle of a memory has 51 um to the next row (the default ends at 27)
export DETAIL_PLACEMENT_ARGS = -max_displacement {1100 300}
export HOLD_SLACK_MARGIN   = 50
# clock of the neighbours at the pins, ps after our clock pin (chan's strip counts on 850); clock_sched.tcl fits the branches to it
export CS_PINS             = 850
# hold wanted between branches: more than the repair wants (50), so that small errors of the estimate do not cost a delay cell at each of 1,700 registers of the decoders
export CS_HOLD             = 65
