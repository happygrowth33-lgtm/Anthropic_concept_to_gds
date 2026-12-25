#!/bin/bash
# Sixteen UCIe modules with the real link at both ends, four hbf_rd_lane and one channel of the flash model each: speed of a whole stack.
#   tb/link_stack/run.sh           build (some twenty minutes) and measure -> results/link_stack.json holds the values of 25 December
#   tb/link_stack/run.sh run "+modules=16 +gts=32 +tr=2000 +groups=100"     measure one case with the program that is there
set -e
root=$(cd "$(dirname "$0")/../.." && pwd)
work=${BUILD_ROOT:-$root/build}/link_stack
A=$root/third_party/tt-oca-harness-aou/RTL
T=$root/tb/link_stack
mkdir -p "$work"; cd "$work"
if [ "$1" != run ]; then
  { echo $A/packet_def_pkg.sv; find $A -name "*.*v" ! -name packet_def_pkg.sv | sort; ls $root/rtl/link/hbf_*.sv $root/rtl/hbf_rd_lane*.sv; echo $root/rtl/npu_ramfifo.sv $root/rtl/ram_1r1w.sv $T/hbf_ch_model.sv $T/d2d_model.sv $T/ucie_module.sv $T/tb_stack.sv | tr ' ' '\n'; } > files.f
  rm -rf "$work/obj"
  verilator --main --exe --timing --hierarchical --top-module tb_stack -Mdir obj --assert -O3 --timescale 1ns/1ps -Wall -Wno-fatal -Wno-lint \
    -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC \
    +incdir+$A/AXI4MUX_3X1 +incdir+$A/LIB/ASYNC_APB_BRIDGE --unroll-count 48 --output-split 5000 --output-split-cfuncs 500 \
    $root/tb/link/lint.vlt -f files.f > build.log 2>&1 || { tail -5 build.log; exit 1; }
  # one job here: the rule for the block has two targets and would run twice at the same time
  make -C obj -f Vtb_stack_hier.mk OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1 CFG_CXXFLAGS_COROUTINES=-fcoroutines -j 1 Vucie_module_a/Vucie_module_a.mk Vtb_stack.mk >> build.log 2>&1
  make -C obj -f Vtb_stack_hier.mk OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1 CFG_CXXFLAGS_COROUTINES=-fcoroutines -j ${JOBS:-3} hier_build >> build.log 2>&1
  make -C obj -f Vtb_stack.mk -j ${JOBS:-3} OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1 CFG_CXXFLAGS_COROUTINES=-fcoroutines >> build.log 2>&1
fi
for args in "${2:-+modules=16 +gts=16 +tr=2000 +groups=100}"; do
  obj/Vtb_stack $args | grep '^{'
done
