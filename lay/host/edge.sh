#!/bin/bash
# edge.sh <run> "<ports>" ["<ports with their whole path>"] [stage, default 4_1_cts; 6_final takes the extracted wires] , see edge.tcl
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; st=${4:-4_1_cts}; R=lay/runs/$1/results/asap7/$b/base
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
[ $st = 6_final ] && v+=(-e SPEF=/r/6_final.spef)
docker run --rm --name lay_host_edge --cpus 1 --cpu-shares 16384 -m 1500m -v $R:/r:ro -v lay/host:/h:ro "${v[@]}" -e ODB=/r/$st.odb -e SDC=/r/$st.sdc -e PORTS="$2" -e FULL="$3" openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/edge.tcl 2>&1 | grep -v "WARNING\|agent-proxy" | sed -n '/EDGE/,$p'
