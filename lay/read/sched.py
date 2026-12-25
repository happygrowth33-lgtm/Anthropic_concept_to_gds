"""When should each branch of the clock tick? sched.py <pairs> <natural.log> [out]: earliest times that leave MS ps of set-up (pairs.sh) and need few hold cells.
A branch can only be made later than its natural time (plan_try.sh ... WAY_ONLY=1); a delay costs a little, a missing ps of set-up a lot, a hold cell about 30 ps."""
import sys, re, numpy as np, collections, os
from pathlib import Path
D = Path(__file__).parent / "sched"; pairs, nat = sys.argv[1:3]; MS, MH = float(os.environ.get("MS", 60)), float(os.environ.get("MH", 50))
WS, WH, WD = 1.0, 1 / 30, float(os.environ.get("WD", 0.3)); IO = tuple(float(v) for v in os.environ.get("IO", "760,1041").split(","))
natural = {}
for l in (D / nat).read_text(errors="ignore").splitlines():
    m = re.match(r"PLAN (?:macro|region)\s+(\S+)\s+(-?\d+)", l)
    if m: natural[m[1]] = float(m[2])
ways = {}; names = set(natural)
for k in ("max", "min"):
    rows = [l.split() for l in (D / f"{pairs}.{k}").read_text().splitlines()]; ways[k] = rows; names |= {w[0] for w in rows} | {w[1] for w in rows}
names = sorted(names); idx = {n: i for i, n in enumerate(names)}; miss = [n for n in names if n not in natural and not n.startswith("IO")]
if miss: print("no natural time:", *miss)
lo = np.array([IO[0] if n.startswith("IO") else natural.get(n, 0) for n in names]); hi = np.array([IO[1] if n.startswith("IO") else 1e9 for n in names]); io = np.array([n.startswith("IO") for n in names])
arr = {k: (np.array([idx[w[0]] for w in r]), np.array([idx[w[1]] for w in r]), np.array([float(w[2]) for w in r])) for k, r in ways.items()}


def cost(a):
    i, j, s = arr["max"]; v = MS - (s + a[j] - a[i]); p, q, h = arr["min"]; u = MH - (h + a[p] - a[q])
    g = np.zeros(len(a)); on = v > 0; np.add.at(g, i[on], WS); np.add.at(g, j[on], -WS); of = u > 0; np.add.at(g, p[of], -WH); np.add.at(g, q[of], WH)
    return WS * v[on].sum() + WH * u[of].sum() + WD * ((a - lo) * ~io).sum(), g + WD * ~io


best = None
for start in ("natural", "flat"):
    a = lo.copy() if start == "natural" else np.maximum(lo, 1000.0); a = np.clip(a, lo, hi); m = np.zeros(len(a)); v = np.zeros(len(a))
    for t in range(1, 12001):
        c, g = cost(a)
        if best is None or c < best[0]: best = (c, a.copy(), start)
        m = 0.9 * m + 0.1 * g; v = 0.999 * v + 0.001 * g * g; a = np.clip(a - 8.0 * 0.9995 ** t * m / (1 - 0.9 ** t) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-3), lo, hi)
c, a, start = best; print(f"cost {c:.0f} from {start}; latest {a[~io].max():.0f} ps, delays in all {(a - lo)[~io].sum():.0f} ps")
for k, sgn, lim in (("max", 1, MS), ("min", -1, MH)):
    i, j, s = arr[k]; z = s + sgn * (a[j] - a[i]); print(f"{k}: worst {z.min():.0f}, sum below 0 {z[z < 0].sum():.0f}, ends below 0/{lim:.0f}: {(z < 0).sum()} / {(z < lim).sum()}, cells to repair {np.ceil((lim - z[z < lim]) / 30).sum():.0f}")
    d = collections.defaultdict(list)
    for q in np.flatnonzero(z < lim): d[names[i[q]], names[j[q]]].append(z[q])
    print("   ", "; ".join(f"{p[0]}->{p[1]} {min(v):.0f} ({len(v)})" for p, v in sorted(d.items(), key=lambda t: min(t[1]))[:26]))
show = sorted((n for n in names), key=lambda n: a[idx[n]])
print("times (delay):", ", ".join(f"{n} {a[idx[n]]:.0f} (+{a[idx[n]] - lo[idx[n]]:.0f})" for n in show))
if len(sys.argv) > 3: (D / sys.argv[3]).write_text("".join(f"{n} {a[idx[n]]:.0f}\n" for n in show))
