# attn_group: eight rows of the attention tile, 64 memories of 64 x 128 bits, two exponential units and the bus registers in the band
# between rows 3 and 4
CORE_W = 192.672
CORE_H = 554.688
include /proj/flow/npu_cores.mk
export M5_PITCH      = 4.32
export M5_OFFSET     = 0.228
export PLACE_DENSITY = 0.65
