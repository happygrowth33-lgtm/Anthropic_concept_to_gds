#!/bin/bash
# Timing of a link between two routed tiles that touch: extraction, the pair, then set-up and hold of every wire against its own clock at TT, SS and FF.
#   flow/soc_link_sta.sh <folder of a run of soc_trial> [corners]        WIRES=grt: the run has reached the global routes only
set -euo pipefail
run=$(cd "$1" && pwd); corners=${2:-"TT SS FF"}; root=$(cd "$(dirname "$0")/.." && pwd); out=$run/link${WIRES:+_$WIRES}; mkdir -p "$out"
or() { docker run --rm --cpus 1 -v "$root:/proj:ro" -v "$run:/work:ro" -v "$out:/out" "$@"; }
image=${ORFS_IMAGE:-openroad/orfs:latest}; bin=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
base=/work/results/asap7/soc_trial/base; stage=5_2_route; [ "${WIRES:-}" = grt ] && stage=5_1_grt
[ -s "$out/tile.spef" ] || or -e WIRES="${WIRES:-}" -e GUIDES=$base/route.guide -e ODB=$base/$stage.odb "$image" $bin -exit -no_init -no_splash /proj/flow/soc_link_dump.tcl > "$out/dump.log" 2>&1
python3 "$root/flow/soc_link_pair.py" "$out"
rc=0
for c in $corners; do
  or -e CORNER=$c "$image" $bin -exit -no_init -no_splash /proj/flow/soc_link_sta.tcl > "$out/$c.log" 2>&1 || rc=1
  grep "^LINK\|^Error\|ERROR" "$out/$c.log" || rc=1
done
exit $rc
