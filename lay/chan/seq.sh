#!/bin/bash
# The tests of the channel one by one on the simulator that is there, each with a device of its own (marks in the flash model outlive a test):
# seq.sh <out file> [test ...]; without names all of them. One line per test: name, passed or failed, time
S=@ROOT@ o=$1; export B=${B:-$S/build/lay_chan}; shift; t=$B/repo/tb/hbf_top/test_hbf_top.py
[ $# = 0 ] && set -- $(sed -n 's/^async def \([a-z_]*\)(dut).*/\1/p' $t)
: > $o; for c in "$@"; do
  KEEP=1 CASE="\.$c\$" lay/chan/test.sh keep hbf_top top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4
  l=$B/hbf_top_top.log; r=$(grep -a -o "test_hbf_top.$c \(passed\|failed\)" $l | tail -1); echo "$(date -u +%H:%M) ${r:-$c no result}" >> $o
  case "$r" in *failed|"") cp $l $B/seq_$c.log ;; esac
done; echo "end $(grep -c passed $o) passed of $#" >> $o
