#!/bin/bash
# gates_early.sh <run> [stage] -- <arguments of gate_test.py> : tries the netlist test of a block before its layout is finished, on the netlist
# of the synthesis (stage 1_2_yosys.v). A folder of links that looks like the queue's own holds the run, so gate_test.py stays as it is.
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); E=$S/build/lay_host/early; r=$1; shift; st=1_2_yosys.v; [ "$1" != -- ] && { st=$1; shift; }; shift
b=${r%%_asap7_*}; W=$E/lay/runs/$r; mkdir -p $W/gates $E/lay/jobs; ln -sfn $S/eda $E/eda; ln -sfn lay/runs/$r/src $W/src
ln -sf lay/runs/$r/sources.json $W/sources.json; ln -sf lay/jobs/$r.json $E/lay/jobs/$r.json
new=lay/runs/$r/results/asap7/$b/base/$st; [ -f $new ] || { echo "no $new"; exit 1; }
if [ ! -f $W/gates/${b}_gl.v.gz ] || [ $new -nt $W/gates/${b}_gl.v.gz ]; then
  rams=$(python3 -c "import json;print(json.load(open('lay/jobs/$r.json'))['kv'].get('RAMS',''))"); T=$(mktemp -d $E/t.XXXX); mkdir -p $T/results/asap7/$b/base; cp $new $T/results/asap7/$b/base/6_final.v
  docker run --rm --name lay_host_gates --cpus 1 --cpu-shares 16384 -m 1200m -v $T:/work -v lay/flow:/proj/flow:ro ${rams:+-v $rams:/rams:ro} -e BLOCK=$b -e NODE=asap7 -e MACROS= openroad/orfs:latest \
    bash /proj/flow/gates_in.sh 2>&1 | tail -3
  cp $T/gates/${b}_gl.v.gz $W/gates/; rm -rf $T
fi
ls -la $W/gates | tail -1
LAY_HOME=$E/lay python3 lay/flow/gate_test.py $r --tree $E/$b "$@"
