#!/bin/bash
# inside.sh <block> <run> <port> ...: the slowest way behind an input or in front of an output of a core, inside it (inside.tcl)
S=@ROOT@ b=$1 r=lay/runs/$2; shift 2
V=$(python3 - ${r##*/} <<'P'
import json, re, sys
from pathlib import Path
L = "@ROOT@/lay/"; kv = json.load(open(f"{L}jobs/{sys.argv[1]}.json"))["kv"]; v = []
for m in kv.get("MACROS", "").split():
    p = Path(m) if m.startswith("/") else Path(L + "runs/" + m); v += ["-v", f"{p}:/macros/{re.sub(r'_asap7_.*', '', p.name)}:ro"]
if kv.get("RAMS"): v += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
print(" ".join(v))
P
)
docker run --rm --name chan_inside --memory 2000m --cpu-shares 16384 $V -v $r:/in:ro -v lay/chan/see/inside.tcl:/t.tcl:ro -e BLOCK=$b -e "PINS=$*" openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /t.tcl 2>&1 | grep -v "WARNING\|LEF file\|^$"
