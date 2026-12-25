#!/bin/bash
# sync_check.sh <run folder> [block, default hbf_sync_all] : the synchroniser pairs of a finished layout in all three corners, see sync_check.tcl
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); R=$(realpath $1); b=${2:-hbf_sync_all}
for c in ${CORNERS:-TT SS FF}; do
  docker run --rm --name lay_host_check --cpus 1 --cpu-shares 16384 -m 1500m -v $R:/work:ro -v lay/flow:/proj/flow:ro -v lay/host:/h:ro -e CORNER=$c -e BLOCK=$b openroad/orfs:latest \
    /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/sync_check.tcl 2>&1 | grep -v "WARNING\|agent-proxy\|^$\|warning" | tail -${N:-6}
done
