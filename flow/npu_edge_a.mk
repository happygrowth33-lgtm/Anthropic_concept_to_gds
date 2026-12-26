# npu_edge_a: memories and wires at the weight edge of tile A
CORE_W = 641.952
CORE_H = 139.968
include /proj/flow/npu_cores.mk
export M5_PITCH      = 4.32
# few cells, 2,048 wires that run sideways by up to 400 um: the placer shall not spread the cells
export PLACE_DENSITY = 0.50
export PRE_CTS_TCL   = /proj/flow/npu_edge_a_pre_cts.tcl
export CTS_ARGS      = -sink_clustering_enable -repair_clock_nets -sink_clustering_size 25 -sink_clustering_max_diameter 30 -buf_list BUFx16f_ASAP7_75t_R -root_buf BUFx16f_ASAP7_75t_R -distance_between_buffers 80
