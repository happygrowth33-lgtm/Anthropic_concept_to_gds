# attn_head: head of the attention tile, 67 memories below and beside its logic. Left 192.672 um of the top edge: like the edge of a group.
CORE_W = 285.12
CORE_H = 174.96
include /proj/flow/npu_cores.mk
# as in a group: the pins of the bus stand between the stripes, and every gap between two memories (steps of 17.28) has a pair of them
export M5_PITCH      = 4.32
export PLACE_DENSITY = 0.55
