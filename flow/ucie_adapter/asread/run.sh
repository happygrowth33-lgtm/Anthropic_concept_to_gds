#!/bin/bash
# all function tests with the adapter as the synthesis front end reads it, in place of the RTL
. "$(dirname "$(readlink -f "$0")")"/../env.sh
W=$(dirname "$(readlink -f "$0")")/..; export BUILD_ROOT=$S/build/ucie_a_read RESULTS=$W/asread/results
export OBJCACHE=ccache CCACHE_DIR=$S/build/ucie_a/ccache CCACHE_MAXSIZE=2G CCACHE_SLOPPINESS=pch_defines,time_macros,include_file_mtime,include_file_ctime
python3 -B $W/asread/tree.py || exit 1
python3 -B -c "import sys; sys.path.insert(0, '$S/ucie_repo/tb/ucie/adapter'); from run import version; print(version()['rtl'])" > $W/asread/sum.txt     # which RTL the netlist stands for
export TESTCASE=${TESTCASE:-bring_up,slow_partner,random_traffic,number_zero,damage,lost_flits,repeat_lost,retrain_any_time,retrain_and_losses,garbled_capabilities,vendor_message_lost,sideband_losses,power_states,phy_states,partner_reset,link_error,no_answer}
cd $W/asread/tree; nice -n 10 python3 -B tb/ucie/adapter/run.py func > $W/run_asread.log 2>&1
grep -c "NETLIST: this is" $W/run_asread.log
grep -E "^ucie_adapter_|UNSEEN|Fault|AssertionError|%Error|made from" $W/run_asread.log | cut -c1-330
