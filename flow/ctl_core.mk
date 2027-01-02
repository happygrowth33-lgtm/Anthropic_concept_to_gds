# Controller core: Ibex, debug module and our own parts; run with FILES="$(grep -v '^[#+]' rtl/soc/ctl.f)", which also has the files that only ctl_tile needs.
# IO_LATENCY=250: the memories beside the core tick with its own clock tree (238 to 284 ps); without that their pins are 172 ps late at 1,700 ps.
# At 1,700 ps the registers reach 1,666 ps in the typical corner and 2,503 ps in the slow one (0.63 V, 100 C): for 500 MHz there the clock has to be set to about 1,330 ps here.
export VERILOG_INCLUDE_DIRS = /proj/third_party/ibex/prim /proj/third_party/riscv-dbg/common_cells/include
# YOSYS: the assertions of the open cores stay out
export SYNTH_SLANG_ARGS     = --unroll-limit=200000 --allow-use-before-declare -D YOSYS
export CORE_UTILIZATION     = $(UTIL)
export CORE_ASPECT_RATIO    = 1
export CORE_MARGIN          = 2
