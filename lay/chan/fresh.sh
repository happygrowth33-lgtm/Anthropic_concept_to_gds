#!/bin/bash
# Says once, one line each, when a core of the strip has a new clock tree (its database is newer than its early model), when a run of the strip
# changes its state and when a test of the channel is over: fresh.sh. Looks once a minute, costs nothing.
S=@ROOT@ L=$S/lay; declare -A seen; seq=$(wc -l < $S/build/lay_chan2/seq4.txt)
while :; do
  for b in ucie_adapter_wrap hbf_link_dev hbf_route hbf_rd_core hbf_mgt hbf_blk hbf_boot hbf_dat hbf_wr_ctl; do
    for d in $L/runs/${b}_asap7_*/results/asap7/$b/base/4_1_cts.odb; do
      [ -f "$d" ] || continue; k="$d $(stat -c %Y $d)"; [ -n "${seen[$k]}" ] && continue; seen[$k]=1
      m=$L/chan/early/$b/views/${b}_TT.lib; [ ! -f $m ] || [ $d -nt $m ] && echo "clock tree: $(echo $d | sed "s#$L/runs/##; s#/.*##") $(date -u -r $d +%H:%M)"
    done
  done
  for r in $L/jobs/hbf_base_die_ch_*.json; do r=$(basename $r .json); s=$(cat $L/runs/$r/state 2>/dev/null); [ -n "$s" ] && [ "${seen[$r]}" != "$s" ] && { [ -n "${seen[$r]}" ] && echo "strip: $r $s"; seen[$r]=$s; }; done
  n=$(wc -l < $S/build/lay_chan2/seq4.txt); [ $n -gt $seq ] && { tail -n $((n - seq)) $S/build/lay_chan2/seq4.txt | grep -E "failed|no result|end"; seq=$n; }
  sleep 60
done
