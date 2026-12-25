#!/usr/bin/env python3
"""The smallest delays in the branches of a planned clock with which all ways between them work.

  python3 clock_sched.py <folder of clock_sched.tcl>        writes delays.txt ("<branch> <ps at TT>"), prints what is left for the repair

Known from the layout: the slack of every way from branch a to branch b with the tree as it stands. A delay d of a branch gives time to the ways that end
there and takes it from those that start there: set-up slack + d[b] - d[a], hold slack + d[a] - d[b]; at the corners SS and FF a delay cell takes 1.51 and
0.72 times as long as at TT. Sought: d >= 0 with the smallest sum of
  - set-up missing to SETUP ps: 1 per ps and end; missing to SETUP_WISH: a tenth of that (reserve for the wires as built, the spread of the cells and jitter)
  - hold missing to HOLD ps at TT: 1/30 (a cell brings about 30 ps), and 15 % of the time more by which b ticks later than a: at SS buffers and delay cells
    of the clock get slower by 1.45 to 1.5, the ways by 1.3; to HOLD_CORNER at SS and FF, if they are measured: 1/6, because the repair behind it sees only TT
  - the delays themselves: 0.3 per ps and branch, and as much again for every 200 ps, so that no chain gets long.
All parts are convex: gradient steps (Adam) from two starts, 6,000 of them take seconds."""
import os, sys, collections, numpy as np
from pathlib import Path

d = Path(sys.argv[1]); V = lambda k, v: float(os.environ.get("CS_" + k, v))
SETUP, WISH, HOLD, CORNER, COST = V("SETUP", 60), V("SETUP_WISH", 110), V("HOLD", 50), V("HOLD_CORNER", 15), V("COST", 0.3); SKEW = V("SKEW", 0.15); SCALE = {"TT": 1.0, "SS": 1.51, "FF": 0.72}
times = {c: {w[0]: float(w[1]) for w in map(str.split, open(d / f"times_{c}.txt"))} for c in SCALE if (d / f"times_{c}.txt").exists()}
names = sorted(times["TT"]); at = {n: i for i, n in enumerate(names)}; at["PINS"] = len(names); free = np.r_[np.ones(len(names), bool), False]; now = np.array([times["TT"][n] for n in names] + [V("PINS", 850)])
parts = []                                                                      # corner, mode, from, to, slack, sign, [(wanted ps, cost per ps)]
for c in times:
    for mode in ("max", "min"):
        f = d / f"ways_{c}.{mode}"
        if not f.exists(): continue
        rows = [w for w in (l.split()[:3] for l in open(f)) if w[0] in at and w[1] in at and w[0] != w[1] and not (mode == "min" and "PINS" in w[:2])]
        if rows: parts.append((c, mode, np.array([at[w[0]] for w in rows]), np.array([at[w[1]] for w in rows]), np.array([float(w[2]) for w in rows]), 1 if mode == "max" else -1,
                               [(SETUP, 1.0), (WISH, 0.1)] if mode == "max" else [(HOLD, 1 / 30)] if c == "TT" else [(CORNER, 1 / 6)]))


def cost(x):
    total = COST * (x + x * x / 400).sum(); g = COST * (1 + x / 200)
    for c, mode, a, b, s, sign, want in parts:
        z = s + sign * SCALE[c] * (x[b] - x[a])
        for lim, w in want:
            more = SKEW * (now[b] + x[b] - now[a] - x[a]) if mode == "min" and c == "TT" else 0; more = np.maximum(0, more); on = z < lim + more; total += w * (lim + more - z)[on].sum()
            k = w * (sign * SCALE[c] - SKEW * (more > 0)) * np.ones(len(z)); g = g - np.bincount(b[on], k[on], len(x)) + np.bincount(a[on], k[on], len(x))
    return total, g * free


best = (1e99, None)
for start in (0.0, max(times["TT"].values())):
    x = np.maximum(0, start - now) * free if start else np.zeros(len(now)); m = np.zeros(len(x)); v = np.zeros(len(x))
    for t in range(1, 6001):
        c, g = cost(x); best = min(best, (c, x.copy()), key=lambda q: q[0]); m = 0.9 * m + 0.1 * g; v = 0.999 * v + 0.001 * g * g
        x = np.maximum(0, x - 8.0 * 0.999 ** t * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-3)) * free
c, x = best; x = np.where(x < 6, 0, x)
for corner, mode, a, b, s, sign, want in parts:
    for z, what in ((s, "now"), (s + sign * SCALE[corner] * (x[b] - x[a]), "then")):
        lim = want[0][0]; o = collections.defaultdict(list)
        for i in np.flatnonzero(z < lim): o[a[i], b[i]].append(z[i])
        n = names + ["PINS"]; first = "; ".join(f"{n[p]}->{n[q]} {min(u):.0f} ({len(u)})" for (p, q), u in sorted(o.items(), key=lambda t: min(t[1]))[:8])
        print(f"clock_sched: {corner} {'set-up' if mode == 'max' else 'hold  '} between branches {what:4s}: worst {z.min():6.0f}, below 0: {(z < 0).sum():5d}, below {lim:.0f}: {(z < lim).sum():5d}; {first}")
print(f"clock_sched: ticks from {now[:-1].min():.0f} to {now[:-1].max():.0f} ps now, latest {(now + x)[:-1].max():.0f} then; {(x > 0).sum()} branches get {x.sum():.0f} ps in all, longest {x.max():.0f}")
print("clock_sched: tick of every branch at TT (delay in it): " + ", ".join(f"{n} {now[i] + x[i]:.0f}" + (f" (+{x[i]:.0f})" if x[i] else "") for n, i in sorted(at.items(), key=lambda t: now[t[1]] + x[t[1]]) if n != "PINS"))
(d / "delays.txt").write_text("".join(f"{n} {x[i]:.0f}\n" for n, i in at.items() if x[i] > 0) or "\n")
