# hbf_link_dev: level-2 core, base die's end of the AXI-over-UCIe link: 57 memories (placed by lay/link/place.py), all logic as flat cells.
# FDI at the top edge, AXI ports at the bottom edge. 6 % of the area are cells, 9 % memories: the wires need the rest.
CORE_W = 627.264
CORE_H = 293.76
include /proj/flow/hbf_wr_cores.mk
# thin: with 0.35 the packing and the unpacking stood so close together that their buses did not fit (global routing gave up)
export PLACE_DENSITY = 0.17
# A clock gate serves at most 25 registers that stand together (the size of the clusters in the clock tree); hook of its own behind the tree
export PRE_RESIZE_TCL = /proj/flow/split_gates.tcl
export GATE_SINKS = 25
export PRE_CTS_TCL = /proj/flow/hbf_link_dev_pre_cts.tcl
# Reserve of the hold times: the write path's cores lost 17 to 20 ps from the global routing to the extraction and 11 to 21 ps more at FF, and no slower
# clock cures that (two finished cores with 20 ps ended at -7.5 and +0.4 ps)
export HOLD_SLACK_MARGIN = 50
export PRE_GLOBAL_ROUTE_TCL = /proj/flow/hbf_link_dev_grt.tcl
