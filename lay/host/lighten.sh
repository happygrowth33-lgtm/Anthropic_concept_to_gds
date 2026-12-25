#!/bin/bash
# lighten.sh <run> ... : a run that waits for its second phase gives back the room of its older databases (floor plan, placement). They become empty
# files with their old times, so make sees nothing to repeat; the second phase reads 4_cts.odb only (make -n finish: 5_1_grt ... 6_final).
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
for r in "$@"; do
  R=lay/runs/$r; b=$(ls -d $R/results/asap7/*/base | head -1); st=$(cat $R/state 2>/dev/null || echo queued)
  { [ -f $R/quick.done ] && [ -f $b/4_cts.odb ] && { [ -z "$st" ] || [ "$st" = queued ]; } && [ ! -f $b/5_1_grt.odb ]; } || { echo "$r: not waiting for its second phase ($st)"; continue; }
  a=$(du -sm $R | cut -f1); for f in $b/2_*.odb $b/3_*.odb; do t=$(stat -c %y $f); truncate -s 0 $f; touch -d "$t" $f; done
  cmp -s $b/4_1_cts.odb $b/4_cts.odb && ln -f $b/4_1_cts.odb $b/4_cts.odb
  echo "$r: $a -> $(du -sm $R | cut -f1) MB"
done
