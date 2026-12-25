#!/bin/bash
# Elaborate the channel strip with Verilator and keep the tree as JSON (for the count of wires): elab.sh <source root> <out folder>
S=@ROOT@; R=$1; O=$2; mkdir -p $O; export PATH=$S/eda/bin:$PATH
cd $R; H=$R/rtl/hbf; A=$R/third_party/tt-oca-harness-aou/RTL
python3 - > $O/link_adapter.txt <<'P'
import sys, importlib.util
s=importlib.util.spec_from_file_location("r","tb/hbf_die/run.py"); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
for f in m.link_core()+m.ADAPTER: print(f)
P
first="$H/hbf_pkg.sv $H/hbf_mgt_pkg.sv $H/hbf_csr_pkg.sv $H/hbf_boot_pkg.sv $H/hbf_wr_pkg.sv $R/rtl/hbf_ecc/bch_code_pkg.sv $H/hbf_sbreg_pkg.sv"
rest=$(ls $H/*.sv | grep -v -E '_pkg.sv|hbf_base_die.sv')
nice verilator --json-only --Mdir $O -Wno-fatal -Wno-lint -Wno-style --no-timing --unroll-count 48 --top-module hbf_base_die_ch +incdir+$A/AXI4MUX_3X1 +incdir+$A/LIB/ASYNC_APB_BRIDGE \
  $R/tb/hbf_die/lint.vlt $(cat $O/link_adapter.txt) $R/rtl/ram_1r1w.sv $first $rest $R/rtl/hbf_ecc/bch_dec.sv $R/rtl/hbf_ecc/bch_enc.sv > $O/log 2>&1; echo rc $?; tail -5 $O/log; ls -la $O | head
