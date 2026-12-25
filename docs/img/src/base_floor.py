"""Floor plan of the HBF base die, to scale.   python base_floor.py <areas.json> <out.html>
UCIe modules and die size: bump map and section 10 of the specification. Channel strips: areas of the blocks (json).
Place and size of the vertical connections: assumption (12 mm2 as in arXiv 2607.10186, in the middle)."""
import json, sys
A = json.load(open(sys.argv[1]))
INK, SOFT, PAPER, CARD = "#1a1817", "#6a5650", "#fff7f4", "#ffffff"
READ, WRITE, MGMT, LINK, RAM, TSV, PHY = "#00799a", "#b45309", "#5b4b8a", "#990f3d", "#a9bcc4", "#e2cfec", "#4b3f3a"
STATE = {"laid": "layout", "synth": "synthesis", "guess": "estimate"}
o = []
def text(x, y, s, size=15, anchor="start", weight=400, fill=INK, extra=""):
    o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}" {extra}>{s}</text>')
def rect(x, y, w, h, fill="none", stroke="none", sw=1.0, extra=""):
    o.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')
def line(x1, y1, x2, y2, c=SOFT, w=1.2, extra=""):
    o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{w}" {extra}/>')
def area(k):                                                # mm2 as placed
    b = A["blocks"][k]
    return (b.get("cells", 0) / b.get("util", A["util"]) + b.get("ram", 0)) / 1e6

DW, DH = 10.975, 16.0                                       # mm
GROUPS = [(-4.69, -3.12), (-2.10, -0.52), (0.52, 2.11), (3.12, 4.69)]
PHY_Y = (6.09, 7.15)                                        # from the middle of the die, y up
SW = 0.65                                                   # a channel strip: a quarter of the distance between two groups
GAP = 0.04                                                  # mm between strips and between their rows: power straps, clock, repeaters
TSV_MM2, TSV_W = 12.0, 10.2

# rows of a strip from the UCIe side down: (name, blocks, colour, title, lines)
ROWS = [
    ("link", ["adapter", "link"], LINK, "Link", ["adapter, AXI over UCIe"]),
    ("regs", ["regs", "tables"], MGMT, "Management", ["registers, log, block table, start-up"]),
    ("ports", ["ports", "xbar"], READ, "Read ports and schedulers", ["four of each, crossbar"]),
    ("ram", ["pagebuf", "writeram"], RAM, "Memories", ["blue: page buffers, 1 MiB, two pages for every plane", "brown: write buffer, 256 KiB, 64 pages"]),
    ("write", ["write", "enc"], WRITE, "Write path", ["two encoders"]),
    ("dec", ["dec", "pins"], READ, "Error correction", ["four decoders, 48 GB/s each"]),
]
inner = SW - GAP
heights = {n: sum(area(b) for b in bs) / inner for n, bs, *_ in ROWS}
MW, MH, PER_ROW, N_PAGE, N_WRITE = .102384, .16416, 5, 32, 8        # outline of 2,048 x 129 bits; five side by side leave room for wires
heights["ram"] = -(-(N_PAGE + N_WRITE) // PER_ROW) * MH
SH = sum(heights.values()) + GAP * (len(ROWS) - 1)
strip = SW * SH
logic = sum(b.get("cells", 0) for b in A["blocks"].values()) / 1e6
ram = sum(b.get("ram", 0) for b in A["blocks"].values()) / 1e6

W, H = 1500, 1180
text(40, 58, "HBF base die: floor plan to scale", 32, weight=800)
text(40, 90, "16 × 10.975 mm. All 16 UCIe modules stand at one edge, each flash channel sits directly behind its module. 7 nm predictive kit.", 18, fill=SOFT)

# ---------------------------------------------------------------- the die
k = 62.0
X0, Y0 = 40, 128
cx, cy = X0 + DW * k / 2, Y0 + DH / 2 * k
px, py = (lambda x: cx + x * k), (lambda y: cy - y * k)
rect(X0, Y0, DW * k, DH * k, PAPER, INK, 2.2)
n = 0
top = PHY_Y[0] - 0.09                                       # the strips begin under the modules
for x0, x1 in GROUPS:
    m = (x1 - x0) / 4
    mid = (x0 + x1) / 2
    for i in range(4):
        rect(px(x0 + i * m) + .6, py(PHY_Y[1]), m * k - 1.2, (PHY_Y[1] - PHY_Y[0]) * k, PHY)
        text(px(x0 + (i + .5) * m), py(6.62) + 5, str(n), 13.5, "middle", 700, "#fff")
        sx = mid + (i - 2) * SW + GAP / 2
        y = top
        for name, _, c, *_ in ROWS:
            h = heights[name]
            rect(px(sx), py(y), inner * k, h * k, c, "none")
            y -= h + GAP
        rect(px(sx), py(top), inner * k, SH * k, "none", INK, 1.8 if n == 15 else .5)
        if n == 15: hot = (px(sx + inner), py(top), py(top - SH))
        # wires to the vertical connections
        xc = px(sx + inner / 2)
        line(xc, py(top - SH) + 3, xc, py(TSV_MM2 / TSV_W / 2) - 9, "#8b6aa5", 5, 'marker-end="url(#t)"')
        n += 1
text(cx, py(7.42), "UCIe-A x64 PHY, 16 modules: place only, circuit put aside", 14.5, "middle", 650)
line(px(-DW / 2), py(7.75), px(DW / 2), py(7.75), LINK, 5)
text(cx, Y0 - 10, "edge towards the NPU", 14.5, "middle", 650, LINK)
th = TSV_MM2 / TSV_W
rect(px(-TSV_W / 2), py(th / 2), TSV_W * k, th * k, TSV, "#7a5a8f", 1.6)
text(cx, py(0) - 5, "Vertical connections to the 16 flash dies", 18, "middle", 750)
text(cx, py(0) + 18, f"{TSV_MM2:.0f} mm² as published for such dies; the place in the middle is an assumption", 14.5, "middle")
wire = top - SH - th / 2
lab = py((top - SH + th / 2) / 2)
rect(px(-3.0), lab - 21, 6.0 * k, 54, PAPER)
text(cx, lab, f"{wire:.1f} mm of wires with registers on the way:", 15, "middle", 650)
text(cx, lab + 21, "4 stages are planned in each direction", 14.5, "middle")
free = DW * DH - 16 * strip - 4 * 1.575 * 1.06 - TSV_MM2
text(cx, py(-3.6), f"about {free:.0f} mm² free of logic", 20, "middle", 750)
for i, s in enumerate(["The die has the size of the flash dies above it, not that of its circuits.", "Room for supply of the flash dies, capacitors and an optional scratchpad."]):
    text(cx, py(-3.6) + 25 + 21 * i, s, 14.5, "middle", fill=SOFT)
rect(px(-1.5), py(-6.8), 3.0 * k, 0.55 * k, "none", SOFT, 1.4, 'stroke-dasharray="6 4"')
text(cx, py(-6.8) + 0.55 * k / 2 + 5, "direct-access test port", 14, "middle", fill=SOFT)

# ---------------------------------------------------------------- one channel
X1, Y1 = 830, 190
q = min(880 / SH, 330 / SW)
text(X1, 142, "One channel, enlarged", 24, weight=800)
text(X1, 167, f"{SW:.2f} × {SH:.2f} mm = {strip:.2f} mm²; 16 of them take {16 * strip:.0f} mm², {1600 * strip / DW / DH:.0f} % of the die", 16, fill=SOFT)
line(hot[0], hot[1], X1, Y1, INK, 1, 'stroke-dasharray="4 4"')
line(hot[0], hot[2], X1, Y1 + SH * q, INK, 1, 'stroke-dasharray="4 4"')
y = Y1
for name, bs, c, title, lines in ROWS:
    h = heights[name] * q
    rect(X1, y, inner * q, h, c if c == RAM else CARD, c if c != RAM else "#6d858f", 2)
    if c != RAM: rect(X1, y, 7, h, c)
    if name == "ram":
        mw, mh = MW * q, MH * q
        gap = (inner * q - PER_ROW * mw) / (PER_ROW + 1)
        for i in range(N_PAGE + N_WRITE):
            r, col = divmod(i, PER_ROW)
            wr = i >= N_PAGE
            rect(X1 + gap + col * (mw + gap), y + r * mh + 1, mw, mh - 2, "#f0d9bd" if wr else "#c7d5db", WRITE if wr else "#6d858f", 1)
    a = sum(area(b) for b in bs)
    states = {A["blocks"][b]["state"] for b in bs}
    s = " and ".join(STATE[z] for z in ("laid", "synth", "guess") if z in states)
    tx, ty = X1 + inner * q + 26, y + h / 2
    line(X1 + inner * q + 3, ty, tx - 6, ty, SOFT, 1)
    text(tx, ty - 5, title, 17, weight=750)
    for i, l in enumerate(lines): text(tx, ty + 14 + 19 * i, l, 14.5)
    text(tx, ty + 14 + 19 * len(lines) - 1, f"{a:.3f} mm², {s}", 13.5, fill=SOFT)
    y += h + GAP * q
yb = Y1 + SH * q + 30
for i, t in enumerate(["Data cross the strip once: from the vertical connections below to the UCIe module above.",
        f"Per channel {logic:.2f} mm² of cells and {ram:.2f} mm² of memories. The memories are outlines:",
        "the kit has none with two ports, so 1.5 times its placeholder with one port is assumed."]):
    text(X1, yb + 21 * i, t, 14.5)

style = "text{font-family:'Source Sans 3','DejaVu Sans',Arial,sans-serif}"
print(f"strip {SW} x {SH:.3f} mm = {strip:.3f} mm2, 16: {16 * strip:.1f} mm2; logic {logic:.3f} mm2, memories {ram:.3f} mm2; free {free:.0f} mm2; wires {wire:.2f} mm")
open(sys.argv[2], "w").write(f'''<!DOCTYPE html><meta charset="utf-8"><style>body{{margin:0;background:{PAPER}}}{style}</style>
<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><defs><marker id="t" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="3.2" markerHeight="3.2" orient="auto"><path d="M0 0L10 5L0 10z" fill="#8b6aa5"/></marker></defs>
<rect width="{W}" height="{H}" fill="{PAPER}"/>{"".join(o)}</svg>''')
