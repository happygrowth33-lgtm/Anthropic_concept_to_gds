#!/bin/bash
# hold.sh <run> <stage>: hold.tcl in a small container of its own. OLD=<macro run> NEW=<macro run> before it: with the models of another version of a macro
S=$S; run=$1; stage=$2; shift 2; b=${run%%_asap7*}; e=(); for k in "$@"; do e+=(-e "$k"); done
j=lay/jobs/$run.json; m=(); names=""
for r in $(python3 -c "import json; print(json.load(open('$j'))['kv'].get('MACROS', ''))"); do r=${r/${OLD:-no macro}/$NEW}; [[ $r = /* ]] || r=lay/runs/$r; n=$(basename $r); n=${n%%_asap7*}; m+=(-v $r:/macros/$n:ro); names="$names $n"; done
exec docker run --rm --name read_hold --cpus 1 --cpu-shares 18432 -m 2000m -v lay/read:/read:ro -v lay/flow:/flow:ro -v lay/runs/$run:/work:ro -v lay/runs/$run/src:/proj:ro -v lay/read/try:/out -v lay/read/rams:/rams:ro "${m[@]}" -e SCRIPTS_DIR=/OpenROAD-flow-scripts/flow/scripts -e BLOCK=$b -e STAGE=$stage -e MACROS="$names" "${e[@]}" \
  openroad/orfs:latest timeout 2400 /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /read/hold.tcl
