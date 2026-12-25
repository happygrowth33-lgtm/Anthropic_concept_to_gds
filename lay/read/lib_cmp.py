"""lib_cmp.py <lib A> <lib B>: two timing models of a macro: clock tree, and set-up, hold, clock to output of every group of pins (middle of each table), mean and largest difference B - A in ps"""
import re, sys, collections
def load(f):
    t = open(f).read(); u = 1000.0 if re.search(r'time_unit\s*:\s*"1ns"', t) else 1.0; d = collections.defaultdict(list); pin = kind = ""
    for a, b, c in re.findall(r'\b(?:pin|bus)\s*\(\s*"?([^")]+)"?\s*\)\s*\{|timing_type\s*:\s*"?(\w+)|(?:cell_rise|cell_fall|rise_constraint|fall_constraint)\s*\([^)]*\)\s*\{[^{}]*?values\s*\(([^;]*)\)\s*;', t):
        if a: pin, kind = a, ""
        elif b: kind = b
        elif kind: v = [float(x) * u for x in re.findall(r"-?[\d.]+(?:e-?\d+)?", c)]; d[kind, pin].append(v[len(v) // 2])
    return d
a, b = load(sys.argv[1]), load(sys.argv[2]); g = collections.defaultdict(list)
for k in a.keys() & b.keys():
    f = min if k[0].startswith("hold") and 0 else max
    g[k[0], re.sub(r"\[\d+\]", "", k[1])].append((f(b[k]) - f(a[k]), f(a[k]), f(b[k])))
print("only in one:", len(a.keys() ^ b.keys()))
for (kind, pin), v in sorted(g.items()): d = [x[0] for x in v]; print(f"{kind:22} {pin:14} {len(v):5}  mean {sum(d) / len(d):+6.1f}  from {min(d):+6.1f} to {max(d):+6.1f}   worst A {max(x[1] for x in v):7.1f}  B {max(x[2] for x in v):7.1f}")
