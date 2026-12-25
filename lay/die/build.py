#!/usr/bin/env python3
"""Puts the HBF base die together, 10,975 x 16,000 um, module hbf_base_die: out/hbf_base_die.gds.gz and out/die.json.

  c.sh build.py            the runs of the macros stand in runs.json; "hbf_base_die_ch": "<run>" there puts the finished strip in

Parts with a layout come as they are (GDS and LEF of their run); a part whose run is not finished is an outline with its pins.
Every signal between two parts passes by touching: all pins stand at the edges, the neighbour has its pin at the same place, or a
field of short wires lies between them (jog.py). What this script draws itself: these fields, frames for circuits that are left out,
the power grid above the macros (M8, M9, thick metal), bumps, vertical connections, seal ring. check.py proves the connections.
"""
import json
import math
import klayout.db as db
import geo
import parts
import pinmap
from jog import jog
from inside import Inside, stage

OUT = geo.LAY / "die/out"
M5, M7, V7, M8, V8, M9, V9, PAD = 50, 70, 75, 80, 85, 90, 95, 96            # kit
EDGE, FRAME, VERT, BUMP = 235, 240, 241, 242                                # outline; ours: frames, vertical connections, bumps
RAILS = ["VCCT", "VSS", "VCC", "VCCQ", "VPPH", "VPPL", "DA", "IEEE", "UCIe", "global"]      # datatype on layer BUMP
VDD_RAIL = "VCCT"                       # assumption: 0.75 V, the only rail that ends in the base die (figure 28)

ly = db.Layout(); ly.dbu = 0.00025      # as the macros
inside = Inside(ly)
die = ly.create_cell("hbf_base_die")
L = lambda n, d=0: ly.layer(n, d)
R0, MY = db.DTrans.R0, db.DTrans.M90


def box(cell, layer, x0, y0, x1, y1, d=0): cell.shapes(L(layer, d)).insert(db.DBox(x0, y0, x1, y1))
def text(cell, s, x, y): cell.shapes(L(FRAME, 1)).insert(db.DText(s, db.DTrans(x, y)))
def put(cell, x, y, mirror=False, w=0.0, into=die):         # lower left corner at x, y; w = width of a mirrored cell
    into.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(MY, x + w, y) if mirror else db.DTrans(R0, x, y)))
def array(cell, x, y, dx, dy, nx, ny, into=die):
    if nx > 0 and ny > 0: into.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(R0, x, y), db.DVector(dx, 0), db.DVector(0, dy), nx, ny))


strip, aon, *bands, step = macros = [parts.load(n) for n in (parts.STRIP, parts.AON, parts.BAND0, parts.BAND1, parts.STEP)]
for m in macros:
    m.cell = ly.create_cell(m.name)
    if m.run:
        src = db.Layout(); src.read(str(m.gds)); assert src.dbu == ly.dbu
        m.cell.copy_tree(src.top_cell())
    else:
        box(m.cell, EDGE, 0, 0, m.width, m.height)
        for l, *r in m.pins.values(): box(m.cell, int(l[1:]) * 10, *r)
if not strip.run:                                                           # its blocks as the floor plan has them
    p = json.loads((geo.LAY / "plan/channel.json").read_text())
    def outline(x, y, w, h, s, d=2): box(strip.cell, FRAME, x, y, x + w, y + h, d); text(strip.cell, s, x + 4, y + 4)
    runs = json.loads((geo.LAY / "die/inside.json").read_text())
    for n, b in p["blocks"].items(): inside.put(strip.cell, n, runs.get(n), b["x"], b["y"], b["width"], b["height"], outline)
    s = p["power"]
    strip.power = {"VDD": [], "VSS": []}
    for k in range(int((geo.STRIP_H - 2 * s["offset"]) / 2.16) + 1):
        y = s["offset"] + 2.16 * k; r = (1.08, y - s["width"] / 2, geo.STRIP_W - 1.08, y + s["width"] / 2)
        strip.power[("VDD", "VSS")[k % 2]].append(("M8", *r)); box(strip.cell, M8, *r)

# ---------------------------------------------------------------- frames for circuits that are left out: outline and pins
def frame(name, w, h, pins, note):
    c = ly.create_cell(name)
    box(c, EDGE, 0, 0, w, h); box(c, FRAME, 0, 0, w, h); text(c, note, w / 2, h / 2)
    for l, *r in pins.values(): box(c, int(l[1:]) * 10, *r)
    return dict(cell=c, name=name, width=w, height=h, pins=pins)


def at_lower(xs): return {n: ("M5", x - 0.012, 0, x + 0.012, 0.084) for n, x in xs.items()}


# PHY: pins of the RDI where the band has them; they are the same for both modules above a band and for both kinds of band
rdi = [n for n in strip.up if n.startswith("r_") or n == "lclk"] + ["phy_sb_rst_n", "phy_mb_rst_n"]
phy_x = [{n: round(b.up[pinmap.band_port("p", j, n)] - j * geo.PHY_PITCH - (geo.PHY_PITCH - geo.PHY_W) / 2, 3) for n in rdi} for b in bands for j in (0, 1)]
assert all(p == phy_x[0] for p in phy_x)
phy = frame("hbf_ucie_phy_frame", geo.PHY_W, geo.PHY_H, at_lower(phy_x[0]), "UCIe-A x64 module: circuit left out")
circle = lambda r, n=16: db.DPolygon([db.DPoint(r * math.cos(2 * math.pi * (i + .5) / n), r * math.sin(2 * math.pi * (i + .5) / n)) for i in range(n)])
bump = {}
for k, r in enumerate(RAILS):
    bump[r] = ly.create_cell(f"bump_{r}")
    bump[r].shapes(L(BUMP, k)).insert(circle(12.5)); bump[r].shapes(L(PAD)).insert(circle(13))
nu = 0
for i in range(17):                                                         # table 36: lattice 45 x 78 um, every second column shifted
    for j in range(13):
        put(bump["UCIe"], geo.PHY_W / 2 + (i - 8) * 22.5, 34 + 78 * j + (39 if i % 2 else 0), into=phy["cell"]); nu += 1
# field of the vertical connections of a channel: half of them signals of 4 Gb/s, half supply, in turns
FIELD_H, VP, VN = 1235.52, 22.464, (28, 55)
field_pins = {}
for c in (0, 1):
    for n, x in step.low.items(): field_pins[f"{c}.{n}"] = ("M5", c * geo.PINS_W + x - 0.012, FIELD_H - 0.084, c * geo.PINS_W + x + 0.012, FIELD_H)
field = frame("hbf_vertical_frame", geo.STRIP_W, FIELD_H, field_pins, "vertical connections, 4:1 serialisers and drivers: left out")
vert = []
for k in (0, 1):
    vert.append(ly.create_cell(("vert_signal", "vert_supply")[k])); vert[k].shapes(L(VERT, k)).insert(circle(2.5, 8))
x0 = (geo.STRIP_W - VP * (VN[0] - 1)) / 2
for i in range(VN[0]):
    for k in (0, 1): array(vert[k], x0 + VP * i, VP / 2 + VP * ((i + k) % 2), 1, 2 * VP, 1, (VN[1] - (i + k) % 2 + 1) // 2, field["cell"])
# global pins above the always-on part, detectors below it
GAP_X = geo.GROUP_X[2] - 2 * geo.PHY_PITCH
gpio_pins = {n: ("M5", GAP_X - geo.MID + x - 0.012, 0, GAP_X - geo.MID + x + 0.012, 0.084) for n, x in aon.up.items()}
gpio = frame("hbf_gpio_frame", 2 * GAP_X, geo.PHY_H, gpio_pins, "pins of the stack: receivers, drivers, PLL: left out")
GLOBAL = ["RESETSB_n"] * 2 + ["RESETBD_n"] * 2 + ["REFCLK"] * 4 + ["READY"] * 2 + ["CATTRIP"] * 2 + ["STRAP"] * 8 + ["CHIPID"] * 6 + ["Vmon"] * 4        # table 6 without DA
for k in range(14 * 9):                                                     # places are an assumption: figure 37 does not show them
    i, j = divmod(k, 9); inner = 4 <= i < 10 and j < len(GLOBAL) // 6
    put(bump["global" if inner else ("VSS", "VCCT")[(i + j) % 2]], GAP_X + (i - 6.5) * 70, 60 + 110 * j + (55 if i % 2 else 0), into=gpio["cell"])
ANALOG_H = 200.88
analog = frame("hbf_analog_frame", geo.AON_W, ANALOG_H, {n: ("M5", x - 0.012, ANALOG_H - 0.084, x + 0.012, ANALOG_H) for n, x in aon.low.items()},
               "supply detectors, temperature sensor: left out")
# outer ends of the wires of the always-on part: the answers of channels that do not exist are 0, all tied to VSS
CAP_W, CX = 2.16, 0.588
cap = ly.create_cell("hbf_die_cap")
box(cap, EDGE, 0, 0, CAP_W, geo.BAND_H)
rsp = [(r[1] + r[3]) / 2 for n, (l, *r) in bands[1].pins.items() if n.startswith("f_rsp")]
for y in rsp: box(cap, 40, 0, y - 0.012, 1.0, y + 0.012); box(cap, 45, CX - 0.012, y - 0.012, CX + 0.012, y + 0.012)
box(cap, M5, CX - 0.012, min(rsp) - 0.3, CX + 0.012, max(rsp) + 0.3)
for i in (12, 22, 32, 40):                                                  # up to the VSS straps of the band beside it, M5 to M8
    y = 3.78 + 4.32 * i; y6 = 0.016 + 0.064 * round((y - 0.016) / 0.064); x7 = CX + 0.004
    box(cap, 55, CX - 0.012, y6 - 0.016, CX + 0.012, y6 + 0.016); box(cap, 60, CX - 0.1, y6 - 0.016, CX + 0.1, y6 + 0.016)
    box(cap, 65, x7 - 0.016, y6 - 0.016, x7 + 0.016, y6 + 0.016); box(cap, M7, x7 - 0.016, y - 0.267, x7 + 0.016, y + 0.267)
    box(cap, V7, x7 - 0.016, y - 0.24, x7 + 0.016, y + 0.24); box(cap, M8, 0, y - 0.24, 1.2, y + 0.24)

# ---------------------------------------------------------------- fields of wires at both edges of a strip
W = geo.STRIP_W
lower = {n: round(bands[0].low[pinmap.band_port("s", 0, n)] - geo.STRIP_X[0], 3) for n in strip.up}
for b in bands:
    for j in (0, 1): assert all(abs(b.low[pinmap.band_port("s", j, n)] - geo.STRIP_X[j] - lower[n]) < 0.0005 for n in strip.up), "bands differ"
jog_top, t1 = jog(ly, "hbf_die_jog_top", W, lower, strip.up)
lower = {n: round(c * geo.PINS_W + step.up[s if s in ("clk", "rst_n") else "u_" + s], 3) for n in strip.low for c, s in [geo.pins_signal(n)]}
jog_bot, t2 = jog(ly, "hbf_die_jog_bot", W, strip.low, lower)
print(f"wires beside the strip: {len(strip.up)} nets on {t1} tracks above, {len(strip.low)} nets on {t2} tracks below")

# ---------------------------------------------------------------- places
places = []                                                                 # [kind, cell, name, x, y, w, h, mirrored]
def place(kind, cell, name, x, y, w, h, mirror=False):
    put(cell, x, y, mirror, w); places.append([kind, cell.name, name, round(x, 3), round(y, 3), round(w, 3), round(h, 3), mirror])


BAND_Y = geo.PHY_Y - geo.BAND_H
FIELD_Y = geo.FIELD_TOP - FIELD_H
for s in (0, 1):
    for m in range(4):
        x = -(geo.MID + (m + 1) * geo.BAND_W) if s == 0 else geo.MID + m * geo.BAND_W
        place("wires", bands[m % 2].cell, f"side[{s}].pair[{m}].u_band", x, BAND_Y, geo.BAND_W, geo.BAND_H, (s == 0) == (m % 2 == 1))
place("always-on", aon.cell, "u_aon", -geo.MID, BAND_Y, geo.AON_W, geo.AON_H)
for c in range(16):
    x, mir = geo.strip_x(c)
    place("UCIe PHY (left out)", phy["cell"], f"phy[{c}]", geo.phy_x(c), geo.PHY_Y, geo.PHY_W, geo.PHY_H, mir)
    place("wires", jog_top, f"jog_top[{c}]", x, geo.STRIP_TOP, W, geo.JOG, mir)
    place("channel", strip.cell, f"strip[{c}]", x, geo.STRIP_TOP - geo.STRIP_H, W, geo.STRIP_H, mir)
    place("wires", jog_bot, f"jog_bot[{c}]", x, geo.PINS_TOP, W, geo.JOG, mir)
    for h in (0, 1):
        for k in range(geo.STAGES):
            place("wires to the core dies", step.cell, f"pins[{c}].ch[{h}].step[{k}]", x + ((1 - h) if mir else h) * geo.PINS_W,
                  geo.PINS_TOP - (k + 1) * geo.PINS_H, geo.PINS_W, geo.PINS_H, mir)
    place("vertical connections (left out)", field["cell"], f"field[{c}]", x, FIELD_Y, W, FIELD_H, mir)
place("pins of the stack (left out)", gpio["cell"], "gpio", -GAP_X, geo.PHY_Y, 2 * GAP_X, geo.PHY_H)
place("always-on", analog["cell"], "analog", -geo.MID, BAND_Y - ANALOG_H, geo.AON_W, ANALOG_H)
X_END = geo.MID + 4 * geo.BAND_W
place("wires", cap, "cap[1]", X_END, BAND_Y, CAP_W, geo.BAND_H); place("wires", cap, "cap[0]", -X_END - CAP_W, BAND_Y, CAP_W, geo.BAND_H, True)

# ---------------------------------------------------------------- power
# M8 above the macros of the die as in the strips: 0.48 um wide, one every 2.16 um, VDD and VSS in turns; the strips bring their own.
W8, P8 = 0.48, 4.32
via7 = ly.create_cell("v7_m7_m8")                                           # as high as the strap of M8 is wide: rule V7.M8.AUX.2
for i in range(4): box(via7, V7, -0.1315 + 0.077 * i, -W8 / 2, -0.0995 + 0.077 * i, W8 / 2)


def straps(part, name):                                                     # power cell on top of a macro, as large as it
    c = ly.create_cell(name)
    n = int((part.height - 2.16) / P8)
    for k, net in enumerate(("VDD", "VSS")):
        y = 1.62 + 2.16 * k
        for i in range(n): box(c, M8, 0, y + P8 * i - W8 / 2, part.width, y + P8 * i + W8 / 2)
        for l, x0, y0, x1, y1 in (part.power[net] if part.power else []):
            if l == "M7" and y1 - y0 > part.height / 2: array(via7, (x0 + x1) / 2, y, 1, P8, 1, n, c)
    return c, n


grid = {}
for part, name in ((aon, "aon"), (bands[0], "band0"), (bands[1], "band1"), (step, "pins")): grid[part.name] = straps(part, f"power_{name}")
for kind, cell, name, x, y, w, h, mir in places:
    if cell in grid: put(grid[cell][0], x, y, mir, w)

# M9 over the whole width, vertical, 2 um wide and 1 um apart (the largest width and the distance it asks for)
W9, P9, Y9 = 2.0, 6.0, (-7940.0, geo.PHY_Y - 1.0)
N9 = 1786
x9 = [[round((k - N9 / 2) * P9 + 1.5 + 3 * v, 3) for k in range(N9)] for v in (0, 1)]
for v in (0, 1):
    for x in x9[v]: box(die, M9, x - W9 / 2, Y9[0], x + W9 / 2, Y9[1])
via8 = ly.create_cell("v8_m8_m9")
for i in range(20):
    for j in range(3): box(via8, V8, -0.9415 + 0.097 * i, -0.237 + 0.177 * j, -0.9015 + 0.097 * i, -0.117 + 0.177 * j)
cuts8 = 0
for kind, cell, name, x, y, w, h, mir in places:
    if cell == strip.name:
        ys = [sorted((r[2] + r[4]) / 2 for r in strip.power[n] if r[0] == "M8") for n in ("VDD", "VSS")]
        ends = min(r[1] for r in strip.power["VDD"]), max(r[3] for r in strip.power["VDD"])
    elif cell in grid: ys = [[1.62 + 2.16 * v + P8 * i for i in range(grid[cell][1])] for v in (0, 1)]; ends = 0, w
    else: continue
    for v in (0, 1):
        xs = [a for a in x9[v] if x + ends[0] + 1 <= a <= x + ends[1] - 1]
        assert all(abs(b - a - P8) < 0.001 for a, b in zip(ys[v], ys[v][1:])), "straps of the strip are not regular"
        array(via8, xs[0], y + ys[v][0], P9, P8, len(xs), len(ys[v])); cuts8 += len(xs) * len(ys[v])

# thick metal (layer Pad of the kit): bars between the rows of bumps, VDD and VSS in turns, and a short piece from every bump of the two
# rails to its bar. So the current goes sideways in thick metal, not in M8.
bumps = json.loads((geo.LAY / "die/bumps.json").read_text())
BAR, WIDE, X_WIDE, Y0 = 23.0, 50.0, 4710.0, -7150.0                          # 3.25 um to the pads of other rails (radius 13); outside the last bumps there is room
bars = [[Y0 + 27.5 + 55 * k for k in range(-1, 235) if k % 2 == v] for v in (0, 1)]
via9 = ly.create_cell("v9_m9_pad")
for i in range(10):
    for j in range(12): box(via9, V9, -0.93 + 0.2 * i, -8.9 + 1.5 * j, -0.89 + 0.2 * i, -8.78 + 1.5 * j)
stub = [ly.create_cell(f"pad_stub_{v}") for v in (0, 1)]
box(stub[0], PAD, -10, -19, 10, 0); box(stub[1], PAD, -10, 0, 10, 19)      # down, up
BX = 5250.0
for v in (0, 1):
    for y in bars[v]:
        box(die, PAD, -X_WIDE, y - BAR / 2, X_WIDE, y + BAR / 2)
        for s in (-1, 1): box(die, PAD, min(s * X_WIDE, s * BX), y - WIDE / 2, max(s * X_WIDE, s * BX), y + WIDE / 2)
    xs = [a for a in x9[v] if abs(a) < BX - 2]
    array(via9, xs[0], bars[v][0], P9, 110, len(xs), len(bars[v]))
count, low = {}, {}
for rail, x, y in bumps:
    put(bump[rail], x, y); count[rail] = count.get(rail, 0) + 1
    if rail in (VDD_RAIL, "VSS"):
        r = round((y - Y0) / 55); want = 0 if rail == VDD_RAIL else 1
        put(stub[1 if r % 2 == want else 0], x, y)
    # rails that only pass through the base die: a vertical connection right above the bump, where no logic is in the way
    if rail in ("VCC", "VCCQ", "VPPH", "VPPL", "VSS") and y < FIELD_Y - 20:
        put(vert[1], x, y); low[rail] = low.get(rail, 0) + 1

# ---------------------------------------------------------------- edge of the die: three closed rings in M8 and M9 (assumption)
dx, dy = geo.DIE_W / 2, geo.DIE_H / 2
box(die, EDGE, -dx, -dy, dx, dy)
cut = ly.create_cell("v8_ring"); box(cut, V8, -0.02, -0.02, 0.02, 0.02)
for k in range(3):
    d = 10 + 4 * k
    ring = db.DPolygon(db.DBox(-dx + d, -dy + d, dx - d, dy - d)); ring.insert_hole(db.DBox(-dx + d + 2, -dy + d + 2, dx - d - 2, dy - d - 2))
    for l in (M8, M9): die.shapes(L(l)).insert(ring)
    for e in (-1, 1):
        array(cut, -dx + d + 1, e * (dy - d - 1), 0.5, 1, int((2 * dx - 2 * d - 2) / 0.5), 1)
        array(cut, e * (dx - d - 1), -dy + d + 1.5, 1, 0.5, 1, int((2 * dy - 2 * d - 3) / 0.5))

# ---------------------------------------------------------------- results
OUT.mkdir(exist_ok=True)
area = {}
for kind, *_, w, h, mir in places: area[kind] = round(area.get(kind, 0) + w * h / 1e6, 4)
rows = 8 * geo.BAND_W + geo.AON_W                                           # width of the block of channels
json.dump(dict(die=[geo.DIE_W, geo.DIE_H], places=places, area_mm2=area, runs={p.name: p.run for p in macros}, inside=inside.what, stages={p.name: stage(parts.RUN.get(p.name)) for p in macros},
               bumps=dict(rails=count, ucie=16 * nu, global_=len(GLOBAL)), supply_vertical_lower_half=low,
               vertical=dict(per_channel=VN[0] * VN[1], pitch_um=VP, signals=704, area_mm2=round(16 * W * FIELD_H / 1e6, 2)),
               power=dict(m8=[W8, P8], m9=[W9, P9], bar=[BAR, 110], vdd_rail=VDD_RAIL, crossings_m8_m9=cuts8),
               pins={"phy": phy["pins"], "field": field["pins"], "gpio": gpio["pins"], "analog": analog["pins"]}), open(OUT / "die.json", "w"))
for c in ly.top_cells():                                                    # the via between M7 and M8, when no part has a layout yet
    if c.cell_index() != die.cell_index(): c.delete()
o = db.SaveLayoutOptions(); o.gzip = True if hasattr(o, "gzip") else None
ly.write(str(OUT / "hbf_base_die.gds.gz"))
print("with layout:", ", ".join(p.name for p in macros if p.run) or "none")
print("area in mm2:", area, "of", geo.DIE_W * geo.DIE_H / 1e6)
print("cells", ly.cells(), "file", round((OUT / "hbf_base_die.gds.gz").stat().st_size / 1e6, 1), "MB")
