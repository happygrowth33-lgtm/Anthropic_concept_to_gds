#!/bin/bash
# pairs.sh <run> <stage> OUT=<name>: pairs.tcl in a small container of its own, results in read/sched
S=$S; run=$1; stage=$2; shift 2; b=${run%%_asap7*}; e=(); for k in "$@"; do e+=(-e "$k"); done
j=lay/jobs/$run.json; m=(); names=""
for r in $(python3 -c "import json; print(json.load(open('$j'))['kv'].get('MACROS', ''))"); do [[ $r = /* ]] || r=lay/runs/$r; n=$(basename $r); n=${n%%_asap7*}; m+=(-v $r:/macros/$n:ro); names="$names $n"; done
exec docker run --rm --name read_prof --cpus 1 --cpu-shares 18432 -m 2500m -v lay/read:/read:ro -v lay/flow:/flow:ro -v lay/runs/$run:/work:ro -v lay/read/rams:/rams:ro -v lay/read/sched:/out "${m[@]}" -e BLOCK=$b -e STAGE=$stage -e MACROS="$names" "${e[@]}" \
  openroad/orfs:latest timeout 2400 /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /read/pairs.tcl
