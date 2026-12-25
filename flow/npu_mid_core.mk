# npu_mid_core: staging control, activation function, rounding, station on the chain
CORE_W = 641.952
CORE_H = 134.784
include /proj/flow/npu_cores.mk
export SYNTH_SLANG_ARGS = --unroll-limit=200000 -DHARD_MACROS
export M5_PITCH      = 4.32
export PLACE_DENSITY = 0.50
