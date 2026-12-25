#!/usr/bin/env python3
"""cong.py <run>: wires too many on the grid of the global router, sum and worst places (20 um) of every report"""
import collections, glob, re, sys, time, os
from pathlib import Path
for f in sorted(glob.glob(f"{Path(__file__).resolve().parents[2]}/lay/runs/{sys.argv[1]}/reports/asap7/*/base/congestion*.rpt"), key=os.path.getmtime):
    c, at, tot = collections.Counter(), collections.Counter(), 0
    for b in re.split(r"violation type: ", open(f).read())[1:]:
        bb = re.search(r"bbox = \(([\d.]+), ([\d.]+)\)", b); o = int(re.search(r"congestion:(\d+)", b)[1]); tot += o; c[b[0]] += 1
        at[(int(float(bb[1]) // 20) * 20, int(float(bb[2]) // 20) * 20, b[0])] += o
    print(f"{f.split('/')[-1]:36} {time.strftime('%H:%M', time.gmtime(os.path.getmtime(f)))} {dict(c)} sum {tot}  {sorted(at.items(), key=lambda k: -k[1])[:8]}")
