#!/usr/bin/env python3
"""cone.py <netlist.v> <cell or net> [depth]: what a clock gate or a net means in the RTL: the registers behind the gate and the cone of logic in front of its enable"""
import re, sys, collections
t = open(sys.argv[1]).read(); cells = {}; OUT = ("Y", "QN", "Q", "GCLK", "CON", "SN", "H", "L")
for m in re.finditer(r"\n  (\w+) (\\?\S+)\s+\(\n(.*?)\n  \);", t, re.S):
    cells[m[2].lstrip("\\")] = (m[1], {k: v.strip() for k, v in re.findall(r"\.(\w+)\((.*?)\)(?:,|\n|$)", m[3])})
drv, load = {}, collections.defaultdict(list)
for n, (ty, p) in cells.items():
    for k, v in p.items():
        if k in OUT: drv[v] = n
        else: load[v].append(n)
def reg_of(net):                                            # name of the register that starts here
    n = drv.get(net); return n if n and "DFF" in cells[n][0] else None
w = sys.argv[2]; depth = int(sys.argv[3]) if len(sys.argv) > 3 else 30; seen, regs = set(), set()
def cone(net, d):
    n = drv.get(net)
    if n is None: regs.add("pin or memory " + net); return
    if n in seen: return
    seen.add(n)
    if "DFF" in cells[n][0]: regs.add(n); return
    if d >= depth: regs.add("... " + n); return
    for k, v in cells[n][1].items():
        if k not in OUT + ("CLK",): cone(v, d + 1)
short = lambda l: ", ".join(f"{k} x{v}" if v > 1 else k for k, v in sorted(collections.Counter(re.sub(r"\[\d+\]", "[#]", re.sub(r"\$_\w+$", "", x)) for x in l).items()))
if w in cells:
    ty, p = cells[w]; print(w, ty, p)
    if "GCLK" in p: print("behind it:", short(load[p["GCLK"]]))
    for k, v in p.items():
        if k in ("ENA",) or (k not in OUT + ("CLK", "SE") and "GCLK" not in p): cone(v, 0)
else: cone(w, 0)
print("in front:", len(seen), "cells;", short(regs))
