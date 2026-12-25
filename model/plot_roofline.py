#!/usr/bin/env python3
"""Roofline of one HBF stack and its 32 FP4 tiles, results/roofline.png.

Slanted lines: read rate for each NAND condition, from RTL runs of one channel times 16.
Dots: experts of MiniMax M4 and DeepSeek-V4.1-Flash through the RTL. Rings: a whole
decode step of 128 requests, from package_model.py.
"""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager, patheffects

import package_model as pm

ROOT = Path(__file__).resolve().parent.parent
INK, SOFT, GRID, BG, CLARET, BLUE = "#33302e", "#6f665f", "#e6e1da", "#ffffff", "#990f3d", "#00799a"
PEAK = pm.CH * 2 * pm.ROWS * 512 * 2 / 1000              # channels, tiles, rows, FP4 MACs, multiply and add: TFLOPS at 1 GHz
load = lambda name: json.loads((ROOT / "results" / name).read_text())


def rate(name, tr, layout="stripe"):
    return next(r["stack_tbs"] for r in load(f"bandwidth_{name}.json") if r["tr_ns"] == tr and r["layout"] == layout)


LINES = [(rate("BANK_LG5_skh_2us", 2000), "tR 2 µs, 128 planes"),
         (rate("BANK_LG5_base_3us", 3000), "tR 3 µs, 128 planes"),
         (rate("BANK_LG2_blk_serial", 5310), "same block 0.35 µs, commands one at a time"),
         (rate("BANK_LG4_skh_3us", 3000), "tR 3 µs, 64 planes"),
         (rate("BANK_LG5_skh_20us", 20000), "tR 20 µs as ordinary NAND, 128 planes")]

have = {x.name for x in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = [f for f in ("NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "Apple SD Gothic Neo") if f in have][:1] + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

X0, X1, Y0, Y1 = 2.6, 1500, 4, 1700
callouts = []
fig, ax = plt.subplots(figsize=(10, 6.2), dpi=200)
fig.patch.set_facecolor(BG)
fig.subplots_adjust(left=.07, right=.98, top=.885, bottom=.1)
ax.set(xscale="log", yscale="log", xlim=(X0, X1), ylim=(Y0, Y1), facecolor=BG)
for n, (bw, name) in enumerate(LINES):
    x0 = max(X0, Y0 / bw)
    ax.plot([x0, PEAK / bw], [x0 * bw, PEAK], color=CLARET if n == 0 else SOFT, lw=2.4 if n == 0 else 1.2, alpha=1 if n == 0 else .7, zorder=3)
ax.plot([PEAK / LINES[0][0], X1], [PEAK, PEAK], color=CLARET, lw=2.4, zorder=3)
ax.text(X1 * .97, PEAK * 1.1, f"Compute limit {PEAK:,.0f} TFLOPS (32 FP4 tiles)", ha="right", color=INK, fontsize=10)

for key, mark in (("m4", "o"), ("v41f", "D")):
    d = pm.roof_points(key)
    ax.scatter([r["x"] for r in d], [r["y"] for r in d], s=44, marker=mark, color=BLUE, edgecolor=BG, linewidth=1.4, zorder=5, label=f"{pm.MODELS[key].name}, measured in RTL")
    p = pm.package(key, n=128, ctx=294)
    y = p["fp4_pflops"] * 1000 / p["stacks"]
    ax.scatter([y / p["stack_tbs"]], [y], s=130, marker=mark, facecolor="none", edgecolor=CLARET, linewidth=2.2, zorder=6)
    callouts.append(ax.annotate(f"{pm.MODELS[key].name}, 128 requests\n{y:.0f} TFLOPS, {p['stack_tbs']:.2f} TB/s", (y / p["stack_tbs"], y), xytext=(-8, 40) if key == "v41f" else (-20, 10),
                                textcoords="offset points", ha="right", color=INK, fontsize=9.5, linespacing=1.4, zorder=7))

fig.canvas.draw()
a, b = ax.transData.transform((10, 10)), ax.transData.transform((100, 100))
angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
halo = [patheffects.withStroke(linewidth=3.5, foreground=BG)]
below = [bw / 1.17 for bw, _ in LINES]                   # labels sit under their line, between two close ones in the middle
below[1], below[2] = (LINES[1][0] * LINES[2][0]) ** .5, (LINES[2][0] * LINES[3][0]) ** .5
for (bw, name), y, x in zip(LINES[1:], below[1:], (5.4, 72, 72, 72)):
    ax.text(x, x * y, f"{bw:.2f}  {name}", rotation=angle, rotation_mode="anchor", va="center", color=SOFT, fontsize=9, path_effects=halo, zorder=4)
ax.text(4.6, 4.6 * LINES[0][0] * 1.13, f"{LINES[0][0]:.2f} TB/s  {LINES[0][1]}", rotation=angle, rotation_mode="anchor", color=CLARET, fontsize=10.5, weight="bold")
for t in callouts:
    t.set_path_effects(halo)

ax.set_xticks([4, 10, 30, 100, 300, 1000], ["4", "10", "30", "100", "300", "1,000"])
ax.set_yticks([10, 100, 1000], ["10", "100", "1,000"])
ax.minorticks_off()
ax.grid(True, axis="y", color=GRID, lw=.8, zorder=0)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.tick_params(colors=SOFT, length=0, labelsize=10)
ax.set_xlabel("Operations per byte read from HBF", color=SOFT, fontsize=10, labelpad=8)
ax.set_ylabel("TFLOPS per stack", color=SOFT, fontsize=10)
fig.text(.07, .95, "For both models, the limit is the read speed of HBF, not compute", fontsize=15, color=INK, weight="bold")
fig.text(.07, .932, "One HBF stack and 32 FP4 tiles, 1 GHz. Lines: read speed measured in RTL for each NAND condition (one channel × 16).\nOpen marks: a whole step, calculated with the model", fontsize=9.5, color=SOFT, va="top", linespacing=1.5)
ax.legend(loc="lower right", frameon=False, fontsize=10, labelcolor=INK, handletextpad=.4)
fig.savefig(ROOT / "results/roofline.png", facecolor=BG)
print(ROOT / "results/roofline.png")
