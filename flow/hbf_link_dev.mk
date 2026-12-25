# hbf_link_dev: level-2 core, base die's end of the AXI-over-UCIe link: 57 memories (placed by lay/link/place.py), all logic as flat cells.
# FDI at the top edge, AXI ports at the bottom edge. 6 % of the area are cells, 9 % memories: the wires need the rest.
CORE_W = 627.264
CORE_H = 293.76
include /proj/flow/hbf_wr_cores.mk
export PLACE_DENSITY = 0.35
