#!/usr/bin/env python3
"""Pictures of the die at several scales from out/hbf_base_die.gds.gz: c.sh picture.py [name ...] -> out/<name>.png"""
import json
import sys
import klayout.db as db
import klayout.lay as lay
import geo

OUT = geo.LAY / "die/out"
D = json.loads((OUT / "die.json").read_text())
METAL = {20: 0x86B6EF, 30: 0x2A78D6, 40: 0x1BAF7A, 50: 0xEDA100, 60: 0xE34948, 70: 0x4A3AA7, 80: 0x0E8A8A, 90: 0xB0307A, 96: 0xA8A29A}
RAIL = [0xC93535, 0x3E9A3E, 0x2B2BE0, 0xD9902B, 0x8A33C6, 0x35B4C0, 0xE0408F, 0x8A5A2B, 0x6B5B55, 0x111111]
C = geo.GROUP_X[1]                                              # middle of the second group from the left
W = geo.STRIP_W
# name: (x0, y0, x1, y1), pixels in x, metals, other layers
SMALL = [20, 30, 40, 50, 60, 70]
VIEW = {
    "die": ((-5600, -8100, 5600, 8100), 1680, [], "frames vertical bumps"),
    "die_now": ((-5600, -8100, 5600, 8100), 1680, [50, 60, 70], "frames vertical bumps"),
    "strip_now": ((geo.strip_x(2)[0] - 10, geo.PINS_TOP - 90, geo.strip_x(2)[0] + W + 10, geo.PHY_Y + 60), 640, [40, 50, 60, 70], "frames edges"),
    "group": ((C - 1330, 3300, C + 1330, 7200), 1800, [40, 50, 60, 70, 80], "frames bumps"),
    "joint": ((C - 40, geo.STRIP_TOP - 30, C + 60, geo.PHY_Y - geo.BAND_H + 30), 1800, SMALL, "edges"),
    "jog": ((C + 100, geo.STRIP_TOP - 1.0, C + 116, geo.STRIP_TOP + geo.JOG + 1.0), 1800, [30, 40, 50], "edges"),
    "chain": ((C - 340, geo.FIELD_TOP - 120, C + 340, geo.PINS_TOP + 60), 1200, [40, 50, 60, 70], "frames edges vertical"),
    "power": ((C - 200, 4600, C + 200, 4900), 1800, [80, 90, 96], "bumps"),
    "corner": ((-geo.DIE_W / 2 - 5, -geo.DIE_H / 2 - 5, -geo.DIE_W / 2 + 45, -geo.DIE_H / 2 + 45), 900, [80, 90], "edges"),
}


def picture(v, name):
    (x0, y0, x1, y1), px, metals, extra = VIEW[name]
    v.clear_layers()

    def add(layer, dt, colour, dither=0, width=0, frame=None):
        p = lay.LayerProperties(); p.source_layer, p.source_datatype = layer, dt
        p.fill_color = colour; p.frame_color = colour if frame is None else frame; p.dither_pattern = dither; p.width = width
        v.insert_layer(v.end_layers(), p)
    if "frames" in extra: add(240, 0, 0xEFE6E2, 0, 1, 0x9A8A84); add(240, 2, 0xC9DDE4, 0, 1, 0x4A6A74); add(240, 3, 0xDCCB9A, 0, 1, 0x8A7434)
    if "vertical" in extra: add(241, 0, 0x7A5A8F); add(241, 1, 0xB79AC9)
    for m in metals: add(m, 0, METAL[m], 0 if m < 80 else 5)
    if "bumps" in extra:
        for k, c in enumerate(RAIL): add(242, k, c, 0 if name == "power" else 5)
    if "edges" in extra or name in ("die", "die_now"): add(235, 0, 0x1A1817, 1, 1)
    h = round(px * (y1 - y0) / (x1 - x0))
    f = str(OUT / f"{name}.png")
    v.save_image_with_options(f, px, h, 0, 2, 0, db.DBox(x0, y0, x1, y1), False)
    return f


v = lay.LayoutView()
for k, s in (("background-color", "#ffffff"), ("grid-visible", "false"), ("text-visible", "false")): v.set_config(k, s)
v.load_layout(str(OUT / "hbf_base_die.gds.gz"), False); v.max_hier()
for n in sys.argv[1:] or VIEW: print(picture(v, n))
