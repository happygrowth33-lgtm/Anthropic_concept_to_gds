#!/bin/bash
# tree_try.sh <run> 3_place [PLACE=1] [GIVEN=/out/s2/delays.txt] [OUT=name]: tree_try.tcl in a small container of its own
S=$S; run=$1; stage=$2; shift 2; b=${run%%_asap7*}; e=(); for k in "$@"; do e+=(-e "$k"); done
j=lay/jobs/$run.json; m=(); names=""
for r in $(python3 -c "import json; print(json.load(open('$j'))['kv'].get('MACROS', ''))"); do [[ $r = /* ]] || r=lay/runs/$r; n=$(basename $r); n=${n%%_asap7*}; m+=(-v $r:/macros/$n:ro); names="$names $n"; done
exec docker run --rm --name read_tree --cpus 1 --cpu-shares 18432 -m 3000m -v lay/read:/read:ro -v lay/flow:/flow:ro -v lay/runs/$run:/work:ro -v lay/flow:/proj/flow:ro -v lay/read/try:/out -v lay/read/rams:/rams:ro "${m[@]}" -e SCRIPTS_DIR=/OpenROAD-flow-scripts/flow/scripts -e BLOCK=$b -e STAGE=$stage -e MACROS="$names" "${e[@]}" \
  openroad/orfs:latest timeout 6000 /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /read/tree_try.tcl
