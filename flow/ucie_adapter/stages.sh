#!/bin/bash
# <stage> ...: build func seeds rate first others link bw synth plain lg7, one after the other; logs lie beside this script
. "$(dirname "$(readlink -f "$0")")"/env.sh
W=$(dirname "$(readlink -f "$0")"); cd $S/ucie_repo
export OBJCACHE=ccache CCACHE_DIR=$BUILD_ROOT/ccache CCACHE_MAXSIZE=2G CCACHE_SLOPPINESS=pch_defines,time_macros,include_file_mtime,include_file_ctime
R="nice -n 10 python3 -B tb/ucie/adapter/run.py"; X="nice -n 10 python3 -B tb/ucie/adapter/mutate.py"
show() { grep -E "^ucie_adapter_|UNSEEN|Fault|AssertionError|%Error|made from" $1 | cut -c1-330; }
for stage in "$@"; do
  echo "== $stage begins $(date -u +%H:%M:%S)"
  case $stage in
    build)  BUILD_ONLY=1 $R func > $W/run_build.log 2>&1; grep -E "%Error|%Warning" $W/run_build.log | head;;
    quick)  REUSE=1 TESTCASE=late_answer,lost_request,timer_starts_once,slow_partner,retrain_any_time,sideband_losses $R func > $W/run_quick.log 2>&1; show $W/run_quick.log;;
    func)   REUSE=1 $R func > $W/run_func_all.log 2>&1; show $W/run_func_all.log;;
    rate)   REUSE=1 $R rate > $W/run_rate.log 2>&1; show $W/run_rate.log;;
    seeds)  for s in ${SEEDS:-1 2 3 4 5 6 7}; do SEED=$s REUSE=1 TESTCASE=retrain_any_time,retrain_and_losses,late_answer,sideband_losses $R func > $W/run_seed$s.log 2>&1; show $W/run_seed$s.log; done;;
    first)  ONLY='do not fit|come after good ones|runs out in the cycle|number 0|calls itself 0|damaged header|the doubt|vendor message|parity ignored|behind the answer|during a Retrain|twice by the timer|of our own|^wishes|^phy|other place' $X > $W/run_mutants.log 2>&1
            grep -E "MISSED|planted|fail|changed|no simulation" $W/run_mutants.log | cut -c1-300;;
    others) GO_ON=1 $X >> $W/run_mutants.log 2>&1; grep -E "MISSED|planted|fail|changed|no simulation" $W/run_mutants.log | cut -c1-300;;
    link)   $R link func > $W/run_link.log 2>&1; grep -E "PASS=|FAIL " $W/run_link.log | cut -c1-200;;
    bw)     $R link bw > $W/run_bw.log 2>&1; grep -E "PASS=|FAIL " $W/run_bw.log | cut -c1-200;;
    synth)  [ -d $S/synth_ucie_a/ucie_adapter_asap7_1000 ] && mv $S/synth_ucie_a/ucie_adapter_asap7_1000 $S/synth_ucie_a/old_$(date -u +%H%M)_asap7_1000
            $W/synth.sh 1000 > $W/synth7.log 2>&1; tail -12 $W/synth7.log | cut -c1-200;;
    plain)  $R plain NUM1=0 > $W/run_plain.log 2>&1; show $W/run_plain.log;;
    lg7)    $R func RETRY_LG=7 > $W/run_lg7.log 2>&1; show $W/run_lg7.log;;
  esac
  echo "== $stage ends $(date -u +%H:%M:%S)"
done
