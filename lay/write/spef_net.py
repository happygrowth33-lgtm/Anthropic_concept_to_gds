#!/usr/bin/env python3
"""One net of an extracted layout by hand: length of its tree in ohms and fF, Elmore delay to every pin.  spef_net.py <run> <net> [load at the port in fF]
Independent of the timing tool: reads the SPEF file, no reduction. ln(9) x Elmore is the 10-90 % edge of one RC element, an upper guide for a long wire."""
import re, sys
from collections import defaultdict
from pathlib import Path
S = Path(__file__).resolve().parents[2] / "lay/runs"; run, net = sys.argv[1:3]; load = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
block = re.sub(r"_asap7_.*", "", run); f = S / run / f"results/asap7/{block}/base/6_final.spef"
units, names, inside, part = {}, {}, False, ""; cap, res, conn = defaultdict(float), [], []
want = None
with f.open() as fh:
    for line in fh:
        if line.startswith(("*C_UNIT", "*R_UNIT", "*T_UNIT")): units[line.split()[0]] = " ".join(line.split()[1:])
        elif want is None and (m := re.match(r"(\*\d+) (\S+)$", line)) and m[2].replace("\\", "") == net: want = m[1]
        elif line.startswith("*D_NET"): inside = want is not None and line.split()[1] == want; total = float(line.split()[2]) if inside else 0
        if not inside: continue
        if line.startswith("*D_NET"): print(line.strip(), units); continue
        if line.startswith(("*CONN", "*CAP", "*RES", "*END")):
            part = line.strip()
            if part == "*END": break
            continue
        w = line.split()
        if part == "*CONN": conn.append(w)
        elif part == "*CAP": cap[w[1]] += float(w[-1])                         # coupling capacitors count to ground
        elif part == "*RES": res.append((w[1], w[2], float(w[3])))
print(f"capacitance {sum(cap.values()):.4g}, {len(res)} resistors, {sum(r for *_, r in res):.4g} in all")
for c in conn: print("pin", *c[:6])
drv = [c[1] for c in conn if c[0] == "*I" and c[2] == "O"] or [c[1] for c in conn if c[0] == "*P" and c[2] == "I"]
kc = 1.0 if "FF" in units["*C_UNIT"].upper() else 1000.0; kr = 1.0 if units["*R_UNIT"].split()[1].upper() == "OHM" else 1000.0
near = defaultdict(list)
for a, b, r in res: near[a].append((b, r)); near[b].append((a, r))
for c in conn:
    if c[0] == "*P" and c[2] == "O": cap[c[1]] += load / kc
order, up = [drv[0]], {drv[0]: (None, 0.0)}
for n in order:
    for b, r in near[n]:
        if b not in up: up[b] = (n, r); order.append(b)
below = {n: cap[n] for n in order}
for n in reversed(order[1:]): below[up[n][0]] += below[n]
t = {drv[0]: 0.0}
for n in order[1:]: t[n] = t[up[n][0]] + up[n][1] * kr * below[n] * kc * 1e-3
for c in conn:
    if c[1] != drv[0] and c[1] in t:
        n, r = c[1], 0.0
        while up[n][0]: r += up[n][1]; n = up[n][0]
        print(f"to {c[1]}: {r * kr:.0f} ohm, C below the driver {below[drv[0]] * kc:.1f} fF, Elmore {t[c[1]]:.1f} ps, x ln 9 = {2.197 * t[c[1]]:.0f} ps")
print("nodes not reached:", len(set(cap) - set(up)))
