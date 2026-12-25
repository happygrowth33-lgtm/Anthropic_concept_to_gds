#!/bin/bash
# The ways of the strip with the pins of its cores at three corners, after the clock tree of a trial: after.sh <run> [step, 4_1_cts]
# Leaves see/out/<run>_<corner>.txt and see/out/<run>_ways.txt (one line per corner, the input of whole.py), then prints the clock of the whole channel.
S=@ROOT@/lay/chan; r=$1 st=${2:-4_1_cts}; w=$S/see/out/${r}_ways.txt; rm -f $w
for c in TT SS FF; do
  o=$S/see/out/${r}_$c.txt; CORNER=$c $S/see/paths.sh $r $st 60 > $o 2>&1
  a=$(sed -n '/^== max/{n;p}' $o) b=$(sed -n '/^== min/{n;p}' $o)
  [ -n "$a" ] && echo "$c $(echo $a | cut -d' ' -f1) $(echo $b | cut -d' ' -f1) $(echo $a | cut -d' ' -f3-)" >> $w
done
cat $w; python3 $S/whole.py $w
