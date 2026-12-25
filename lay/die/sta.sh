#!/bin/bash
# Timing between the parts of the die at three corners: sta.sh ["TT SS FF"] -> out/sta/table.txt
S=$S; D=lay/die; cd $D
MEM=${MEM:-1000m} ./c.sh sta.py || exit 1
docker run --rm --name die_sta_$$ --cpus 1 --cpu-shares 4096 -m ${MEM:-1000m} -v "$D:$D" -w "$D/out/sta" -e D="$D" -e SHOW="$SHOW" openroad/orfs:latest bash -c '
rm -f sta_??.log; for c in '"${1:-TT SS FF}"'; do CORNER=$c /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_splash $D/sta.tcl > sta_$c.log 2>&1 || { echo "$c failed"; tail -5 sta_$c.log; }; done
grep -h "^ROW" sta_??.log | sed "s/^ROW //" > table.txt; cat table.txt'
