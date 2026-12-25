#!/bin/bash
# Elaborates the strip with black boxes for its macros and writes their ports with widths: boxes.sh <folder with the stubs> <out folder>
S=@ROOT@; R=lay/rtl_chan; O=$2; mkdir -p $O; export PATH=$S/eda/bin:$PATH; cd $R
nice verilator --json-only --Mdir $O -Wno-fatal -Wno-lint -Wno-style --no-timing --top-module hbf_base_die_ch -GSTAGES=0 $R/rtl/ucie/ucie_adapter_pkg.sv \
  $(sed "s#rtl/#$R/rtl/#g" lay/chan/files.txt) $1/*.sv > $O/log 2>&1; rc=$?; grep -E "Error" $O/log | head -20; echo rc $rc
[ $rc = 0 ] && python3 lay/chan/wires.py $O/Vhbf_base_die_ch.tree.json $O/ports.json | grep -E "u_(adapter|link|route|rd|ctl|mgt|blk|boot|dat) "
