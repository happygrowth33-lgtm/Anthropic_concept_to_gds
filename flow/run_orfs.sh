#!/bin/bash
# RTL to GDS with OpenROAD-flow-scripts in its official container.
#   flow/run_orfs.sh <block> <asap7|gt3|gt2n> <clock ps> [utilization %] [make target]
#   PARAMS="SLOT_LG 8" flow/run_orfs.sh ...     other parameters; the run gets its own folder, ..._SLOT_LG8
#   FILES="rtl/hbf/a.sv rtl/hbf/b.sv" flow/run_orfs.sh ...   a block made of several files
#   GATE=1 flow/run_orfs.sh ...                 registers with an enable get clock gates; folder ..._cg
#   FILES=flow/noc_wire.sv LENGTH=1000 flow/run_orfs.sh noc_wire asap7 1000    a strip of that many um
# The other scripts take what follows the node in the folder name as their clock: "800_cg".
set -euo pipefail
block=$1 node=$2 ps=$3 util=${4:-60} target=${5:-finish}
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_${node}_${ps}${PARAMS:+_${PARAMS// /}}${LENGTH:+_L$LENGTH}${GATE:+_cg}
mkdir -p "$work"
docker run --rm --cpus "${CPUS:-2}" -v "$root:/proj:ro" -v "$work:/work" \
  -e BLOCK="$block" -e NODE="$node" -e CLK_PS="$ps" -e UTIL="$util" -e NUM_CORES="${CPUS:-2}" -e PARAMS="${PARAMS:-}" -e FILES="${FILES:-}" \
  -e LENGTH="${LENGTH:-}" -e GATE="${GATE:-}" \
  "${ORFS_IMAGE:-openroad/orfs:latest}" bash -lc \
  "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1 && make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work $target" \
  > "$work/flow.log" 2>&1
