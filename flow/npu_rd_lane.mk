# npu_rd_lane: four memories of 4,096 x 128 bits on top of each other (the page buffer of a read lane), the control between the second and the third
CORE_W = 158.976
CORE_H = 1021.248
include /proj/flow/npu_cores.mk
export PLACE_DENSITY = 0.60
export DETAIL_PLACEMENT_ARGS = -max_displacement {100 100}
