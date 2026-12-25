#!/usr/bin/env python3
"""Roofline of one HBF stack and its 32 FP4 tiles, results/roofline.png.

Thick line: read rate of the RTL, one channel times 16. Thin lines: what is left with slower flash or slower chips. Band:
what a stack of 16 dies can read for hours at 85 C, with the line at the middle (results/heat.json, calculated). Filled marks: experts of MiniMax M4
and DeepSeek-V4.1-Flash through the RTL. Open marks: a whole step with 128 requests (results/whole_step.json, calculated).
Every number is read from a file; a missing file, field or row is an error.
"""
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

import package_model as pm

ROOT = Path(__file__).resolve().parent.parent
RESULTS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results"
INK, SOFT, GRID, BG, CLARET, BLUE, HEAT, HEATLINE = "#33302e", "#6f665f", "#e6e1da", "#ffffff", "#990f3d", "#00799a", "#f8e3d5", "#c8662b"
load = lambda name: json.loads((RESULTS / name if (RESULTS / name).exists() else ROOT / "results" / name).read_text())


def one(rows, **want):
    hit = [r for r in rows if all(r[k] == v for k, v in want.items())]
    assert len(hit) == 1, f"{len(hit)} rows for {want}"
    return hit[0]


# ------------------------------------------------------------ the limits
heat = load("heat.json")["lasting_tbs"]["16 dies"]                  # middle and the ends of 80 % of the random draws
steps, STEP = load("whole_step.json"), dict(m4="minimax-m4", v41f="deepseek-v4.1-flash")
top = one(load("bandwidth_BANK_LG5_skh_2us.json"), tr_ns=2000, layout="stripe")["stack_tbs"]
base3 = one(steps, model=STEP["m4"], ctx=294, case="3 us, 114 planes")  # planes of the published size that fit on a die, at 3 us
fit = base3["planes"] * 4096 / base3["tr_us"] / 1e6 * pm.CH        # a page of 4 KiB per plane and read time
grade2 = one(load("link_stack.json"), modules=16, gts=16)["stack_gbs"] / 1000
slow = min(grade2, pm.CH * pm.LINK / 1e6 / 2)                  # the specification's own limit at half speed is the lower one
PEAK = pm.CH * 2 * pm.ROWS * 512 * 2 / 1000                    # channels, tiles, rows, FP4 MACs, multiply and add: TFLOPS at 1 GHz
LINES = [(top, f"{top:.2f} TB/s  read time 2 µs, fast chips, flash still cool"),
         (fit, f"{fit:.2f}  read time 3 µs, as many planes as fit on a die"),
         (slow, f"{slow:.2f}  slow chips, link at half speed")]

# ------------------------------------------------------------ the picture
have = {x.name for x in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = [f for f in ("Inter", "Noto Sans", "DejaVu Sans") if f in have][:1]
plt.rcParams["axes.unicode_minus"] = False
X0, X1, Y0, Y1 = 2.6, 1500, 1.4, 1700
fig, ax = plt.subplots(figsize=(10, 6.6), dpi=200)
fig.patch.set_facecolor(BG)
fig.subplots_adjust(left=.07, right=.98, top=.865, bottom=.095)
ax.set(xscale="log", yscale="log", xlim=(X0, X1), ylim=(Y0, Y1), facecolor=BG)


def roof(bw, n=60):                                            # points of min(bandwidth x operations per byte, compute limit)
    xs = [X0 * (X1 / X0) ** (i / n) for i in range(n + 1)] + [PEAK / bw]
    return sorted(xs), [min(x * bw, PEAK) for x in sorted(xs)]


low, mid, high = heat["low"], heat["middle"], heat["high"]
x, y = roof(low, 400)
ax.fill_between(x, y, [min(v * high, PEAK) for v in x], color=HEAT, lw=0, zorder=1)
ax.plot([X0, min(X1, PEAK / mid)], [X0 * mid, min(X1, PEAK / mid) * mid], color=HEATLINE, lw=1.6, zorder=2)
for n, (bw, _) in enumerate(LINES):
    ax.plot([X0, PEAK / bw], [X0 * bw, PEAK], color=CLARET if n == 0 else SOFT, lw=2.4 if n == 0 else 1.1, zorder=3)
ax.plot([PEAK / top, X1], [PEAK, PEAK], color=CLARET, lw=2.4, zorder=3)
ax.text(X1 * .97, PEAK * 1.1, f"Compute limit {PEAK:,.0f} TFLOPS", ha="right", color=INK, fontsize=10)

for key, mark in (("m4", "o"), ("v41f", "D")):
    name = pm.MODELS[key].name
    d = pm.roof_points(key)
    ax.scatter([r["x"] for r in d], [r["y"] for r in d], s=40, marker=mark, color=BLUE, edgecolor=BG, linewidth=1.4, zorder=5, label=f"{name}, experts in the RTL")
RINGS = [("m4", "base", (-13, 13), "right", "{name}: {tok} tokens/s per user"), ("m4", "heat limit", (-4, -14), "left", "{name}: {tok} for hours"),
         ("v41f", "base", (9, -13), "left", "{name}: {tok}"), ("v41f", "heat limit", (11, -5), "left", "{name}: {tok} for hours"),
         ("v41f", "heat limit, pinned experts", (12, 5), "left", "{name}: {tok} for hours,\nwith {pins} % of its experts in HBM")]
for key, case, away, side, text in RINGS:                      # tokens per second and user of a whole step
    name, mark, short = pm.MODELS[key].name, dict(m4="o", v41f="D")[key], pm.MODELS[key].name.split(" ")[-1].removeprefix("DeepSeek-")
    r = one(steps, model=STEP[key], ctx=294, case=case)
    assert abs(r["fp4_tflops"] - r["ops_per_byte"] * r["tbs_used"]) < .02 * r["fp4_tflops"], case
    ax.scatter([r["ops_per_byte"]], [r["fp4_tflops"]], s=125, marker=mark, facecolor=BG, edgecolor=CLARET, linewidth=2.1, zorder=6, label=f"{name}, whole step (calculated)" if case == "base" else None)
    ax.annotate(text.format(name=short, tok=f"{r['tok_s_user']:.{0 if r['tok_s_user'] >= 10 else 1}f}", pins=f"{100 * r['pins'] / 96:.0f}"), (r["ops_per_byte"], r["fp4_tflops"]), xytext=away, textcoords="offset points", ha=side, va="top" if "\n" in text else "center",
                color=INK, fontsize=9.5, linespacing=1.4, zorder=8)

fig.canvas.draw()
a, b = ax.transData.transform((10, 10)), ax.transData.transform((100, 100))
angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
def along(x, bw, text, points, **how):                         # text along a line, `points` away from it
    up = math.radians(angle + 90)
    ax.annotate(text, (x, x * bw), xytext=(points * math.cos(up), points * math.sin(up)), textcoords="offset points", rotation=angle, rotation_mode="anchor", annotation_clip=False, **how)


along(2.9, top, LINES[0][1], 8, color=CLARET, fontsize=10.5, weight="bold", zorder=7)
for (bw, name), x in zip(LINES[1:], (62, 96)):
    along(x, bw, name, -11, color=SOFT, fontsize=9, zorder=4)
along(2.9, mid, f"{mid:.1f} TB/s  for hours at 85 °C  ({low:.2f} to {high:.2f})", 7, color=INK, fontsize=10, zorder=4)

ax.set_xticks([3, 10, 30, 100, 300, 1000], ["3", "10", "30", "100", "300", "1,000"])
ax.set_yticks([3, 10, 30, 100, 300, 1000], ["3", "10", "30", "100", "300", "1,000"])
ax.minorticks_off()
ax.grid(True, axis="y", color=GRID, lw=.8, zorder=0)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.tick_params(colors=SOFT, length=0, labelsize=10)
ax.set_xlabel("Operations per byte read from HBF", color=SOFT, fontsize=10, labelpad=8)
ax.set_ylabel("TFLOPS per stack", color=SOFT, fontsize=10)
fig.text(.07, .952, f"{top:.2f} TB/s is the peak of a stack, about {mid:.1f} TB/s is what heat allows for hours", fontsize=15, color=INK, weight="bold")
fig.text(.07, .934, "One HBF stack with 16 dies and its 32 FP4 tiles at 1 GHz. Measured in the RTL: the thick line (one channel × 16) and the filled marks.\nCalculated: all other lines, the band and the open marks (a whole step with 128 requests)",
         fontsize=9.5, color=SOFT, va="top", linespacing=1.5)
ax.legend(loc="lower right", frameon=False, fontsize=9.5, labelcolor=INK, handletextpad=.4)
fig.savefig(RESULTS / "roofline.png", facecolor=BG)
print(RESULTS / "roofline.png")
