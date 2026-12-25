#!/usr/bin/env python3
"""Voltage drop between the bumps and the M8 straps of the strips: ir.py [--pad 0.02] [--bar 23] [--outer 50] -> out/ir.json

The supply above the eight strips of the right half of the die as build.py draws it, as three sheets of resistors: straps of M8 (0.48 um, one every
4.32 um per rail, cut between two strips), 60 cuts V8 per crossing, M9 (2 um, every 6 um), 120 cuts V9 per crossing with a bar, thick metal where it
is drawn (bars of --bar um every 110 um per rail, --outer um wide outside the last bumps; 20 um wide pieces from every bump to its bar).
Four neighbouring wires of M9 are one node. Resistances are those of the kit (setRC.tcl: M8 0.338, M9 0.356 ohm per square at the smallest width,
6.3 ohm per cut); the kit gives none for the thick metal: 0.02 ohm per square is ASSUMED (about 1 um of copper). Bumps are ideal sources. Every
strip takes 1 W, spread evenly over its area, at 0.70 V. A piece of 660 um out of the middle of the strips is solved and its inner 440 um are
judged; nothing flows through the middle of the die (the left half does the same). The drop is linear in the power.
"""
import argparse
import json
import time
import numpy as np
import geo

a = argparse.ArgumentParser(); a.add_argument("--pad", type=float, default=0.02); a.add_argument("--bar", type=float, default=23.0); a.add_argument("--outer", type=float, default=50.0); a = a.parse_args()
RS8, RS9, CUT, PAD = 0.338, 0.356, 6.3, a.pad
W8, P8, W9, P9, BAR, Y0, M, X_END, X_WIDE = 0.48, 4.32, 2.0, 6.0, a.bar, -7150.0, 4, 5250.0, 4710.0
V, WATT, SPAN = 0.70, 1.0, 660.0
bumps = json.loads((geo.LAY / "die/bumps.json").read_text())
strips = [geo.strip_x(c)[0] for c in range(8, 16)]


def drop(rail):
    v = 0 if rail == "VCCT" else 1; DX = M * P9
    y0 = geo.STRIP_TOP - geo.STRIP_H; lo = Y0 + 27.5 + 55 * round((y0 + geo.STRIP_H / 2 - Y0 - 27.5) / 55 - SPAN / 110); hi = lo + SPAN
    xs = np.arange(DX / 2 + 3 * v, X_END, DX); ys = y0 + 1.08 + 2.16 * v + P8 * np.arange(int(geo.STRIP_H / P8)); ys = ys[(ys > lo) & (ys < hi)]
    of = np.array([next((k for k, x in enumerate(strips) if x < q < x + geo.STRIP_W), -1) for q in xs])                  # strip above which a node lies
    bars = [y for y in (Y0 + 27.5 + 55 * k for k in range(-1, 235) if k % 2 == v) if lo - 30 < y < hi + 30]
    nx, ny = len(xs), len(ys); metal = np.zeros((ny, nx), bool); source = np.zeros((ny, nx), bool); cuts = np.zeros(ny); wide = np.ones(ny)          # rows of M8 straps are 4.32 um high: a bar of 19 um covers 4.4, its true width goes into gx
    for y in bars:
        cuts[abs(ys - y) < 9.5] = 120 * M / 4.4; metal[abs(ys - y) < 9.5] = True; wide[abs(ys - y) < 9.5] = BAR / 19; metal[np.ix_(abs(ys - y) < a.outer / 2, xs > X_WIDE)] = True
    count = np.zeros(8, int)
    for name, x, y in bumps:
        if name != rail or not (0 < x < X_END and lo - 28 < y < hi + 28): continue
        k = min(bars, key=lambda q: abs(q - y)); i = int(np.argmin(abs(xs - x)))
        if abs(k - y) > 28: continue
        if of[i] >= 0: count[of[i]] += 1
        metal[(ys > min(y, k) - 10) & (ys < max(y, k) + 10), i] = True; source[abs(ys - y) < 10, i] = True
    # block tridiagonal: one block per strap of M8 with its nodes on M8, M9 and thick metal
    n = 3 * nx; I = np.arange(nx); E = np.arange(n); down = np.zeros((ny - 1, n)); f = np.zeros((ny, n)); same = (of[:-1] == of[1:]) & (of[1:] >= 0); on = of >= 0
    g8, g9, gx, gy, gv8 = W8 / (RS8 * DX), M * W9 / (RS9 * P8), P8 / (PAD * DX), DX / (PAD * P8), M * 60 / CUT
    for j in range(ny - 1): down[j, nx:2 * nx] = g9; down[j, 2 * nx:] = np.where(metal[j] & metal[j + 1], gy, 0)
    def block(j):
        D = np.zeros((n, n))
        def tie(p, q, g): D[p, p] += g; D[q, q] += g; D[p, q] -= g; D[q, p] -= g
        tie(I[:-1][same], I[1:][same], g8); tie(I, nx + I, gv8)
        if cuts[j]: tie(nx + I, 2 * nx + I, cuts[j] / CUT)
        both = metal[j, :-1] & metal[j, 1:]; tie(2 * nx + I[:-1][both], 2 * nx + I[1:][both], gx * np.where(xs[1:][both] > X_WIDE, 1, wide[j]))
        D[2 * nx + I, 2 * nx + I] += np.where(source[j], 1e5, 1e-9)                # the bump; the tiny part keeps empty places solvable
        if j + 1 < ny: D[E, E] += down[j]
        if j: D[E, E] += down[j - 1]
        return D
    per = WATT / V * SPAN / geo.STRIP_H / ny
    for k in range(8): f[:, I[of == k]] = per / (of == k).sum()
    G = []; D = block(0)
    for j in range(1, ny):
        t = np.linalg.solve(D, np.column_stack([np.diag(down[j - 1]), f[j - 1]])); G.append(t)
        D = block(j) - down[j - 1][:, None] * t[:, :n]; f[j] += down[j - 1] * t[:, n]
    u = np.zeros((ny, n)); u[-1] = np.linalg.solve(D, f[-1])
    for j in range(ny - 2, -1, -1): u[j] = G[j][:, n] + G[j][:, :n] @ u[j + 1]
    inner = (ys > lo + SPAN / 6) & (ys < hi - SPAN / 6)
    check = float((u[:, 2 * nx:][source] * 1e5).sum() / (8 * WATT / V * SPAN / geo.STRIP_H))
    return [1e3 * u[np.ix_(inner, I[of == k])] for k in range(8)], count, check


t0 = time.time(); (p, np_, cp), (m, nm, cm) = drop("VCCT"), drop("VSS"); out = {}
print(f"thick metal {PAD} ohm per square, bars {BAR} um, outside the last bumps {a.outer} um; sources over load {cp:.4f} {cm:.4f}; {time.time() - t0:.0f} s")
print("mV for 1 W in every strip: channel, bumps VCCT and VSS in 660 um, worst VCCT, worst VSS, worst sum, mean sum")
for k in range(8):
    i, j = np.minimum(p[k].shape, m[k].shape); s = p[k][:i, :j] + m[k][:i, :j]
    out[8 + k] = dict(bumps_vcct=int(np_[k]), bumps_vss=int(nm[k]), vcct_worst=round(p[k].max(), 1), vss_worst=round(m[k].max(), 1), worst=round(s.max(), 1), mean=round(s.mean(), 1))
    print(8 + k, *out[8 + k].values(), flush=True)
name = f"ir_{BAR:.0f}_{a.outer:.0f}.json"
(geo.LAY / "die/out" / name).write_text(json.dumps(dict(millivolt_per_watt_of_a_strip=out, volt=V, thick_metal_ohm_per_square=PAD, outer_bars_um=a.outer), indent=1))
