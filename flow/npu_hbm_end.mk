# npu_hbm_end: FIFOs at the HBM end of a channel strip, as wide as the segments of activations above it
CORE_W = 243.648
CORE_H = 64.8
include /proj/flow/npu_cores.mk
export SYNTH_SLANG_ARGS = --unroll-limit=200000 -DHARD_MACROS
export M5_PITCH      = 4.32
export PLACE_DENSITY = 0.40
export PRE_CTS_TCL   = /proj/flow/npu_hbm_end_pre_cts.tcl
