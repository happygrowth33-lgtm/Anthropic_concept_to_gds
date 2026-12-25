# Where do the repeaters go? The places that repair_design gave them (net9: wire* cells) against a guess from the nets before (net8, place8): one per HOP um.
import re, sys
import numpy as np
D = "/room/"; HOP = float(sys.argv[1])
def read(f, places=None):
    size, names, spot, pn, pc, px, py, first, k, U = [], [], [], [], [], [], [], [], 0, 1000.0
    for line in open(D + f):
        c, *w = line.split()
        if c == "U": U = float(w[0])
        elif c == "C": size.append((float(w[0]) / U, float(w[1]) / U)); names.append(w[2]); spot.append((float(w[3]) / U, float(w[4]) / U))
        elif c in "NG":
            for p in w:
                pn.append(k)
                if ":" in p: a, b, _ = p.split(":", 2); pc.append(-1); px.append(float(a) / U); py.append(float(b) / U)
                else: pc.append(int(p)); px.append(0); py.append(0)
            k += 1
    size, spot = np.array(size), np.array(spot)
    if places: spot = np.loadtxt(D + places) / U
    c = spot + size / 2; pn, pc, px, py = map(np.array, (pn, pc, px, py)); m = pc >= 0
    return names, size, c, pn, np.where(m, c[pc, 0], px), np.where(m, c[pc, 1], py)
n1, s1, c1, pn, x, y = read("net8.txt", "place8.txt")
ptr = np.flatnonzero(np.r_[True, pn[1:] != pn[:-1], True]); st = ptr[:-1]
x0, x1, y0, y1 = np.minimum.reduceat(x, st), np.maximum.reduceat(x, st), np.minimum.reduceat(y, st), np.maximum.reduceat(y, st)
print("wires", ((x1 - x0) + (y1 - y0)).sum() / 1e6, "m, vertical", (y1 - y0).sum() / 1e6)
n2, s2, c2, *_ = read("net9.txt"); w = np.array([bool(re.match(r"(wire|fanout|load_slew|max_cap|max_length)", a)) for a in n2]); print("real", w.sum(), "area", (s2[w, 0] * s2[w, 1]).sum(), "all kinds", {a: sum(1 for b in n2 if b.startswith(a)) for a in ("wire", "fanout", "load_slew", "max_cap", "max_length", "_")})

one = np.array([line.split()[1] for line in open(D + "net8.txt") if line[0] in "NG"]); weak = np.array([":" not in a for a in one])
gx0, gy0 = x[st], y[st]; fx = np.where(np.abs(x0 - gx0) > np.abs(x1 - gx0), x0, x1); fy = np.where(np.abs(y0 - gy0) > np.abs(y1 - gy0), y0, y1); L = np.abs(fx - gx0) + np.abs(fy - gy0)
def guess(hop, last, vert_first):
    m = np.maximum(0, np.ceil((L - last * hop) / hop)).astype(int); m = np.where(weak, m, np.maximum(0, m - 1)); m[L < 60] = 0
    k = np.repeat(np.arange(len(m)), m); j = np.arange(len(k)) - np.repeat(np.cumsum(m) - m, m); d = (j + np.where(weak[k], 0, 1)) * hop; X, Y = np.abs(fx - gx0)[k], np.abs(fy - gy0)[k]; sx, sy = np.sign(fx - gx0)[k], np.sign(fy - gy0)[k]
    vf = vert_first if isinstance(vert_first, bool) else k % 2 == 0
    a = np.where(vf, np.maximum(0, d - Y), np.minimum(d, X)); b = np.where(vf, np.minimum(d, Y), np.maximum(0, d - X))
    return gx0[k] + sx * a, gy0[k] + sy * b
edges = np.arange(0, 1901, 100); cols = np.array([0, 55, 162, 269, 376, 431]); a, _, _ = np.histogram2d(c2[w, 1], c2[w, 0], [edges, cols])
for hop in (87, 100, 110):
    for last in (0.3, 0.7):
        for vf in (True, False, 0):
            gx, gy = guess(hop, last, vf); b, _, _ = np.histogram2d(gy, gx, [edges, cols]); print(hop, last, vf, "count", len(gx), "sum of differences", np.abs(a - b).sum(), "with the same sum", np.abs(a - b * a.sum() / b.sum()).sum())
gx, gy = guess(HOP, 0.7, 0); b, _, _ = np.histogram2d(gy, gx, [edges, cols])
for i in range(len(edges) - 1): print(f"{edges[i]:5d}  real " + " ".join(f"{q:6.0f}" for q in a[i]) + "   guess " + " ".join(f"{q:6.0f}" for q in b[i]))
