# npu_act_seg: 32 memories of 1,024 x 72 bits in eight rows, and one register for each of the 4,900 wires along the strip.
# As high as a group of the FP4 tile, beside which it stands.
CORE_W = 243.648
CORE_H = 743.04
include /proj/flow/npu_cores.mk
export M5_OFFSET     = 1.956
# cells stand only in the gaps between the memories: without this the placer spreads them as if there were room everywhere
export PLACE_DENSITY = 0.55
