#!/bin/bash
# Clock limit and worst path after synthesis, without wires, for a run made with target synth.
#   flow/synth_sta.sh <block> <asap7|gt3|gt2n> <clock ps>      (same PARAMS as the run)
set -euo pipefail
block=$1 node=$2 ps=$3
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_${node}_${ps}${PARAMS:+_${PARAMS// /}}
docker run --rm --cpus 1 -v "$root:/proj:ro" -v "$work:/work:ro" -e NODE="$node" -e BLOCK="$block" \
  "${ORFS_IMAGE:-openroad/orfs:latest}" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash \
  /proj/flow/synth_sta.tcl | grep -vE 'WARNING|^$'
