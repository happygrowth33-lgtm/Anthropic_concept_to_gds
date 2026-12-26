#!/usr/bin/env python3
"""Floor plan of the compute die at real sizes: die, one channel strip, one attention tile.   python3 npu_die.py
Writes npu_die.json, npu_die.svg, npu_die.png beside this file and prints the checks: overlaps, reach of the UCIe modules, wires through every cut.

Coordinates are those of the layout, not of the package picture: x along the 33 mm edge, d down from the edge at the flash stacks. The die stands
like this because macros can be mirrored but not turned (all gates of a die run the same way), and the strips have the flash at their top edge.
Outlines of blocks come from the flow folder, so the picture follows the layouts. Every size says where it comes from (list SRC)."""
import json, re, subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent; F = HERE.parent
SRC = dict(L="outline of a finished layout", R="outline of a run in the queue", B="outline of the same block on the base die", S="cells after synthesis, 65 % filled",
           P="published size", A="assumed")


def core(name):                                 # mm, from the flow files of the block
    t = (F / f"{name}.mk").read_text(); return tuple(float(re.search(rf"CORE_{c}\s*=\s*([\d.]+)", t)[1]) / 1e3 for c in "WH")


# ------------------------------------------------------------------ channel strip, from the flash end down (mm)
LAY = json.loads((HERE / "layouts.json").read_text())
real = lambda b: tuple(LAY[b][k] / 1e3 for k in "wh")                       # outline that the layout has (tools/floorplan_check.py compares them again)
TILE4 = real("mac_tile_fp4_core")               # FP4 tile
P, SH = real("npu_channel")                     # joined strip: the strips touch, so its width is the pitch
SW = 0.641952                                   # width of its cores; beside them stands the clock spine
LANE, SEG, EA, MID, EB = (core(n) for n in ("npu_rd_lane", "npu_act_seg", "npu_edge_a", "npu_mid_core", "npu_edge_b"))
ADP, LNK = (0.435456, 0.0864), core("npu_link_host")
GAP = (SH - sum(b[1] for b in (ADP, LNK, LANE, TILE4, EA, MID, EB, TILE4)) - 0.0864 - 0.0648) / 9      # between two cores: what the joined strip leaves, in equal parts
strip, v = [], 0.0                              # (name, u, v, w, h, kind, source)
def row(items, h):
    global v
    for n, u, w, hh, k, s in items: strip.append((n, u, v, w, hh, k, s))
    v += h + GAP
row([("UCIe adapter", (SW - ADP[0]) / 2, *ADP, "link", "B")], ADP[1])
row([("AXI over UCIe", (SW - LNK[0]) / 2, *LNK, "link", "R")], LNK[1])
row([(f"flash reader {p}", 0.0009 + p * (SW - 0.0018) / 4, *LANE, "read", "R") for p in range(4)], LANE[1])
row([("band", 0, SW, 0.0864, "flat", "A")], 0.0864)
def tile(name, flip):
    n = [(f"{name} {s}", 0, SEG[0], SEG[1], "act", "R") for s in range(4)]
    for s, i in enumerate(n): strip.append((i[0], 0, v + (0 if flip else TILE4[1] - 4 * SEG[1] - 3 * 0.0013) + s * (SEG[1] + 0.0013), *i[2:]))
    row([(f"FP4 tile {name}", SEG[0] + 0.0013, *TILE4, "fp4", "L")], TILE4[1])
tile("A", True)
row([("edge A", 0, *EA, "eng", "R")], EA[1])
row([("middle", 0, *MID, "eng", "R")], MID[1])
row([("edge B", 0, *EB, "eng", "R")], EB[1])
tile("B", False)
row([("band", 0, SW, 0.0648, "flat", "A")], 0.0648)
assert abs(v - GAP - SH) < 1e-6

# ------------------------------------------------------------------ attention tile (mm)
GRP = core("attn_group")
TW, TH, TURN = 2.15, 1.27, 0.071                 # tile; band in which the buses turn from one column to the next
GX = GRP[0] + 0.0043
attn_syn = dict(general=0.051, scan=0.038, lists=0.033, adapter=0.076, routers=0.221)     # mm2 of cells and memories, soc.md section 16
head_mm2, extra_mm2 = 0.77 * 0.13, sum(attn_syn.values()) / 0.65
rows_mm2 = 8 * GX * (2 * GRP[1] + 2 * TURN)
tile_need = rows_mm2 + head_mm2 + extra_mm2

# ------------------------------------------------------------------ die (mm); left half, the right half is its mirror image
W, D = 33.0, 26.0
PHY_W, PHY_L = 2.5, 8.0                         # HBM4 PHY, outline
UW, UD, UEDGE = 0.3888, 1.043, 0.10             # UCIe module x64; distance from the die edge assumed
GROUPS = (-3.905, -1.310, 1.315, 3.905)         # middles of the four groups of modules from the middle of the stack: base die
X4 = 5.0                                        # left edge of the FP4 block
SPREAD = 0.30                                   # between modules and strips: wires from pitch 0.389 to 0.648
d0 = UEDGE + UD + SPREAD; d1 = d0 + SH          # strips
FAR, NEAR = 2.8, 2.1                            # wire channels beside the array, notes_soc_noc.md
NC, NR = 4, 8                                   # columns and rows of attention tiles of a half
XA = PHY_W + FAR; DA = D - 1.15 - NR * TH        # corner of the array
B = []                                          # (name, x, d, w, h, kind, source, count of the real thing)
def both(n, x, d, w, h, k, s): B.append((n, x, d, w, h, k, s)); B.append((n, W - x - w, d, w, h, k, s))
for y, n in ((3.5, "near"), (14.5, "far")): both(f"HBM4 PHY, {n} stack", 0, y, PHY_W, PHY_L, "phy", "A")
c4 = X4 + 8 * P
for g in GROUPS:
    for m in range(4): both("UCIe module", c4 + g + (m - 2) * UW, UEDGE, UW, UD, "phy", "P")
for c in range(16): both("strip", X4 + c * P, d0, P, SH, "strip", "R")
for i in range(8):
    both("HBM controller", PHY_W, 3.5 + i, 1.4, 0.96, "port", "S")
    both("HBM port", PHY_W, DA + i * TH, 1.4, TH - 0.04, "port", "S")
    both("mesh port", XA + NC * TW + 0.35, DA + i * TH, 1.4, TH - 0.04, "port", "S")
    for c in range(NC): both("attention tile", XA + c * TW, DA + i * TH, TW - 0.02, TH - 0.02, "fp8", "R")
XV = XA + NC * TW + NEAR; XM = X4 + 16 * P + 0.2
for i in range(4):                              # 8 tiles of 1.57 mm2 of cells and memories: four between the arrays, four between the FP4 blocks
    B.append(("vector tile", XV, DA + 2 * i * TH, W - 2 * XV, 2 * TH - 0.02, "vec", "S"))
    B.append(("vector tile", XM, 3.3 + 1.33 * i, W - 2 * XM, 1.31, "vec", "S"))
both("activation store", 11.3, DA - 1.75, 2.0, 1.6, "eng", "S")
for m in range(8): B.append(("link to the other die", W / 2 + (m - 4) * UW, D - UEDGE - UD, UW, UD, "phy", "P"))
B.append(("host link", W / 2 - UW / 2, UEDGE, UW, UD, "phy", "P"))
B.append(("controller", W / 2 - 0.2, 2.2, 0.4, 0.4, "vec", "S"))

# ------------------------------------------------------------------ checks
bad = []
for i, a in enumerate(B):
    if a[1] < -1e-9 or a[2] < -1e-9 or a[1] + a[3] > W + 1e-9 or a[2] + a[4] > D + 1e-9: bad.append(f"{a[0]} leaves the die")
    for b in B[i + 1:]:
        if min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > 1e-6 and min(a[2] + a[4], b[2] + b[4]) - max(a[2], b[2]) > 1e-6: bad.append(f"{a[0]} over {b[0]} at x {a[1]:.2f} d {a[2]:.2f}")
if tile_need > TW * TH: bad.append(f"attention tile needs {tile_need:.2f} mm2, has {TW * TH:.2f}")
stack = (c4 - 5.4875, c4 + 5.4875)
if stack[1] > W - stack[1]: bad.append("the two flash stacks touch")
# tracks per mm that the router can use: M6, M7 from its report (notes_soc_noc.md), M4, M5 the same share of theirs
M4, M5, M6, M7 = 14750, 14043, 11065, 10533
RING, LINK = 3704, 2353                         # wires of a ring link (1,536 bits each way) and of a link of the near memory to the mesh
beside = sum(1 for i in range(8) if 3.5 + i + 0.5 < d1)
CUT = [("under the FP4 block, at its left end: 16 ring links, 8 links of the near memory", DA - d1, M4 + M6, 16 * RING + 8 * LINK),
       ("the same at the activation store", DA - d1 - 1.75, M4 + M6, sum(1 for c in range(16) if X4 + (c + .5) * P > 11.3) * RING + 8 * LINK),
       (f"left of the FP4 block, at its lower end: {beside} ring links, {beside} links of the near memory", X4 - PHY_W, M5 + M7, beside * (RING + LINK)),
       ("left of the array, at its upper end: 8 ring links to the far memory", FAR, M5 + M7, 8 * RING),
       ("right of the array, at its upper end: 8 links of the near memory, second plane", NEAR, M5 + M7, 8 * LINK + 634 * 2),
       ("between UCIe modules and strips: outer module of a group, 0.29 mm to the side", SPREAD, M4 + M6, 4200),
       ("mesh, one side of a tile", TH, M6, 5512)]
reach = 0.85 + UEDGE                            # base die: modules 0.85 mm from its edge (bump map)
lines = [f"strip {P * 1e3:.3f} x {SH * 1e3:.3f} um; FP4 block {16 * P:.3f} x {SH:.3f} mm at x {X4:.2f}, d {d0:.3f} .. {d1:.3f}",
         f"flash stacks at x {stack[0]:.2f} .. {stack[1]:.2f} and {W - stack[1]:.2f} .. {W - stack[0]:.2f} mm, {W - 2 * stack[1]:.2f} mm between them (before: 2.60 .. 13.58 and 19.43 .. 30.40)",
         f"modules: {reach:.2f} mm plus the gap between the dies, limit 2 mm: gap up to {2 - reach:.2f} mm",
         f"attention tile: 16 groups with their turns {rows_mm2:.2f} + head {head_mm2:.2f} + network, general mode and lists {extra_mm2:.2f} = {tile_need:.2f} mm2, place {TW} x {TH} = {TW * TH:.2f}",
         f"attention tiles: {2 * NC * NR} of {TW} x {TH} mm; the 96 of the architecture brief would need {96 * tile_need:.0f} mm2, between the channels are {2 * (W / 2 - 0.7 - XA - NEAR) * NR * TH:.0f}"]
cuts = [(n, w, m, k, k / (m * w)) for n, w, m, k in CUT]
area = {}
for b in B: area[b[5]] = area.get(b[5], 0) + b[3] * b[4]


# ------------------------------------------------------------------ picture
INK, SOFT, PAPER = "#1a1817", "#5f5450", "#ffffff"
COL = dict(phy="#4b3f3a", strip="#00799a", port="#8a7440", fp8="#3f8f6b", vec="#5b4b8a", eng="#b45309", link="#990f3d", read="#6a8f1f", act="#7f98a3", fp4="#00799a", flat="#d9d2cd")
o = []
def rect(x, y, w, h, fill="none", stroke="none", sw=1.0, extra=""): o.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')
def text(x, y, s, size=15, anchor="start", weight=400, fill=INK, extra=""): o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}" {extra}>{s}</text>')
def line(x1, y1, x2, y2, c=SOFT, w=1.2, extra=""): o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{w}" {extra}/>')
SIZE = [("bank?", 19.008, 31.104), ("lane?*u_f.", 19.008, 31.104), ("u_res.", 18.576, 31.104), ("u_fifo.", 50.544, 82.944), ("quarter?", 10.8, 27.648), ("u_reduce", 94.608, 94.608), ("u_row", 90.72, 63.504),
        ("u_stage", 194.4, 99.36), ("u_lane", 93.312, 60.48)]
def macros(block, w=None, h=None):              # (x, y, w, h) in um from the lower left corner, as the flow places them
    for l in (F / f"{block}_place.txt").read_text().splitlines():
        if l.startswith("#") or not l.strip(): continue
        n, x, y, _ = l.split(); a, b = (w, h) if w else next((a, b) for k, a, b in SIZE if all(q in n for q in k.split("*")))
        yield float(x), float(y), a, b


def draw():
    X, Y, k = 40, 150, 40.0
    text(X, 46, "Compute die at real sizes: die, channel strip, attention tile", 30, weight=800)
    text(X, 78, "7 nm (ASAP7). Outlines of the blocks as they go through the layout flow; ports, vector tiles and stores from their area after synthesis; HBM4 PHYs are outlines of an assumed size.", 16, fill=SOFT)
    text(X, 101, "Drawn as the layout tool sees it: the flash stacks are at the upper edge, because macros can be mirrored but not turned.", 16, fill=SOFT)
    for s in (stack, (W - stack[1], W - stack[0])):
        rect(X + s[0] * k, Y - 26, (s[1] - s[0]) * k, 22, COL["link"]); text(X + sum(s) / 2 * k, Y - 10, "flash stack, 16 channels, 3 TB/s", 14, "middle", 700, "#fff")
    rect(X, Y, W * k, D * k, PAPER, INK, 2)
    for n, x, d, w, h, kind, s in B:
        px, py, pw, ph = X + x * k, Y + d * k, w * k, h * k
        if kind == "strip":
            for m, u, vv, ww, hh, kk, _ in strip: rect(px + ((P - SW) / 2 + u) * k, py + vv * k, ww * k, hh * k, COL[kk])
        else: rect(px, py, pw, ph, COL[kind], "#fff" if n == "UCIe module" or "other die" in n else "none", .6)
        if n.startswith("HBM4"): text(px + pw / 2, py + ph / 2, n, 17, "middle", 700, "#fff", f'transform="rotate({-90 if x < 9 else 90} {px + pw / 2:.1f} {py + ph / 2:.1f}) translate(0 6)"')
    def tag(x, d, s, size=17, w=700): text(X + x * k, Y + d * k, s, size, "middle", w, "#fff", 'paint-order="stroke" stroke="#1a1817" stroke-width="3.5" stroke-opacity=".75"')
    for f in (lambda x: x, lambda x: W - x):
        tag(f(c4), d0 + 2.9, "FP4 tiles A"); tag(f(c4), d0 + 6.6, "FP4 tiles B"); tag(f(c4), d0 + 0.95, "flash readers", 15)
        tag(f(XA + NC * TW / 2), DA + NR * TH / 2 - 0.1, f"{NC * NR} attention tiles of 128 rows"); tag(f(XA + NC * TW / 2), DA + NR * TH / 2 + 0.45, f"{TW} x {TH} mm each", 15, 500)
        text(X + f(6.6) * k, Y + (d1 + DA) / 2 * k - 8, "wires: 16 ring links to the HBM controllers,", 15, "middle", 500, SOFT); text(X + f(6.6) * k, Y + (d1 + DA) / 2 * k + 12, "8 links from the near HBM stack to the mesh", 15, "middle", 500, SOFT)
        tag(f(12.3), DA - 0.95, "activation", 13); tag(f(12.3), DA - 0.6, "store", 13)
    tag(W / 2, DA + 5.2, "vector", 13); tag(W / 2, DA + 5.55, "tiles", 13); tag(W / 2, 6.0, "vector tiles", 14); tag(W / 2, D - 0.55, "to the other die", 13); tag(W / 2, 1.75, "host link", 12, 600)
    text(X + W * k, Y + D * k + 20, f"{W:.0f} x {D:.0f} mm", 15, "end", 600)
    y = Y + D * k + 34
    for i, (n, w, m, w_, f) in enumerate(cuts): text(X, y + 18 * i, f"{f:.0%}", 14, weight=700); text(X + 44, y + 18 * i, f"of the tracks used by {w_:,} wires through {w:.2f} mm: {n}", 14, fill=SOFT)
    # strip, turned by 90 degrees for the page
    Y2, k2 = y + 18 * len(cuts) + 74, 1320 / SH
    text(X, Y2 - 36, f"One channel strip, {SH * 1e3:,.0f} x {SW * 1e3:.0f} um", 23, weight=800); text(X, Y2 - 13, "Turned by 90 degrees for this page: flash at the left, HBM at the right. Light: memories, places as in the flow.", 15, fill=SOFT)
    rect(X, Y2, SH * k2, P * k2, "#f4efec")
    def inner(x, y, w, h, n, flip, b, *size):   # block with its macros; x, y, w, h on the page, the strip's v runs to the right
        for mx, my, mw, mh in macros(b, *size):
            a = my if flip else n[1] * 1e3 - my - mh
            rect(x + a / 1e3 * k2, y + mx / 1e3 * k2, mh / 1e3 * k2, mw / 1e3 * k2, "#fff", extra='opacity=".45"')
    for n, u, vv, w, h, kk, _ in strip:
        a = (X + vv * k2, Y2 + (P - SW) / 2 * k2 + u * k2, h * k2, w * k2); rect(*a, COL[kk], "#fff", .5)
        if kk == "read": inner(*a, (w, h), False, "npu_rd_lane", 143.856, 231.552)
        if kk == "act": inner(*a, (w, h), n.startswith("A"), "npu_act_seg", 53.136, 88.128)
        if n in ("edge A", "middle", "edge B"): inner(*a, (w, h), False, {"edge A": "npu_edge_a", "middle": "npu_mid_core", "edge B": "npu_edge_b"}[n])
        if kk == "fp4":
            for g in range(4): rect(a[0] + (0.0045 + g * 0.744336 + (0.032 if n.endswith("B") else 0)) * k2 * 1.0, a[1] + 2, 0.74304 * k2, a[3] - 4, "none", "#fff", .8, 'opacity=".6"')
            text(a[0] + a[2] / 2, a[1] + a[3] / 2 + 6, n + ": 128 row macros", 16, "middle", 700, "#fff")
    names = [("link end", 0.19), ("4 flash readers", 0.92), ("activations A", 3.0), ("edge A, middle, edge B", 4.87), ("activations B", 6.6)]
    for s, a in names: text(X + a * k2, Y2 + P * k2 + 20, s, 14, "middle", 500, SOFT)
    # attention tile
    Y3, k3 = Y2 + P * k2 + 110, 400
    text(X, Y3 - 36, f"One attention tile, {TW * 1e3:,.0f} x {TH * 1e3:,.0f} um: 16 groups of 8 FP8 rows with their memories", 23, weight=800)
    text(X, Y3 - 13, "The buses run down one column and up the next. Green: row macros, light: memories, both where the flow places them.", 15, fill=SOFT)
    rect(X, Y3, TW * k3, TH * k3, "#f4efec", INK, 1.2); o.append('<defs><g id="grp">'); rect(0, 0, GRP[0] * k3, GRP[1] * k3, "#cfe3d8")
    for mx, my, mw, mh in macros("attn_group"): rect(mx / 1e3 * k3, (GRP[1] - (my + mh) / 1e3) * k3, mw / 1e3 * k3, mh / 1e3 * k3, COL["fp8"] if mw > 50 else "#7f98a3")
    o.append("</g></defs>")
    for c in range(8):
        for g in range(2): o.append(f'<use href="#grp" x="{X + (0.008 + c * GX) * k3:.1f}" y="{Y3 + (TURN + g * (GRP[1] + 0.004)) * k3:.1f}"/>')
    ax = X + (0.02 + 8 * GX) * k3
    rect(ax, Y3 + 10, X + TW * k3 - ax - 8, TH * k3 - 20, COL["port"], extra='opacity=".85"')
    for i, s in enumerate(("sequencer, loads,", "normalization,", "key/value buffer,", "network routers,", "general mode, lists")): text((ax + X + TW * k3) / 2, Y3 + TH * k3 / 2 - 40 + 22 * i, s, 15, "middle", 600, "#fff")
    fx = X + TW * k3 + 36
    for i, (a, b) in enumerate((("Group", f"{GRP[0] * 1e3:.1f} x {GRP[1] * 1e3:.1f} um, 8 row macros, 64 memories"), ("16 groups with turns", f"{rows_mm2:.2f} mm2"), ("Head", f"{head_mm2:.2f} mm2"),
                                ("Network, general mode, lists", f"{extra_mm2:.2f} mm2 at 65 % filled"), ("Sum", f"{tile_need:.2f} mm2, earlier plan 1.28 (cells only)"), ("Tiles on the die", f"{2 * NC * NR}, earlier plan 90"))):
        text(fx, Y3 + 26 + 46 * i, a, 16, weight=800); text(fx, Y3 + 46 + 46 * i, b, 15, fill=SOFT)
    HH = Y3 + TH * k3 + 30
    s = f'<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="{HH:.0f}" viewBox="0 0 1400 {HH:.0f}" font-family="Inter, Arial, sans-serif"><rect width="1400" height="{HH:.0f}" fill="#fff"/>{"".join(o)}</svg>'
    (HERE / "npu_die.svg").write_text(s)
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--disable-background-networking", "--disable-component-update", f"--window-size=1400,{HH:.0f}",
                    f"--screenshot={HERE}/npu_die.png", f"file://{HERE}/npu_die.svg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    print("\n".join(bad) or "no overlap, everything on the die"); print("\n".join(lines))
    for n, w, m, k, f in cuts: print(f"  {f:4.0%} of the tracks: {k:6,} wires through {w:.2f} mm, {n}")
    print("mm2:", {k: round(a, 1) for k, a in area.items()}, "sum", round(sum(area.values())), "of", W * D)
    json.dump(dict(unit="mm; x along the long edge, d from the edge at the flash stacks", die=[W, D], sources=SRC, checks=lines, faults=bad,
                   blocks=[dict(zip(("name", "x", "d", "w", "h", "kind", "source"), (b[0], *(round(z, 6) for z in b[1:5]), *b[5:]))) for b in B],
                   strip=[dict(zip(("name", "u", "v", "w", "h", "kind", "source"), (b[0], *(round(z, 6) for z in b[1:5]), *b[5:]))) for b in strip],
                   cuts=[dict(where=n, mm=round(w, 3), tracks_per_mm=m, wires=k, used=round(f, 3)) for n, w, m, k, f in cuts]), open(HERE / "npu_die.json", "w"), indent=1)
    draw()
