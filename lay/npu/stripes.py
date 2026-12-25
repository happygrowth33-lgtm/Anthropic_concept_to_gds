#!/usr/bin/env python3
"""Does every piece of a row of cells between macros have a pair of M5 stripes?   python3 stripes.py <block> <pitch> [first]   (first centre 0.780 um)
Reads flow/<block>_place.txt, the outlines of the memories (npu_rams) and the width of the core from flow/<block>.mk."""
import json, re, sys
from pathlib import Path
L = Path(__file__).resolve().parent.parent; b, pitch, first = sys.argv[1], float(sys.argv[2]), float((sys.argv + ["", "0.78"])[3] or 0.78)
mk = (L / f"flow/{b}.mk").read_text(); W, H = (float(re.search(rf"^CORE_{x} = ([\d.]+)", mk, re.M)[1]) for x in "WH")
pins = {}; lef = L / "runs" / next(p.name for p in (L / "runs").glob(f"{b}_asap7_1000_cg")) / "results/asap7" / b / "base/1_2_yosys.v"
kv = json.loads((L / f"jobs/{b}_asap7_1000_cg.json").read_text())["kv"]; size = {}
for f in Path(kv["RAMS"]).glob("*.lef"):
    for m, w, h in re.findall(r"MACRO (\S+).*?SIZE ([\d.]+) BY ([\d.]+)", f.read_text(), re.S): size[m] = (float(w), float(h))
rows = [q.split() for q in (L / f"flow/{b}_place.txt").read_text().splitlines() if q and q[0] != "#"]
heights = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}                    # pattern in the name of the instance -> memory
box = []
for n, x, y, o in rows:
    m = next((v for k, v in heights.items() if k in n), None) or next(iter(size)); w, h = size[m]; box.append((float(x), float(y), float(x) + w, float(y) + h))
ys = sorted({q[1] - 0.54 for q in box} | {q[3] + 0.54 for q in box} | {0.54, H - 0.54}); st = [first + pitch * i for i in range(2000) if first + pitch * i < W - 0.54]; out = {}
for a, c in zip(ys, ys[1:]):
    if c - a < 0.3: continue
    m, x, free = (a + c) / 2, 0.54, []
    for l, r in sorted((q[0] - 0.54, q[2] + 0.54) for q in box if q[1] - 0.54 < m < q[3] + 0.54):
        if l - x > 0.27: free.append((x, l))
        x = max(x, r)
    if W - 0.54 - x > 0.27: free.append((x, W - 0.54))
    for l, r in free:
        if not any(l + 0.05 < s and s + 0.096 < r - 0.05 for s in st): out.setdefault((round(l, 3), round(r, 3)), []).append((round(a, 2), round(c, 2)))
print(f"{b}, M5 every {pitch} um: {len(out)} pieces of rows without a pair of stripes", *list(out.items())[:12], sep="\n")
