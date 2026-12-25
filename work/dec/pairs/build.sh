#!/bin/bash
# build.sh <copy of the repository> <folder>     (verilator in PATH) gate_pairs with the RTL of that copy (hbf_ecc_dec, 7 tag bits)
(echo -4 > /proc/self/autogroup) 2>/dev/null
R=$1 o=$2; mkdir -p $o; P=$(cd "$(dirname "$0")" && pwd)
verilator --cc --exe --build -j 1 -O3 -Wno-fatal -Wno-lint -Wno-style --assert --x-initial unique --output-split 20000 --top-module hbf_ecc_dec -GTAG_W=7 \
  -CFLAGS "-std=c++17 -I$R/tb/hbf_ecc -Wall" -MAKEFLAGS "OPT_FAST=-O2 OPT_SLOW=-O0" --Mdir $o -o gate_pairs \
  $R/rtl/hbf_ecc/bch_code_pkg.sv $R/rtl/hbf_ecc/bch_root.sv $R/rtl/hbf_ecc/bch_dec.sv $R/rtl/hbf/hbf_pkg.sv $R/rtl/hbf/hbf_ecc_dec.sv $P/gate_pairs.cpp > $o/build.log 2>&1 || { grep -m8 "rror" $o/build.log | cut -c1-300; exit 1; }
grep -m8 "gate_pairs.cpp.*warning" $o/build.log | cut -c1-200; ls -la $o/gate_pairs
