"""Ways straight through a core, from an input pin to an output pin without a register: comb_pins.py <Liberty> ...   (typical, 11.5 fF at the output)"""
import re, sys
from collections import defaultdict
for lib in sys.argv[1:]:
    pin = rel = kind = None; w = defaultdict(lambda: [0, 1e9, "", 0]); typ = ""
    for l in open(lib):
        if m := re.search(r'^\s*pin\s*\("([^"]+)"\)', l): pin = m[1]; continue
        if "timing()" in l: rel = typ = kind = None
        if m := re.search(r'related_pin\s*:\s*"([^"]+)"', l): rel = m[1]
        if m := re.search(r'timing_type\s*:\s*"?(\w+)', l): typ = m[1]
        if m := re.search(r"(cell_rise|cell_fall)\s*\(", l): kind = m[1]
        elif re.search(r"(transition|constraint)\s*\(", l): kind = None
        if kind and typ == "combinational" and (m := re.search(r'values\("([^"]+)"', l)):
            v = [float(x) for x in m[1].split(",")]; d = v[min(3, len(v) - 1)]
            b = lambda p: re.sub(r"\[\d+\]$", "", p); e = w[b(rel), b(pin)]
            if d > e[0]: e[0], e[2] = d, f"{rel} -> {pin}"
            e[1] = min(e[1], d); e[3] += 1; kind = None
    print("==", lib.split("/")[-1], len(w), "pairs of buses")
    for (a, b), (hi, lo, t, n) in sorted(w.items(), key=lambda x: -x[1][0]): print(f"  {a:22s} -> {b:22s} {lo:5.0f} .. {hi:4.0f} ps   worst {t}")
