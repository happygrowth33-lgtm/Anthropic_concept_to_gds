#!/bin/bash
# The strip before all of its cores are finished: trial.sh <name> [KEY=value ...] [-- options of lay.py add]
# Every core comes from the first of these folders that has it: chan/real (finished: freeze.sh), chan/early (placed, clock tree, not routed: early.sh),
# chan/outl2 (outline: outline.py). Its files are copied to chan/trials/<name>, so that a newer model does not change a run that waits or works.
S=@ROOT@ L=$S/lay; t=$L/chan/trials/$1; shift; keys=()
while [ $# -gt 0 ] && [ "$1" != -- ]; do keys+=("$1"); shift; done; shift
mkdir -p $t; m=; v=
for b in ucie_adapter_wrap hbf_link_dev hbf_route hbf_rd_core hbf_wr_ctl hbf_mgt hbf_blk hbf_boot hbf_dat; do
  f=results/asap7/$b/base; for d in real early outl2; do [ -f $L/chan/$d/$b/views/${b}_TT.lib ] && break; done
  s=$L/chan/$d/$b; mkdir -p $t/$b/$f $t/$b/views; cp -p $s/$f/$b.lef $t/$b/$f/; cp -p $s/views/*.lib $t/$b/views/
  ln -f $t/$b/views/${b}_TT.lib $t/$b/$f/${b}_typ.lib
  if [ -f $s/$f/6_final.gds ]; then cp -p $s/$f/6_final.gds $t/$b/$f/; else cp -p $L/chan/outl2/$b/$f/6_final.gds $t/$b/$f/; fi      # a box: only the finished strip needs shapes
  cp -p $s/run $t/$b/ 2>/dev/null; printf "%-18s %-6s %s\n" $b $d "$(cat $s/run 2>/dev/null)"; m="$m $t/$b"; v="$v $t/$b/views/$b"
done
# clock depth of every core for the clock plan (typical) and for the sign-off (three corners)
for c in TT SS FF; do python3 $L/chan/libsum.py -d $(for x in $v; do [ -f ${x}_$c.lib ] && echo ${x}_$c.lib; done) > $L/flow/hbf_base_die_ch_depths_$c.txt; done
cp $L/flow/hbf_base_die_ch_depths_TT.txt $L/flow/hbf_base_die_ch_depths.txt; cat $L/flow/hbf_base_die_ch_depths.txt
[ -n "$DRY" ] || python3 $L/flow/lay.py add hbf_base_die_ch 1000 FILES="$(tr '\n' ' ' < $L/chan/files.txt) rtl/lay/strip_boxes.sv" PARAMS="STAGES 0" MACROS="${m# }" "${keys[@]}" --src $L/rtl_chan "$@"
