#!/usr/bin/env python3
"""Global placement for cores whose free room is a few bands and narrow channels between macros.

  python3 room_place.py <netlist of room_place.tcl> <places> [density in bands,in channels,at edges: 0.75,0.7,0.5] [windows] [again]

The placer of OpenROAD moves cells down the slope of a density field. In channels of 3 um between memories of 100 um that field has hardly any slope along
the free room, and the placement of hbf_rd_core ran away twice (wire length x 9, overflow 0.78, with and without its timing steps). Here the
free room is known exactly: the rows are cut into bins, and the two steps of SimPL take turns until they agree:
  1. wire length alone: least squares with the bound-to-bound model of every net, plus a spring from every cell to its place of step 2
  2. room: every cell goes to a bin such that no bin is fuller than allowed and the sum of the moves is small (bins with too many cells get
     a price, cells look for the cheapest sum of price and distance)
The springs get stiffer from round to round. The result has no bin that is too full; detailed placement puts the cells into the sites.
Time: wire length alone does not care on which end of a long way the gates stand, and puts the logic of a loop 1.7 mm away from it. So from round 5 on
the slack of every pin is estimated (gates 32 ps, wires with repeaters 0.55 ps/um and 30 ps for the first one, pins of macros from their libraries at TT, 200 ps for the
neighbour at a port), and what is late or nearly late gets a spring of its own between driver and load, stronger the longer it stays late.
Repeaters: they come later, but their room is kept free from round 4 on: one for every HOP um on the way from the driver of a net to its farthest pin. (Without
that the second pass had to throw gates out of the crowded channels, up to 107 um aside, and ways that fitted before were 1,100 ps late.)
`again`: once more with the real repeaters, which the tools have put onto the wires and therefore over the macros. It starts from the places as they
are, in one round. A repeater may slide along its wire nearly for nothing, a gate or register pays three times for its move.
"""
import os, re, sys, time
import numpy as np

src, dst = sys.argv[1:3]; DENS = [float(v) for v in (sys.argv[3] if len(sys.argv) > 3 else "0.75,0.7,0.5").split(",")]; WIN = sys.argv[4] if len(sys.argv) > 4 else ""; AGAIN = "again" in sys.argv[5:]
BIN_W, BIN_ROWS = 3.4, 4                                              # um, rows: size of a bin
NARROW, EDGE = 8.0, 2.5                                               # um: shorter pieces of rows are channels, where the repeaters need more room, or hold one repeater
NEAR = 256 if "again" in sys.argv[5:] else 160                        # bins that a cell can choose from
HOP, REPEATER = 100.0, (0.0, 0.196)                                   # um between two repeaters to come; width (fits anywhere) and area: 0.30 um2 for 65 of 100 (hbf_rd_core: 37,207 for 57,686)
TAPS = 0.22                                                           # um: the tap cells at both ends of a piece of rows
ROUNDS = 1 if AGAIN else 36
PERIOD, OUT, IN, IN_GATE, GATE, WIRE, FAN, SPARE = float(os.environ.get("CLK_PS", 1000)), 50.0, 25.0, 90.0, 32.0, 0.55, 12.0, 200.0   # ps, ps per um, ps per doubling of more than 4 loads
LAUNCH, NEXT = 30.0, 30.0                                             # ps for the first repeater, on ways of more than NEXT um
t0 = time.time()

# ---------------------------------------------------------------- read
rows, size, names, spot, master, pn, pc, px, py, tag, gated, nets = [], [], [], [], [], [], [], [], [], [], {}, 0
for line in open(src):
    k, *w = line.split()
    if k == "U": U = float(w[0])
    elif k == "R": rows.append([float(v) / U for v in w])
    elif k == "C": size.append((float(w[0]) / U, float(w[1]) / U)); names.append(w[2]); spot.append((float(w[3]) / U, float(w[4]) / U)); master.append(w[5])
    elif k == "N":
        for p in w:
            pn.append(nets)
            if ":" in p: a, b, c = p.split(":", 2); pc.append(-1); px.append(float(a) / U); py.append(float(b) / U); tag.append(c)
            else: pc.append(int(p)); px.append(0.0); py.append(0.0); tag.append("")
        nets += 1
    elif k == "G" and w[0].isdigit(): gated[int(w[0])] = np.array([int(p) for p in w[1:] if p.isdigit()])
size, pn, pc, px, py = np.array(size), np.array(pn), np.array(pc), np.array(px), np.array(py)
n = len(size); area = size[:, 0] * size[:, 1]; mov = pc >= 0
ptr = np.flatnonzero(np.r_[True, pn[1:] != pn[:-1], True]); deg = np.diff(ptr)
print(f"room_place: {n} cells of {area.sum():.0f} um2, {nets} nets, {len(pn)} pins, {len(rows)} pieces of rows")

# ---------------------------------------------------------------- bins of the free room: pieces of rows with the same ends, BIN_ROWS high and up to BIN_W wide
rows.sort(key=lambda r: (r[0], r[1], r[2])); box = []; k = 0
while k < len(rows):
    a = rows[k]; m = k + 1
    while m < len(rows) and m - k < BIN_ROWS and rows[m][:2] == a[:2] and abs(rows[m][2] - rows[m - 1][3]) < 1e-3: m += 1
    parts = max(1, round((a[1] - a[0]) / BIN_W)); w = (a[1] - a[0]) / parts
    box += [(a[0] + i * w, a[2], a[0] + (i + 1) * w, rows[m - 1][3], DENS[2 if a[1] - a[0] < EDGE else 1 if a[1] - a[0] < NARROW else 0], a[0], a[1]) for i in range(parts)]; k = m
box = np.array(box); full = (box[:, 2] - box[:, 0]) * (box[:, 3] - box[:, 1]); cap = full * box[:, 4]; piece = box[:, 5:]; box = box[:, :4]
print(f"room_place: {len(box)} bins, room {full.sum():.0f} um2, {100 * area.sum() / full.sum():.1f} % of it taken, allowed {DENS}", flush=True)
# the nearest bins of every place, on a grid
G = 4.0; X0, Y0 = box[:, 0].min(), box[:, 1].min(); NX, NY = int((box[:, 2].max() - X0) / G) + 1, int((box[:, 3].max() - Y0) / G) + 1
NEAR = min(NEAR, len(box)); table = np.empty((NX * NY, NEAR), np.int32)
for i in range(NX):
    x = X0 + (i + 0.5) * G; dx = np.maximum(0, np.maximum(box[:, 0] - x, x - box[:, 2])).astype(np.float32)
    y = (Y0 + (np.arange(NY) + 0.5) * G)[:, None]; d = dx + np.maximum(0, np.maximum(box[:, 1] - y, y - box[:, 3])).astype(np.float32)
    table[i * NY:(i + 1) * NY] = np.argpartition(d, NEAR - 1, axis=1)[:, :NEAR]

# ---------------------------------------------------------------- wished heights
lo, hi = np.full(n, -1e9), np.full(n, 1e9)
if WIN not in ("", "-"):
    for line in open(WIN):
        w = line.split("#")[0].split()
        if len(w) < 3: continue
        pat = re.compile(w[2]); hit = np.array([bool(pat.search(x)) for x in names]); lo[hit], hi[hit] = float(w[0]), float(w[1])
        print(f"room_place: {hit.sum()} cells {w[2]} between {w[0]} and {w[1]} um", flush=True)


# ---------------------------------------------------------------- time
def library(m):
    """Set-up and clock-to-output of the pins of a macro in ps at TT, both from the tick that all registers share: its own clock tree is taken off."""
    f = next((p for p in (f"/macros/{m}/views/{m}_TT.lib", f"/rams/{m}_TT.lib") if os.path.exists(p)), None); su, co, tree, pin, kind = {}, {}, [], "", ""
    if not f: print(f"room_place: no library of {m}"); return su, co
    t = open(f).read(); u = 1000.0 if re.search(r'time_unit\s*:\s*"1ns"', t) else 1.0
    for a, b, c in re.findall(r'\b(?:pin|bus)\s*\(\s*"?([^")]+)"?\s*\)\s*\{|timing_type\s*:\s*"?(\w+)|(?:cell_rise|cell_fall|rise_constraint|fall_constraint)\s*\([^)]*\)\s*\{[^{}]*?values\s*\(([^;]*)\)\s*;', t):
        if a: pin, kind = a, ""
        elif b: kind = b
        else:
            v = [float(x) * u for x in re.findall(r"-?[\d.]+(?:e-?\d+)?", c)]; v = v[len(v) // 2]
            if kind.endswith("clock_tree_path"): tree.append(v)
            else:
                d = su if kind in ("setup_rising", "recovery_rising") else co if kind == "rising_edge" else None
                if d is not None: d[pin] = max(d.get(pin, -1e9), v)
    t = sum(tree) / len(tree) if tree else 0.0
    return {k: v + t for k, v in su.items()}, {k: v - t for k, v in co.items()}


first = ptr[:-1]; sink = np.ones(len(pn), bool); sink[first] = False; sk = np.flatnonzero(sink); dr = first[pn[sk]]; sc, dc = pc[sk], pc[dr]
seq = np.array([m.startswith(("DFF", "DLL", "DHL", "ICG")) for m in master]); comb = ~seq; fan = FAN * np.log2(np.maximum(1, (deg[pn[sk]] - 1) / 4))
late = np.full(n, PERIOD - IN); wide = {}                                     # when a cell that ends a way wants its data
for g, r in gated.items(): late[g] = PERIOD - IN_GATE - FAN * np.log2(max(1, len(r) / 100))   # copied for every 25 registers
if not AGAIN:
    libs = {m: library(m) for m in {t.split("/")[0] for t in tag if t} - {"port"}}; edge = np.zeros(len(pn))
    for i in np.flatnonzero(~mov):
        m, p = tag[i].split("/", 1); out = not sink[i]
        if m == "port": edge[i] = 0.2 * PERIOD if out else 0.8 * PERIOD
        else: q = libs[m][1 if out else 0]; v = q.get(p, q.get(p.split("[")[0], 0.0)); edge[i] = v if out else PERIOD - v
    # gates in waves: every wave needs only the ones before it
    inner = (dc >= 0) & comb[dc] & (sc >= 0) & comb[sc]; todo = np.bincount(sc[inner], minlength=n); wave = np.full(n, -1); now = comb & (todo == 0); waves = 0
    while now.any():
        wave[now] = waves; waves += 1; hit = inner & now[dc]; todo = todo - np.bincount(sc[hit], minlength=n); now = comb & (wave < 0) & (todo == 0)
    to = np.where((sc >= 0) & comb[sc], wave[sc], -1); of = np.where((dc >= 0) & comb[dc], wave[dc], -1)
    into = [np.flatnonzero(to == k) for k in range(waves)]; outof = [np.flatnonzero(of == k) for k in range(waves)]; ends = np.flatnonzero(to < 0); starts = np.flatnonzero(of < 0)
    print(f"room_place: gates in {waves} waves, {(comb & (wave < 0)).sum()} in loops", flush=True)
weight = np.zeros(len(sk))


def slacks(x, y):
    """Arrival and slack at every load of every net, for these places."""
    a, b = np.where(mov, x[pc], px), np.where(mov, y[pc], py); wire = np.abs(a[sk] - a[dr]) + np.abs(b[sk] - b[dr]); wire = WIRE * wire + LAUNCH * (wire > NEXT) + fan
    out = np.where(seq, OUT, 0.0); arr = np.zeros(len(sk)); at = lambda q: np.where(dc[q] >= 0, out[dc[q]], edge[dr[q]]) + wire[q]
    for q in into: arr[q] = at(q); np.maximum.at(out, sc[q], arr[q] + GATE)
    arr[ends] = at(ends); need = np.full(n, 1e9); end = np.where(sc < 0, edge[sk], late[sc]); req = np.zeros(len(sk))
    for q in [*reversed(outof), starts]:
        req[q] = np.where(to[q] < 0, end[q], need[sc[q]] - GATE)
        if q is not starts: np.minimum.at(need, dc[q], req[q] - wire[q])
    return arr, req - arr


def report(arr, slack):
    """The latest ways, one line for every kind of end."""
    kind = lambda i: re.sub(r"\d+", "#", tag[i] if pc[i] < 0 else re.sub(r"\$_.*", "", names[pc[i]])); o = np.lexsort((arr, sc)); last = np.r_[sc[o][1:] != sc[o][:-1], True]; worst = np.full(n, -1); c = sc[o][last]; worst[c[c >= 0]] = o[last][c >= 0]
    seen = {}
    for q in ends[np.argsort(slack[ends])]:
        if slack[q] > 60 or len(seen) >= 40: break
        e = kind(sk[q])
        if e in seen: seen[e][1] += 1; continue
        k, steps = q, 0
        while dc[k] >= 0 and comb[dc[k]] and worst[dc[k]] >= 0 and steps < 200: k = worst[dc[k]]; steps += 1
        seen[e] = [slack[q], 1, f"{kind(dr[k])} -> {steps} gates -> {e}"]
    for s, c, t in seen.values(): print(f"room_place: {s:7.0f} ps {c:5d}  {t}")


def solve(pos, fixed, target, stiff, wish):
    """One axis: minimum of the bound-to-bound springs of all nets and of the springs to the targets, by conjugate gradients from pos."""
    p = np.where(mov, pos[pc], fixed); o = np.lexsort((p, pn)); first, last = o[ptr[:-1]], o[ptr[1:] - 1]
    inner = np.ones(len(pn), bool); inner[first] = inner[last] = False; k = np.flatnonzero(inner)
    i = np.r_[first, k, k]; j = np.r_[last, first[pn[k]], last[pn[k]]]
    w = 1.0 / ((deg[pn[i]] - 1) * np.maximum(np.abs(p[i] - p[j]), 0.5)); k = np.flatnonzero(weight > 0.05)
    if len(k): i, j, w = np.r_[i, dr[k]], np.r_[j, sk[k]], np.r_[w, weight[k] / np.maximum(np.abs(p[dr[k]] - p[sk[k]]), 2.0)]
    ci, cj = pc[i], pc[j]; both = (ci >= 0) & (cj >= 0) & (ci != cj); one = (ci >= 0) != (cj >= 0)
    c = np.where(ci >= 0, ci, cj)[one]; f = np.where(ci >= 0, p[j], p[i])[one]
    diag = np.bincount(c, w[one], n) + np.bincount(ci[both], w[both], n) + np.bincount(cj[both], w[both], n); rhs = np.bincount(c, w[one] * f, n)
    diag += stiff; rhs += stiff * target
    if wish is not None: diag += wish[0]; rhs += wish[0] * wish[1]
    diag += 1e-9; a, b, wb = ci[both], cj[both], w[both]
    mul = lambda v: diag * v - np.bincount(a, wb * v[b], n) - np.bincount(b, wb * v[a], n)
    v = pos.copy(); r = rhs - mul(v); z = r / diag; q = z.copy(); rz = r @ z; stop = 1e-10 * (rhs @ (rhs / diag))
    for _ in range(300):
        if rz <= stop: break
        aq = mul(q); al = rz / (q @ aq); v += al * q; r -= al * aq; z = r / diag; new = r @ z; q = z + (new / rz) * q; rz = new
    return v


def hpwl(x, y):
    s = 0
    for pos, fixed in ((x, px), (y, py)):
        p = np.where(mov, pos[pc], fixed); s += (np.maximum.reduceat(p, ptr[:-1]) - np.minimum.reduceat(p, ptr[:-1])).sum()
    return s


rng = np.random.default_rng(1); price = np.zeros(len(box))


def coming(x, y):
    """Places of the repeaters that the nets will get, and which way their wire runs there (1: up and down)."""
    a, b = np.where(mov, x[pc], px), np.where(mov, y[pc], py); s = ptr[:-1]; ax, ay = a[s], b[s]
    ends_of = lambda p, q: (lambda lo, hi: np.where(np.abs(lo - q) > np.abs(hi - q), lo, hi) - q)(np.minimum.reduceat(p, s), np.maximum.reduceat(p, s))
    ex, ey = ends_of(a, ax), ends_of(b, ay); X, Y = np.abs(ex), np.abs(ey); own = pc[s] >= 0                # a macro's pin needs none at its side
    m = np.maximum(0, np.ceil((X + Y) / HOP - 0.7)).astype(int) - ~own; m = np.where(X + Y < 60, 0, np.maximum(m, 0))
    k = np.repeat(np.arange(len(m)), m); d = (np.arange(len(k)) - np.repeat(np.cumsum(m) - m, m) + ~own[k]) * HOP; up = k % 2 == 0   # every second net first up, then aside
    u = np.where(up, np.maximum(0, d - Y[k]), np.minimum(d, X[k])); v = np.where(up, np.minimum(d, Y[k]), np.maximum(0, d - X[k]))
    return ax[k] + np.sign(ex[k]) * u, ay[k] + np.sign(ey[k]) * v, np.where(up, d < Y[k], d >= X[k])


def rooms(x, y, limit, turns, more=None):
    """A bin for every cell, no bin fuller than limit x cap at the end; prices are kept for the next call. more: repeaters to come, which only take room."""
    global price
    w0, w1, ar, along, whole = size[:, 0], size[:, 1], area, None, len(x)
    if more is not None:
        m = len(more[0]); x, y = np.r_[x, more[0]], np.r_[y, more[1]]; w0, w1, ar = np.r_[w0, np.full(m, REPEATER[0])], np.r_[w1, np.zeros(m)], np.r_[ar, np.full(m, REPEATER[1])]
        fx, fy = np.ones(len(x)), np.ones(len(x)); fx[whole:], fy[whole:] = np.where(more[2], 1.0, 0.2), np.where(more[2], 0.2, 1.0)
    N = len(x); gx = np.clip(((x - X0) / G).astype(int), 0, NX - 1); gy = np.clip(((y - Y0) / G).astype(int), 0, NY - 1); cand = table[gx * NY + gy]; d = np.empty(cand.shape, np.float32)
    for q in range(0, N, 8192):
        s = slice(q, q + 8192); b = box[cand[s]]; hw = (w0[s] / 2)[:, None]; X, Y = x[s, None], y[s, None]
        nx = np.clip(X, np.minimum(b[..., 0] + hw, b[..., 2]), np.maximum(b[..., 2] - hw, b[..., 0])); ny = np.clip(Y, b[..., 1], b[..., 3]); ex, ey = np.abs(nx - X), np.abs(ny - Y)
        if more is not None: c = ex * fx[s, None] + ey * fy[s, None]
        elif AGAIN:
            off = lambda v, lo, hi: np.maximum(0, np.maximum(lo[s, None] - v, v - hi[s, None]))                  # to the driver, and to the box of the loads
            c = np.where(isrep[s, None], off(nx, DX0, DX0) + off(ny, DY0, DY0) + off(nx, SX0, SX1) + off(ny, SY0, SY1) + 0.15 * (ex + ey), 3 * (ex + ey))
        else: c = ex + ey
        d[s] = c + 1e4 * (w0[s, None] > b[..., 2] - b[..., 0] - TAPS)             # a repeater of 1.19 um does not fit into a piece of 1.08
    d -= np.minimum(d.min(1, keepdims=True), 1e3); c = cap * limit
    me = np.arange(N); take = np.argmin(d + price[cand].astype(np.float32), 1); step = 2.0
    for t in range(turns):
        load = np.bincount(cand[me, take], ar, len(box)); over = load / c - 1
        price = np.maximum(0, price + step * np.clip(over, -0.5, 1.5)); step = max(0.15, step * 0.96)
        some = np.flatnonzero(rng.random(N) < 0.35); take[some] = np.argmin(d[some] + price[cand[some]].astype(np.float32), 1)
    # what is still too full gives cells away to bins with room, the cheapest moves first
    at = cand[me, take]; load = np.bincount(at, ar, len(box)); moved = 0
    for s in np.argsort(-(load / c)) if more is None else ():
        if load[s] <= c[s]: break
        todo = []
        for i in np.flatnonzero(at == s):
            o = cand[i]; ok = np.flatnonzero((load[o] + ar[i] <= c[o]) & (d[i] < 9e3))
            if len(ok): k = ok[np.argmin(d[i][ok])]; todo.append((d[i][k] / ar[i], i))
        for _, i in sorted(todo):
            if load[s] <= c[s]: break
            o = cand[i]; ok = np.flatnonzero((load[o] + ar[i] <= c[o]) & (d[i] < 9e3))
            if len(ok): k = o[ok[np.argmin(d[i][ok])]]; at[i] = k; load[s] -= ar[i]; load[k] += ar[i]; moved += 1
    left = np.maximum(0, load - c).sum() / ar.sum(); at, x, y = at[:whole], x[:whole], y[:whole]
    b = box[at]; m = np.minimum(size[:, 0] / 2, (b[:, 2] - b[:, 0]) / 2); nx = np.clip(x, b[:, 0] + m, b[:, 2] - m)
    stay = AGAIN & (np.abs(nx - x) <= m + 1e-3) & (x - m >= piece[at, 0] - 1e-3) & (x + m <= piece[at, 1] + 1e-3)      # between two bins of the same row: nothing wrong with that
    return np.where(stay, x, nx), np.clip(y, b[:, 1] + size[:, 1] / 2, b[:, 3] - size[:, 1] / 2), left, moved


# ---------------------------------------------------------------- rounds
def middle(pos, w=None):
    """Spring of every clock gate to the middle of its registers, added to the wishes w."""
    w = w or (np.zeros(n), np.zeros(n))
    for g, r in gated.items(): m = pos[r].mean(); w[0][g], w[1][g] = 4.0 / max(abs(m - pos[g]), 1.0), m
    return w


x, y = np.full(n, box[:, [0, 2]].mean()), np.full(n, box[:, [1, 3]].mean()); zero = np.zeros(n)
if AGAIN:
    x, y = (np.array(spot) + size / 2).T
    # repeaters: one net in, one net out; D their driver, S the box of their loads
    a, b = np.where(mov, x[pc], px), np.where(mov, y[pc], py); s = ptr[:-1]; isrep = np.array([m.startswith("BUF") and not c.startswith("_") for m, c in zip(master, names)])
    a2, b2 = a.copy(), b.copy(); lo_x, lo_y, hi_x, hi_y = [], [], [], []
    a2[s], b2[s] = a[s + 1], b[s + 1]; lo_x, hi_x, lo_y, hi_y = np.minimum.reduceat(a2, s), np.maximum.reduceat(a2, s), np.minimum.reduceat(b2, s), np.maximum.reduceat(b2, s)    # without the driver
    DX0, DY0, SX0, SX1, SY0, SY1 = (np.zeros(n) for _ in range(6)); q = pc[s] >= 0; c = pc[s][q]; SX0[c], SX1[c], SY0[c], SY1[c] = lo_x[q], hi_x[q], lo_y[q], hi_y[q]
    q = sc >= 0; DX0[sc[q]], DY0[sc[q]] = a[dr[q]], b[dr[q]]; print(f"room_place: {isrep.sum()} repeaters")
else:
    for _ in range(6): x, y = solve(x, px, x, zero, middle(x)), solve(y, py, y, zero, middle(y))
print(f"room_place: without room {hpwl(x, y) / 1e6:.3f} m, {time.time() - t0:.0f} s", flush=True)
for k in range(ROUNDS):
    limit = 1.0 if AGAIN else max(1.0, 2.0 - 0.06 * k); tx, ty, left, moved = rooms(x, y, limit, 60 if k == ROUNDS - 1 else 15, coming(x, y) if k >= 3 and not AGAIN else None); far = np.abs(tx - x) + np.abs(ty - y)
    if k % 4 == 3 or k == ROUNDS - 1:
        print(f"room_place: round {k + 1:2d}: wires {hpwl(x, y) / 1e6:.3f} m, with room {hpwl(tx, ty) / 1e6:.3f} m, moves {far.mean():.1f} um (more than 30 um: {(far > 30).sum()}), too full {100 * left:.1f} %, {time.time() - t0:.0f} s", flush=True)
        if not AGAIN: arr, s = slacks(tx, ty); e = s[ends]; print(f"room_place:           slack {e.min():.0f} ps, {(e < 0).sum()} ends late, sum {np.minimum(e, 0).sum() / 1000:.1f} ns, {(weight > 1).sum()} loads pulled", flush=True)
    if k == ROUNDS - 1: break
    pull = 0.015 * 1.17 ** k                                            # of a net that pulls with 1
    aim = np.clip(y, lo, hi); out = np.abs(aim - y); wish = (np.where((lo > -1e8), 6.0 / np.maximum(out, 2.0) * (out > 0), 0), aim)
    if k >= 4: weight = np.minimum(12.0, 0.9 * weight + np.clip((SPARE - slacks(x, y)[1]) / 200, 0, 3))
    x = solve(x, px, tx, pull / np.maximum(np.abs(tx - x), 1.0), middle(x)); y = solve(y, py, ty, pull / np.maximum(np.abs(ty - y), 1.0), middle(y, wish))
if not AGAIN: report(*slacks(tx, ty))
with open(dst, "w") as f:
    for a, b, (w, h) in zip(tx, ty, size): f.write(f"{int(round((a - w / 2) * U))} {int(round((b - h / 2) * U))}\n")
