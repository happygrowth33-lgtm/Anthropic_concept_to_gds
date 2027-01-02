#!/bin/bash
# cases.sh <folder of the build> : the same cases for one variant of hbf_rd_lane_ctl
cd "$(dirname "$0")"; b=$1; n_ok=0; n_bad=0
run() { n=$1; shift; for s in 1 2 3 4; do r=$(timeout 100 $b/tb_lost +verilator+seed+$s +verilator+rand+reset+2 "$@" 2>&1 | grep -E "RESULT" | tail -1); echo "$n seed $s: ${r#RESULT }"; done; }
run "no loss, up to 7 more reads            " +lossy=0 +maxn=7 +cmds=150
run "a loss every 200 us, up to 3 more reads" +gap=200000 +maxn=3 +cmds=1000 +need_pm=300
run "a loss every 200 us, up to 7 more reads" +gap=200000 +maxn=7 +cmds=1000 +need_pm=300
run "a loss every 20 us, up to 3 more reads " +gap=20000 +maxn=3 +cmds=400 +need_pm=300
run "a loss every 4 us, up to 3 more reads  " +gap=4000 +maxn=3 +cmds=200 +need_pm=300
run "a loss every 2 us, nothing to repeat   " +gap=2000 +maxn=0 +need_pm=0 +later_pm=20 +cmds=200
