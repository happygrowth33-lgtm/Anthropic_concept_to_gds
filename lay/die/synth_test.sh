#!/bin/bash
# synth_test.sh <cell of the die> ...: the bench of a macro on the netlist of its synthesis (stage 1_2_yosys.v), RTL and netlist side by side, long before
# the layout is finished. Answers the step "read" of the sign-off: has the synthesis read the RTL as the simulator does. Prints one line per run
# with both marks, for lay/plan/synth_tests.json. The same benches run on the finished netlist (tb/hbf_die_parts/run.sh).
S=$S; D=lay/die; O=$D/out/synth; mkdir -p $O
mark() { sha256sum | cut -c1-12; }
for n in "$@"; do
  b=${n%_[01]}; r=$($S/eda/bin/python3 -c "import json; print(json.load(open('$D/runs.json'))['$n'])"); net=lay/runs/$r/results/asap7/$b/base/1_2_yosys.v
  [ -f $net ] || { echo "$r: no netlist of the synthesis yet"; continue; }
  T=$(mktemp -d $O/t.XXXX); mkdir -p $T/results/asap7/$b/base; cp $net $T/results/asap7/$b/base/6_final.v
  docker run --rm --name die_gates_$$ --cpus 1 --cpu-shares 4096 -m 1500m -v $T:/work -v lay/flow:/proj/flow:ro -e BLOCK=$b -e NODE=asap7 -e MACROS= openroad/orfs:latest \
    bash /proj/flow/gates_in.sh 2>&1 | tail -3
  g=$O/${r}_gl.v.gz; mv $T/gates/${b}_gl.v.gz $g && rm -r $T
  case $n in *_band_0) w=band o=0 ;; *_band_1) w=band o=1 ;; *_pins) w=chain o=0 ;; *_aon) w=aon o=0 ;; esac
  SEEDS="${SEEDS:-1 2}" ODD=$o BUILD_ROOT=$S/build/lay_die/synth tb/hbf_die_parts/run.sh $w $g > $O/$r.log 2>&1; e=$?
  echo "$r synthesis $(mark < $net) netlist $(gunzip -c $g | mark) bench run.sh $w exit $e: $(tail -${LINES_OF_LOG:-2} $O/$r.log | tr '\n' ';' | cut -c1-300)"
done
