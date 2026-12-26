#!/bin/bash
# RTL to GDS with OpenROAD-flow-scripts in its official container.
#   flow/run_orfs.sh <block> <asap7|gt3|gt2n> <clock ps> [utilization %] [make target]
#   PARAMS="SLOT_LG 8" flow/run_orfs.sh ...     other parameters; the run gets its own folder, ..._SLOT_LG8
#   FILES="rtl/hbf/a.sv rtl/hbf/b.sv" flow/run_orfs.sh ...   a block made of several files
#   GATE=1 flow/run_orfs.sh ...                 registers with an enable get clock gates; folder ..._cg
#   FILES=flow/noc_wire.sv LENGTH=1000 flow/run_orfs.sh noc_wire asap7 1000    a strip of that many um
#   HARD="92.016 91.8" IO_LATENCY=140 flow/run_orfs.sh pe_row_fp4 asap7 800 0 generate_abstract    a macro of that size for a larger block; folder ..._hard
#   MACRO_RUN=<folder of that run> IO_LATENCY=400 flow/run_orfs.sh pe_group_fp4 asap7 1000    eight such macros, floorplan in flow/pe_group_fp4.mk;
#                                               IO_LATENCY: delay of the clock tree in ps, the neighbours have it too
#   MACRO_RUNS="<folder> <folder>" RAMS=<folder> flow/run_orfs.sh ...    blocks laid out before and memories (flow/ram_macro.py) as macros
#   KEEP=2000 flow/run_orfs.sh ...              modules of more than that many gates stay modules of their own; folder ..._keep
# The other scripts take what follows the node in the folder name as their clock: "800_cg".
set -euo pipefail
block=$1 node=$2 ps=$3 util=${4:-60} target=${5:-finish}
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_${node}_${ps}${PARAMS:+_${PARAMS// /}}${LENGTH:+_L$LENGTH}${GATE:+_cg}${KEEP:+_keep}${HARD:+_hard}
mkdir -p "$work"
mounts=() macros=
for r in ${MACRO_RUNS:-}; do m=$(ls "$r/results/$node"); mounts+=(-v "$r:/macros/$m:ro"); macros+="$m "; done
[ -z "${RAMS:-}" ] || mounts+=(-v "$RAMS:/rams:ro")
docker run --rm --cpus "${CPUS:-2}" -v "$root:/proj:ro" -v "$work:/work" \
  -e BLOCK="$block" -e NODE="$node" -e CLK_PS="$ps" -e UTIL="$util" -e NUM_CORES="${CPUS:-2}" -e PARAMS="${PARAMS:-}" -e FILES="${FILES:-}" \
  -e LENGTH="${LENGTH:-}" -e GATE="${GATE:-}" -e KEEP="${KEEP:-}" \
  -e HARD="${HARD:-}" -e IO_LATENCY="${IO_LATENCY:-0}" ${MACRO_RUN:+-v "$MACRO_RUN:/macro:ro"} \
  -e CLK_UNCERT_SETUP="${CLK_UNCERT_SETUP:-}" -e CLK_UNCERT_HOLD="${CLK_UNCERT_HOLD:-}" \
  -e OCV_EARLY="${OCV_EARLY:-}" -e OCV_LATE="${OCV_LATE:-}" \
  "${mounts[@]}" -e MACROS="$macros" \
  "${ORFS_IMAGE:-openroad/orfs:latest}" bash -lc \
  "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1 && make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work $target" \
  > "$work/flow.log" 2>&1
