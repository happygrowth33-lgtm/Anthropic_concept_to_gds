#!/bin/bash
# Builds the sixteen modules (one hierarchical block, compiled once) and measures the stack for some numbers of modules and speeds.
S=$S; cd $S/ucie_reg || exit 1
export PATH=$S/eda/bin:$PATH
A=third_party/tt-oca-harness-aou/RTL
if [ "$1" != run ]; then
  { echo $A/packet_def_pkg.sv; find $A -name "*.*v" ! -name packet_def_pkg.sv | sort; ls rtl/link/*.sv; echo rtl/hbf_rd_lane.sv rtl/ram_1r1w.sv tb/hbf_ch_model.sv tb/d2d_model.sv tb/ucie_module.sv tb/tb_stack.sv | tr ' ' '\n'; } > files.f
  rm -rf obj
  verilator --main --exe --timing --hierarchical --top-module tb_stack -Mdir obj --assert -O3 --timescale 1ns/1ps -Wall -Wno-fatal -Wno-lint \
    -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC \
    +incdir+$A/AXI4MUX_3X1 +incdir+$A/LIB/ASYNC_APB_BRIDGE --unroll-count 48 --output-split 5000 --output-split-cfuncs 500 \
    tb/lint.vlt -f files.f > build.log 2>&1 || { tail -5 build.log; exit 1; }
  M="make -C obj -f Vtb_stack_hier.mk OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1 CFG_CXXFLAGS_COROUTINES=-fcoroutines"
  # one job here: the rule for the block has two targets and would run twice at the same time
  $M -j 1 Vucie_module_a/Vucie_module_a.mk Vtb_stack.mk >> build.log 2>&1 || { tail -5 build.log; exit 1; }
  echo "translated $(date -u +%T)"
  $M -j 3 hier_build >> build.log 2>&1 && make -C obj -f Vtb_stack.mk -j 3 OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1 CFG_CXXFLAGS_COROUTINES=-fcoroutines >> build.log 2>&1 || { grep -m5 "rror" build.log; exit 1; }
  echo "built $(date -u +%T)"
fi
: > stack.jsonl
while read -r args; do
  timeout 1800 obj/Vtb_stack $args | grep '^{' | tee -a stack.jsonl
done <<'EOL'
+modules=16 +gts=16 +tr=2000 +groups=100
+modules=8 +gts=8 +tr=2000 +groups=50
EOL
date -u +%T
