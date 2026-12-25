#!/bin/bash
# early.sh <cell of the die> ["TT SS FF"]: models of a run that has its clock tree but no routing yet -> out/early (used by EARLY=1 ./sta.sh)
S=$S; D=lay/die; n=$1; b=${n%_[01]}; r=lay/runs/$($S/eda/bin/python3 -c "import json; print(json.load(open('$D/runs.json'))['$n'])")
for c in ${2:-TT SS FF}; do
  docker run --rm --name die_early_$$ --cpus 1 --cpu-shares 4096 -m ${MEM:-1000m} -v $r/src:/proj:ro -v $r:/work:ro -v $D/early.tcl:/early.tcl:ro -v $D/out/early:/out ${PATHS:+-e "PATHS=$PATHS"} -e CORNER=$c -e BLOCK=$b -e NAME=$n -e CLK_PS=$([ $b = hbf_die_aon ] && echo 5000 || echo 1000) \
    openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_splash /early.tcl > $D/out/early/${n}_$c.log 2>&1; grep "^EARLY\|ERROR" $D/out/early/${n}_$c.log
done
