#!/bin/bash
# paths.sh <run> [stage] : the worst ways between registers by group of end points, and the worst one in full (build/lay_host/paths_<block>.txt)
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; st=${2:-4_1_cts}; R=lay/runs/$1/results/asap7/$b/base; O=$S/build/lay_host/paths_$b.txt
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
docker run --rm --name lay_host_edge --cpus 1 --cpu-shares 16384 -m 1000m -v $R:/r:ro -v lay/host:/h:ro "${v[@]}" -e ODB=/r/$st.odb -e SDC=/r/$st.sdc openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/paths.tcl > $O 2>&1
python3 - $O <<'PY'
import sys,re,collections
g=collections.defaultdict(list)
for l in open(sys.argv[1]):
    if l.startswith("E "):
        _,s,a,b=l.split(); n=lambda x: re.sub(r"\[?\d+\]?","#",re.sub(r"\$.*","",x)); g[n(a),n(b)].append(float(s))
for (a,b),v in sorted(g.items(),key=lambda t:min(t[1]))[:18]: print(f"{min(v):7.1f} {len(v):4d}  {a} -> {b}")
PY
