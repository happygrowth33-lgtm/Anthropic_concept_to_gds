#!/bin/bash
# who_drives.sh <run> <load in fF> [stage] : per bus and driver: number, distance and edge at the output pins
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; st=${3:-4_1_cts}; R=lay/runs/$1/results/asap7/$b/base
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
docker run --rm --name lay_host_edge --cpus 1 --cpu-shares 16384 -m 1500m -v $R:/r:ro -v lay/host:/h:ro "${v[@]}" -e LOAD=$2 -e ODB=/r/$st.odb -e SDC=/r/$st.sdc openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/who_drives.tcl 2>&1 | grep "^D " > $S/build/lay_host/who_$b.txt
python3 - $S/build/lay_host/who_$b.txt <<'PY'
import sys, collections
g=collections.defaultdict(list); m=collections.defaultdict(list)
for l in open(sys.argv[1]):
    _,bus,cell,far,s,more=l.split(); g[bus].append((float(s),float(far),cell,int(more))); m[cell].append((float(s),float(far)))
print("driver        pins  far median/max um   edge median/max ps")
for c,x in sorted(m.items(), key=lambda t:-len(t[1]))[:14]:
    s=sorted(a for a,_ in x); f=sorted(b for _,b in x); print(f"{c:26s} {len(x):5d} {f[len(f)//2]:6.1f} {f[-1]:6.1f}  {s[len(s)//2]:5.0f} {s[-1]:5.0f}")
print("bus: pins, over 100 ps, over 200 ps, worst edge, longest way")
for b,x in sorted(g.items(), key=lambda t:-max(a[0] for a in t[1]))[:14]: print(f"  {b:16s} {len(x):5d} {sum(a[0]>100 for a in x):5d} {sum(a[0]>200 for a in x):5d} {max(a[0] for a in x):5.0f} {max(a[1] for a in x):6.1f}")
PY
