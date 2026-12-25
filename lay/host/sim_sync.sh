#!/bin/bash
# Test of the synchronisers: sim_sync.sh rtl | random | gates <hbf_sync_all_gl.v>   (random: a changing bit is seen a cycle later by chance)
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); H=lay/rtl_host; B=$S/build/lay_host/sync_$1; mkdir -p $B; cd $H
D=; R="rtl/hbf/hbf_sync.sv rtl/hbf/hbf_sync_rst.sv rtl/hbf/hbf_sync_iso.sv rtl/hbf/hbf_sync_bus.sv rtl/hbf/hbf_sync_req.sv tb/hbf_die/hbf_sync_all.sv"
[ $1 = random ] && D=+define+HBF_CDC_RANDOM
[ $1 = gates ] && { D=+define+GATES; R=$2; }
$S/eda/bin/verilator --binary --timing --assert -CFLAGS -fcoroutines -j 1 -Wno-fatal -Wno-lint -Wno-style $D --timescale 1ps/1ps --x-assign unique --x-initial unique \
  -Mdir $B --top-module tb_sync_all $R tb/hbf_die/tb_sync_all.sv > $B/build.log 2>&1 || { tail -5 $B/build.log; exit 1; }
for s in 1 2 3; do $B/Vtb_sync_all +verilator+rand+reset+2 +verilator+seed+$s | grep -v "^- "; r=${PIPESTATUS[0]}; [ $r = 0 ] || { echo "seed $s exit $r"; exit 1; }; done
