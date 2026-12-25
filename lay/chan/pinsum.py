"""What the pins of a finished or early core want, typical corner, relative to the tick of its registers: pinsum.py <Liberty> <regular expression> ...
For outputs: earliest and latest time at the pin with 11.5 fF; for inputs: time needed before the tick (set-up) and after it (hold); capacitance, slew limit."""
import re, sys, subprocess, os
lib, pats = sys.argv[1], sys.argv[2:]
tick = float(subprocess.run([sys.executable, os.path.dirname(os.path.abspath(__file__)) + "/libsum.py", "-d", lib], capture_output=True, text=True).stdout.split()[1])
pin = None; depth = 0; data = {}; cur = None
idx = {}; tpl = None
for l in open(lib):
    m = re.search(r'\bpin\s*\("([^"]+)"\)', l)
    if m: pin = m[1]; data[pin] = {"arcs": []}; cur = None; continue
    if pin is None: continue
    d = data[pin]
    if m := re.search(r"direction\s*:\s*\"?(\w+)", l): d.setdefault("dir", m[1])
    if m := re.search(r"^\s*capacitance\s*:\s*([\d.]+)", l): d.setdefault("cap", float(m[1]))
    if m := re.search(r"max_transition\s*:\s*([\d.]+)", l): d["slew"] = float(m[1])
    if m := re.search(r"max_capacitance\s*:\s*([\d.]+)", l): d["maxc"] = float(m[1])
    if "timing()" in l or "timing ()" in l: cur = {"t": None, "v": {}}; d["arcs"].append(cur)
    if cur is None: continue
    if m := re.search(r"timing_type\s*:\s*\"?(\w+)", l): cur["t"] = m[1]
    if m := re.search(r"(cell_rise|cell_fall|rise_constraint|fall_constraint)\s*\(", l): cur["k"] = m[1]; cur["i"] = None
    elif re.search(r"(rise_transition|fall_transition)\s*\(", l): cur["k"] = None
    if m := re.search(r'index_1\("([^"]+)"\)', l): cur["i"] = [float(x) for x in m[1].split(",")]
    if (m := re.search(r'values\("([^"]+)"', l)) and cur.get("k"): cur["v"][cur["k"]] = (cur.get("i"), [float(x) for x in m[1].split(",")])
def at(iv, load=11.52):
    i, v = iv
    if not i or len(i) != len(v): return v[len(v) // 2] if len(v) > 1 else v[0]
    for a, b, x, y in zip(i, i[1:], v, v[1:]):
        if load <= b: return x + (y - x) * (load - a) / (b - a)
    return v[-1]
print(f"tick of the registers {tick:.0f} ps after the clock pin")
for p in pats:
    hit = [k for k in data if re.fullmatch(p, k) and data[k].get("dir")]
    if not hit: print(f"{p}: no pin"); continue
    lo, hi, su, ho = [], [], [], []
    for k in hit:
        for a in data[k]["arcs"]:
            v = [at(x) for x in a["v"].values()]
            if not v: continue
            t = a["t"] or ""
            if t.startswith(("rising_edge", "falling_edge")): lo.append(min(v)); hi.append((max(v), k))
            elif t.startswith(("setup", "recovery")): su.append((max(v), k))
            elif t.startswith(("hold", "removal")): ho.append((max(v), k))
    c = [data[k].get("cap", 0) for k in hit]; s = {data[k].get("slew") for k in hit}; m = [data[k]["maxc"] for k in hit if "maxc" in data[k]]
    o = f"{p:34s} {len(hit):5d} pins"
    if hi: o += f", leaves {min(lo) - tick:.0f} .. {max(hi)[0] - tick:.0f} ps after the tick (last {max(hi)[1]})"
    if su: o += f", wants to be there {max(su)[0] + tick:.0f} ps before the tick ({max(su)[1]})"
    if ho: o += f", to stay {max(ho)[0] - tick:.0f} ps after it"
    print(o + f", {min(c):.1f} .. {max(c):.1f} fF" + (f", load up to {min(m):.0f} fF" if m else "") + (f", slew {s}" if s != {None} else ""))
