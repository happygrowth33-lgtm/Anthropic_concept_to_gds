#!/usr/bin/env python3
"""guides.py <run>: where the global router has put the long wires: per layer the length of all guides, and of runs longer than 60 and 120 um in one piece on that layer"""
import collections, re, sys
from pathlib import Path
r = sys.argv[1]; b = re.sub(r"_asap7_.*", "", r); f = f"{Path(__file__).resolve().parents[2]}/lay/runs/{r}/results/asap7/{b}/base/route.guide"
U = 1000.0 if len(sys.argv) < 3 else float(sys.argv[2]); tot, l60, l120, nets = collections.Counter(), collections.Counter(), collections.Counter(), collections.defaultdict(set); net = None; worst = []
for l in open(f):
    w = l.split()
    if len(w) == 1 and w[0] not in "()": net = w[0]
    elif len(w) == 5:
        x0, y0, x1, y1 = (int(v) / U for v in w[:4]); d = max(x1 - x0, y1 - y0) - min(x1 - x0, y1 - y0); tot[w[4]] += d
        if d > 60: l60[w[4]] += d
        if d > 120: l120[w[4]] += d; nets[w[4]].add(net); worst.append((d, w[4], net))
print("layer    all mm   >60 um  >120 um   nets with a piece >120 um")
for k in sorted(tot): print(f"{k:5} {tot[k] / 1000:9.1f} {l60[k] / 1000:8.1f} {l120[k] / 1000:8.1f} {len(nets[k]):6}")
for d, k, n in sorted((x for x in worst if x[1] in ("M2", "M3")), reverse=True)[:12]: print(f"{d:7.1f} {k} {n}")
