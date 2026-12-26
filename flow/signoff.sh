#!/bin/bash
# Timing at every corner the PDK has, and power, for a finished run.
#   flow/signoff.sh <block> <asap7|gt3|gt2n> <clock ps> [corners, default all: "FF TT SS" on ASAP7, TT elsewhere]
set -euo pipefail
block=$1 node=$2 ps=$3
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_${node}_${ps}
if [ "$node" = asap7 ]; then corners=${4:-FF TT SS}; else corners=TT; fi
mounts=()
for r in ${MACRO_RUNS:-}; do m=$(ls "$r/results/$node"); mounts+=(-v "$r:/macros/$m:ro"); done
[ -z "${RAMS:-}" ] || mounts+=(-v "$RAMS:/rams:ro")
for c in $corners; do
  docker run --rm --cpus 1 -v "$root:/proj:ro" -v "$work:/work:ro" \
    ${MACRO_RUN:+-v "$MACRO_RUN:/macro:ro"} "${mounts[@]}" \
    -e NODE="$node" -e BLOCK="$block" -e CORNER="$c" -e CLK_PS="$ps" \
    -e CLK_UNCERT_SETUP="${CLK_UNCERT_SETUP:-}" -e CLK_UNCERT_HOLD="${CLK_UNCERT_HOLD:-}" \
    -e OCV_EARLY="${OCV_EARLY:-}" -e OCV_LATE="${OCV_LATE:-}" \
    "${ORFS_IMAGE:-openroad/orfs:latest}" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /proj/flow/signoff.tcl \
    | grep -vE 'WARNING|^$' > "$work/signoff_$c.txt"
  grep -E 'SIGNOFF|POWER|^Total' "$work/signoff_$c.txt"
done
