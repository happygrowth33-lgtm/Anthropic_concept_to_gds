#!/bin/bash
# tree.sh <run> [stage, default 4_1_cts; 6_final takes the extracted wires] : delay of the clock tree, see tree.tcl
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; st=${2:-4_1_cts}; R=lay/runs/$1/results/asap7/$b/base
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
[ $st = 6_final ] && v+=(-e SPEF=/r/6_final.spef)
docker run --rm --name lay_host_tree --cpus 1 --cpu-shares 16384 -m 1500m -v $R:/r:ro -v lay/host:/h:ro "${v[@]}" -e ODB=/r/$st.odb -e SDC=/r/$st.sdc ${CLOCK:+-e CLOCK=$CLOCK} openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/tree.tcl 2>&1 | grep -v "WARNING\|agent-proxy" | tail -${N:-14}
