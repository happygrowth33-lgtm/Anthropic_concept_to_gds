# npu_edge_a: memories and wires at the weight edge of tile A
CORE_W = 641.952
CORE_H = 139.968
include /proj/flow/npu_cores.mk
export M5_PITCH      = 4.32
export M5_OFFSET     = 0.204
# few cells, 2,048 wires that run sideways by up to 400 um: the placer shall not spread the cells
export PLACE_DENSITY = 0.50
