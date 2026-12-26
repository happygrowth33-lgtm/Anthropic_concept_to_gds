#!/bin/bash
# synth_mark.sh <run> <block> [macro run ...]: the netlist of the synthesis as gates_in.sh makes it for the simulator, only its mark (12 digits), to
# compare with the mark that a test log names
S=$(cd "$(dirname "$(readlink -f "$0")")/../../.." && pwd); r=$1 b=$2; shift 2; w=lay/sign/synth_mark/$r; mkdir -p $w; m=() names=""
for x in "$@"; do n=${x%%_asap7_*}; m+=(-v lay/runs/$x:/macros/$n:ro); names="$names $n"; done
rams=$(python3 -c "import json; print(json.load(open('lay/jobs/$r.json'))['kv'].get('RAMS',''))"); [ -n "$rams" ] && m+=(-v $rams:/rams:ro)
docker run --rm --name sign_mark_$$ --memory 1500m --cpu-shares 8192 -v lay/runs/$r/results:/work/results:ro -v $w:/work -v lay/flow:/proj/flow:ro "${m[@]}" -e NODE=asap7 -e BLOCK=$b -e "MACROS=$names" openroad/orfs:latest bash -c "sed 's/6_final.v/1_2_yosys.v/' /proj/flow/gates_in.sh | bash"
echo "$r $(zcat $w/gates/${b}_gl.v.gz | sha256sum | cut -c1-12) $(sha256sum lay/runs/$r/results/asap7/$b/base/1_2_yosys.v | cut -c1-12)"; rm -rf $w
