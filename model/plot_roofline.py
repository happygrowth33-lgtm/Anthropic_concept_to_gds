#!/usr/bin/env python3
"""Roofline of one HBF stack (3.07 TB/s) and its 16 MAC tiles.

Lines: limits. Filled dots: RTL simulation of one channel, times 16.
Open circles: DeepSeek-V3 (INT4) from npu_hbf_model.py.
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
import npu_hbf_model as m

INK, INK2, GRID, AXIS, BG = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
SERIES = {"SG3": ("#257de0", 3.072, "SG3  3.07 TB/s"),
          "SG2": ("#f47230", 1.536, "SG2  1.54 TB/s"),
          "NAND": ("#00b894", 1.049, "NAND 한계  1.05 TB/s (64뱅크, tR 4 µs)")}
PEAK = 16 * 64 * 512 * 2 / 1000                      # tiles x rows x INT4 MACs x 2 ops, TOPS at 1 GHz

have = {x.name for x in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = [f for f in ("NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "Apple SD Gothic Neo")
                               if f in have][:1] + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

fig, ax = plt.subplots(figsize=(9.6, 6.0), dpi=200)
fig.patch.set_facecolor(BG)
ax.set_facecolor(BG)
ax.set_xscale("log", base=2)
ax.set_yscale("log", base=10)
X0, X1 = 1.5, 5200
for key, (col, bw, name) in SERIES.items():
    knee = PEAK / bw
    ax.plot([X0, knee], [X0 * bw, PEAK], color=col, lw=2, solid_capstyle="round", zorder=3, label=name)
ax.plot([PEAK / 3.072, X1], [PEAK, PEAK], color=INK2, lw=2, solid_capstyle="round", zorder=3)
ax.text(X1, PEAK * 1.07, f"MAC 한계  {PEAK:,.0f} TOPS", ha="right", va="bottom", color=INK, fontsize=10)

for key, (col, bw, name) in SERIES.items():
    f = ROOT / f"results/roofline_ROWS64_{key}.json"
    if f.exists():
        d = json.loads(f.read_text())
        ax.scatter([r["ops_per_byte"] for r in d], [r["tops"] for r in d], s=46, color=col, edgecolor=BG, linewidth=1.6, zorder=5)

marks = [(1, "1명"), (32, "32명"), (256, "256명"), (8192, "프리필 8K 토큰")]
for T, name in marks:
    x, y = m.roofline_point(m.V3, T)
    ax.scatter([x], [y], s=95, facecolor="none", edgecolor=INK, linewidth=1.6, zorder=6)
    dy, va = (1.28, "bottom") if T < 8192 else (0.78, "top")
    ax.annotate(name if T == 8192 else f"디코드 {name}", (x, y * dy), ha="right" if T < 8192 else "center", va=va, color=INK, fontsize=10)

ax.set_xlim(X0, X1)
ax.set_ylim(1.4, 2600)
ticks = [4, 16, 64, 256, 1024, 4096]
ax.set_xticks(ticks, [f"{t:,}" for t in ticks])
ax.set_yticks([10, 100, 1000], ["10", "100", "1,000"])
ax.minorticks_off()
ax.grid(True, color=GRID, lw=0.8, zorder=0)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color(AXIS)
ax.tick_params(colors=INK2, length=0, labelsize=10)
ax.set_xlabel("연산 강도: HBF에서 읽은 1바이트당 연산 수 (INT4 가중치, 4 = 토큰 1개만 쓰는 가중치)", color=INK2, fontsize=10, labelpad=8)
ax.set_ylabel("스택당 처리량 (TOPS)", color=INK2, fontsize=10)
fig.text(0.075, 0.955, "디코드는 전 구간이 HBF 대역폭에 걸린다", fontsize=15, color=INK, weight="bold", ha="left")
fig.text(0.075, 0.915, "HBF 1스택 + MAC 타일 16개, 1 GHz.  채운 점 = RTL 시뮬레이션(1채널 × 16),  빈 원 = DeepSeek-V3 671B 모델 계산",
         fontsize=10, color=INK2, ha="left")
leg = ax.legend(loc="lower right", frameon=False, fontsize=10, labelcolor=INK, handlelength=1.6)
fig.subplots_adjust(left=0.075, right=0.975, top=0.885, bottom=0.115)
out = ROOT / "results/roofline.png"
fig.savefig(out, facecolor=BG)
print(out)
