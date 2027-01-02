# Core of a vector cluster: Ibex, its clock, program store and ports (the store itself stands outside); FILES = the lines of third_party/ibex in rtl/soc/vec.f and rtl/soc/vec_core.sv
export VERILOG_INCLUDE_DIRS = /proj/third_party/ibex/prim
# YOSYS: the assertions of the open core stay out
export SYNTH_SLANG_ARGS     = --unroll-limit=200000 --allow-use-before-declare -D YOSYS
export CORE_UTILIZATION     = $(UTIL)
export CORE_ASPECT_RATIO    = 1
export CORE_MARGIN          = 2
