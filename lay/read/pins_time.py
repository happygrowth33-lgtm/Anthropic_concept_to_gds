#!/usr/bin/env python3
"""pins_time.py <lib> [pattern]: set-up, hold and clock-to-output of the pins of a macro (ps, worst value of the tables' middle), one line per bus."""
import re, sys
t = open(sys.argv[1]).read(); pat = sys.argv[2] if len(sys.argv) > 2 else "."
unit = 1000.0 if re.search(r'time_unit\s*:\s*"1ns"', t) else 1.0
rows = {}
for m in re.finditer(r'\n\s*(?:pin|bus)\s*\(\s*"?([^")]+)"?\s*\)\s*\{', t):
    n = m.group(1); d, i = 1, m.end()
    while d: d += {"{": 1, "}": -1}.get(t[i], 0); i += 1
    body = t[m.end():i]; bus = re.sub(r"\[\d+\]", "", n)
    if not re.search(pat, bus): continue
    for tm in re.finditer(r'timing\s*\(\s*\)\s*\{', body):
        d, j = 1, tm.end()
        while d: d += {"{": 1, "}": -1}.get(body[j], 0); j += 1
        b = body[tm.end():j]; ty = re.search(r"timing_type\s*:\s*\"?(\w+)", b); ty = ty.group(1) if ty else "comb"
        rel = re.search(r'related_pin\s*:\s*"([^"]+)"', b); rel = rel.group(1) if rel else "?"
        for tab in re.finditer(r'(cell_rise|cell_fall|rise_constraint|fall_constraint)\s*\([^)]*\)\s*\{.*?values\s*\((.*?)\)\s*;', b, re.S):
            v = [float(x) * unit for x in re.findall(r"-?[\d.]+(?:e-?\d+)?", tab.group(2))]
            k = (bus, ty, re.sub(r"\[\d+\]", "", rel)); mid = v[len(v) // 2]; q = rows.setdefault(k, [mid, mid, 0]); q[0] = min(q[0], mid); q[1] = max(q[1], mid); q[2] += 1
for (bus, ty, rel), (a, b, n) in sorted(rows.items()): print(f"{bus:14s} {ty:22s} {rel:8s} {a:7.0f} .. {b:5.0f} ps  ({n} tables)")
