# npu_edge_b: memories and wires at the weight edge of tile B, and the sums (eng_reduce)
CORE_W = 641.952
CORE_H = 228.96
include /proj/flow/npu_cores.mk
export SYNTH_SLANG_ARGS = --unroll-limit=200000 -DHARD_MACROS
export M5_PITCH      = 4.32
export M5_OFFSET     = 0.204
export PLACE_DENSITY = 0.50
