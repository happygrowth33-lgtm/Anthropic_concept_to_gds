#!/bin/bash
# Models of a core that is placed and has its clock tree but is not routed yet, for trials of the strip: early.sh <block> <run> <TT|SS|FF>
# One corner per call, so that every call stays short. Result: chan/early/<block>, the same folders as a finished run (trial.sh takes them until the core is finished).
S=@ROOT@ b=$1 r=lay/runs/$2 c=$3 d=lay/chan/early/$1; f=results/asap7/$b/base; mkdir -p $d/$f $d/views; [ "$(cat $d/run 2>/dev/null)" = $2 ] || rm -f $d/numbers.txt; echo $2 > $d/run
[ $b = hbf_base_die_ch ] && CLK=lclk      # the strip itself: its model is for the die level
RC=$(sed -n 's/^export LAYER_PARASITICS_FILE *= *//p' $r/src/flow/$b.mk)      # the wires as the layout itself estimates them
eval "$(python3 - $2 <<'P'
import json, re, sys, shlex
from pathlib import Path
L = "@ROOT@/lay/"; kv = json.load(open(f"{L}jobs/{sys.argv[1]}.json"))["kv"]; v = []; n = []
for m in kv.get("MACROS", "").split():
    p = Path(m) if m.startswith("/") else Path(L + "runs/" + m); k = re.sub(r"_asap7_.*", "", p.name); n.append(k); v += ["-v", f"{p}:/macros/{k}:ro"]
if kv.get("RAMS"): v += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
print("V=" + shlex.quote(" ".join(v)) + "\nN=" + shlex.quote(" ".join(n)))
P
)"
docker run --rm --name chan_early --memory 1000m --memory-swap 1000m --cpu-shares 16384 $V -v $r:/in:ro -v $r/src/flow:/proj/flow:ro -v lay/flow:/flow:ro -v ${TCL:-lay/chan/early.tcl}:/early.tcl:ro -v ${OUT:-$d}:/out ${CLK:+-e CLK_PORT=$CLK} ${RC:+-e RC=$RC} -e BLOCK=$b -e CORNER=$c -e "MACROS=$N" \
  openroad/orfs:latest bash -c 'time /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /early.tcl' 2>&1 | grep -v "WARNING\|LEF file\|^$\|^sys" | tee /dev/stderr | grep "^EARLY" >> $d/numbers.txt   # read by whole.py, the last line of a corner counts
