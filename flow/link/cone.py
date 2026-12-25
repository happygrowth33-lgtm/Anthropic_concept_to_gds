"""cone.py <netlist.v> <pattern of the output pin's net or cell> [depth]: cells in front of a register's D, back to registers and ports; how many loads each net has"""
import re, sys, collections
t = open(sys.argv[1]).read(); pat = sys.argv[2]; depth = int((sys.argv + ["6"])[3])
cells = {}; driver = {}; loads = collections.defaultdict(list)
for m in re.finditer(r"^\s*(\w+_ASAP7_75t_\w+|ram2p_\w+)\s+(\\\S+ |\w+)\s*\((.*?)\);", t, re.M | re.S):
    ref, name, body = m[1], m[2].strip(), m[3]; pins = dict((p, n.strip()) for p, n in re.findall(r"\.(\w+)\s*\(((?:[^()]|\([^()]*\))*)\)", body)); cells[name] = (ref, pins)
    for p, n in pins.items():
        if p in ("Y", "Q", "QN", "GCLK", "CON", "SN", "H", "L"): driver[n] = (name, p)
        else: loads[n].append((name, p))
def show(net, d, seen):
    drv = driver.get(net); pad = "  " * (depth - d)
    if not drv: print(pad + f"{net}  <- port or constant, {len(loads[net])} loads"); return
    ref, pins = cells[drv[0]]; print(pad + f"{net}  <- {ref.replace('_ASAP7_75t', '')} {drv[0]} ({len(loads[net])} loads)")
    if re.match(r"DFF|DLL|ICG|ram2p", ref) or d == 0 or net in seen: return
    seen.add(net)
    for p, n in sorted(pins.items()):
        if p != drv[1]: show(n, d - 1, seen)
hit = [n for n in cells if re.search(pat, n)] + [driver[n][0] for n in driver if re.search(pat, n)]
for c in sorted(set(hit)):
    ref, pins = cells[c]; print("==", ref, c, {p: n for p, n in pins.items()})
    if "D" in pins: show(pins["D"], depth, set())
