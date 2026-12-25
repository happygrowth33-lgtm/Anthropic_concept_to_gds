#!/bin/bash
# ports_try.sh <run> : flow/host_ports.tcl on the placed design with its clock tree, wires estimated, 30 fF at the outputs, TT; writes nothing
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; R=lay/runs/$1/results/asap7/$b/base
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
docker run --rm --name lay_host_edge --cpus 1 --cpu-shares 16384 -m 1000m -v $R:/r:ro -v lay/host:/h:ro -v lay/flow:/proj/flow:ro "${v[@]}" -e ODB=/r/4_1_cts.odb -e SDC=/r/4_1_cts.sdc \
  -e CELL_PAD_IN_SITES_DETAIL_PLACEMENT=${PAD:-0} openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/ports_try.tcl > $S/build/lay_host/ports_$b.log 2>&1; echo "exit $?"
grep "^TRY\|^port_\|^host_ports\|ERROR\|rror:\|displacement\|HPWL\|legaliz" $S/build/lay_host/ports_$b.log | cut -c1-200
