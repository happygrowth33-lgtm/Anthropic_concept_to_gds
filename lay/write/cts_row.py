#!/usr/bin/env python3
"""One line per clock tree trial of a run: cts_row.py <run> [name ...]"""
import re, sys
from pathlib import Path
R = Path(__file__).resolve().parents[2] / "lay/runs" / sys.argv[1]
names = sys.argv[2:] or [p.stem[4:] for p in sorted(R.glob("cts_*.log"), key=lambda p: p.stat().st_mtime)]
print("name   skew | registers min median 90% max | memories min max | nets  pins>160ps worst slew | worst setup hold")
for n in names:
    t = (R / f"cts_{n}.log").read_text(); g = lambda p: (re.findall(p, t) or ["-"])[0]
    f = lambda k: [float(x) for x in re.findall(r"[\d.]+", (re.findall(rf"RESULT {k} n (.*)", t) or ["0 0 0 0 0 0 0 0"])[0].replace("10%", "").replace("90%", ""))]
    d, m = f("DFF"), f("mem")
    print(f"{n:6} {g(r'([\d.]+) setup skew'):>6} | {d[1]:5.0f} {d[3]:5.0f} {d[4]:5.0f} {d[5]:5.0f} | {m[1]:5.0f} {m[5]:5.0f} | {g(r'driver (\d+)'):>5} {g(r'160 ps (\d+)'):>5} {g(r'worst ([\d.]+)')[:5]:>6} | {g(r'worst setup ([-\d.]+)')} {g(r'hold ([-\d.]+)')}   {g(r'RESULT args (.*) seconds')[:150]}")
