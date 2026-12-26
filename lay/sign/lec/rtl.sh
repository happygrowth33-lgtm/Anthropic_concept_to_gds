#!/bin/bash
# rtl.sh <run> [faults] [seed]: lec_rtl.py on the synthesis of a run; result lay/sign/lec/<block>_rtl.json. PY: folder of the scripts
S=$(cd "$(dirname "$(readlink -f "$0")")/../../.." && pwd); B=${1%%_asap7*}; R=lay/runs/$1; PY=${PY:-lay/flow}
eval $(python3 - "lay/jobs/$1.json" <<'P'
import json, re, sys
from pathlib import Path
j = json.load(open(sys.argv[1])); R = Path(sys.argv[1]).resolve().parent.parent/"runs"; m = []; n = []
for r in j["kv"].get("MACROS", "").split(): k = re.sub(r"_asap7_.*", "", Path(r).name); n.append(k); m += ["-v", f"{R / r}:/macros/{k}:ro"]
if j["kv"].get("RAMS"): m += ["-v", f"{Path(j['kv']['RAMS']).resolve()}:/rams:ro"]
print(f"MOUNT='{' '.join(m)}' MACROS='{' '.join(n)}'")
P
)
mkdir -p lay/sign/lec/tmp_$B
docker run --rm --name sign_rtl_$$ --memory ${MEM:-3000}m --cpus 1 --cpu-shares 16384 -v $R/results/asap7/$B/base:/r:ro -v $PY:/flow:ro -v lay/sign/lec:/lec $MOUNT -e KEEP_TMP=${KEEP_TMP:+/lec/tmp_$B} -e "MACROS=$MACROS" openroad/orfs:latest \
  /opt/orfs-python/bin/python3 /flow/lec_rtl.py /r/1_1_yosys_canonicalize.rtlil /r/1_2_yosys.v $B /lec/${B}_rtl.json ${2:-0} ${3:-1}
