#!/bin/bash
# run.sh <run> [faults] [seed]: flow/lec.py on a finished run; result lay/sign/lec/<block>.json
S=$(cd "$(dirname "$(readlink -f "$0")")/../../.." && pwd); B=${1%%_asap7*}; R=lay/runs/$1
eval $(python3 - "lay/jobs/$1.json" <<'P'
import json, re, sys
from pathlib import Path
j = json.load(open(sys.argv[1])); R = Path(sys.argv[1]).resolve().parent.parent/"runs"; m = []; n = []
for r in j["kv"].get("MACROS", "").split(): k = re.sub(r"_asap7_.*", "", Path(r).name); n.append(k); m += ["-v", f"{R / r}:/macros/{k}:ro"]
if j["kv"].get("RAMS"): m += ["-v", f"{Path(j['kv']['RAMS']).resolve()}:/rams:ro"]
print(f"MOUNT='{' '.join(m)}' MACROS='{' '.join(n)}'")
P
)
docker run --rm --name sign_lec --memory ${MEM:-3000}m --cpus 1 --cpu-shares 16384 -v $R/results/asap7/$B/base:/r:ro -v lay/flow:/flow:ro -v lay/sign/lec:/lec $MOUNT -e "MACROS=$MACROS" openroad/orfs:latest \
  /opt/orfs-python/bin/python3 /flow/lec.py /r/1_2_yosys.v /r/6_final.v $B /lec/$B.json ${2:-0} ${3:-1}
