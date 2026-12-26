# Controller core: Ibex, debug module and our own parts; run with FILES="$(grep -v '^[#+]' rtl/soc/ctl.f)", which also has the files that only ctl_tile needs.
export VERILOG_INCLUDE_DIRS = /proj/third_party/ibex/prim /proj/third_party/riscv-dbg/common_cells/include
# YOSYS: the assertions of the open cores stay out
export SYNTH_SLANG_ARGS     = --unroll-limit=200000 --allow-use-before-declare -D YOSYS
export CORE_UTILIZATION     = $(UTIL)
export CORE_ASPECT_RATIO    = 1
export CORE_MARGIN          = 2
