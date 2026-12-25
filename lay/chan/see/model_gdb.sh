#!/bin/bash
S=@ROOT@; O=lay/chan/see/out/model; rm -f $O/go $O/why.log
cd lay/chan; TCL=lay/chan/see/model_why.tcl OUT=$O ./early.sh hbf_base_die_ch hbf_base_die_ch_asap7_1000_STAGES0_t4 TT > $O/why.log 2>&1 &
for i in $(seq 200); do grep -q "WHY ready" $O/why.log && break; sleep 1; done; grep WHY $O/why.log
p=$(docker inspect -f '{{.State.Pid}}' chan_early); q=$(pgrep -x openroad -P $(pgrep -P $p | head -1) || pgrep -x openroad --ns $p --nslist pid); echo "container $p, tool $q"
printf 'set pagination off\nset sysroot /proc/%s/root\nfile /proc/%s/root/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad\nattach %s\nbreak __cxa_throw\nshell touch %s/go\ncontinue\nbt 24\nkill\nquit\n' $q $q $q $O > $O/gdb.txt
timeout 300 gdb -nx -batch -x $O/gdb.txt > $O/gdb.log 2>&1; wait; tail -40 $O/gdb.log | cut -c1-260
