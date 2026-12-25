#!/usr/bin/env python3
"""Rule check of what build.py draws: windows of the die with every kind of joint, on the deck of the kit.   c.sh rules.py [name ...]

The whole die is too large for one run, but it is made of the same joints everywhere. Each window is cut out of the finished GDS, metals
only (M2 and up; the transistors of the macros have their own check), and counts 2 um inside its border: at the border wires are cut.
-> out/rules/<name>.gds, .json and markers <name>.lyrdb.gz for KLayout's marker browser; summary in out/rules.json
"""
import collections
import gzip
import json
import re
import subprocess
import sys
import klayout.db as db
import geo

OUT = geo.LAY / "die/out"; W = OUT / "rules"; W.mkdir(exist_ok=True)
G = geo.GROUP_X[2]                                                          # middle of the third group: between two bands
TOP, BAND, FT = geo.STRIP_TOP, geo.PHY_Y - geo.BAND_H, geo.FIELD_TOP
X_END, EX, EY = geo.MID + 4 * geo.BAND_W, geo.DIE_W / 2, geo.DIE_H / 2
WINDOW = {                                                                   # x0, y0, width, height
    "aon_band_strip": (geo.MID - 12, TOP - 6, 40, 24),                      # always-on part, band, wires above a strip, strip
    "band_band": (geo.MID + geo.BAND_W - 14, BAND - 12, 30, 40),            # two bands side by side, the gap between two strips
    "phy_band": (G + 4, geo.PHY_Y - 12, 30, 20),
    "strip_pins": (geo.MID + 2.16 + geo.PINS_W - 14, geo.PINS_TOP - 14, 30, 30),        # strip, wires below it, two halves of the chain
    "pins_pins": (geo.MID + 2.16 + geo.PINS_W - 14, geo.PINS_TOP - geo.PINS_H - 12, 30, 24),
    "pins_field": (geo.MID + 2.16 + geo.PINS_W - 14, FT - 12, 30, 24),
    "outer_end": (X_END - 12, BAND + 45, 24, 40),                           # ties of the bus at the outer end
    "straps": (geo.MID + 300, 4600, 40, 120),                               # M8, M9 and their vias, up to the thick metal
    "corner": (-EX - 1, -EY - 1, 45, 45),
}


def main():
    ly = db.Layout(); ly.read(str(OUT / "hbf_base_die.gds.gz")); top = ly.top_cell()
    drop = [i for i in ly.layer_indexes() if ly.get_info(i).layer < 19 or ly.get_info(i).layer in (88, 97, 98) or ly.get_info(i).layer > 98 and ly.get_info(i).layer != 235]
    for i in drop: ly.clear_layer(i)
    res = json.loads((OUT / "rules.json").read_text()) if (OUT / "rules.json").exists() else {}
    for n in sys.argv[1:] or WINDOW:
        x, y, w, h = WINDOW[n]; box = db.DBox(x, y, x + w, y + h)
        cut = db.Layout(); cut.dbu = ly.dbu
        for i in ly.layer_indexes(): cut.insert_layer_at(i, ly.get_info(i))
        c = cut.cell(ly.clip_into(top.cell_index(), cut, box)); c.name = f"cut_{n}"; c.flatten(True)
        pad = c.shapes(cut.layer(96, 0)); bars = db.Region(pad).rectilinear(); pad.clear(); pad.insert(bars)           # the engine knows no round bumps
        cut.write(str(W / f"{n}.gds"))
        p = subprocess.run([sys.executable, str(geo.LAY / "flow/drc_asap7.py"), str(W / f"{n}.gds"), str(W / f"{n}.json"), "1"], capture_output=True, text=True)
        if p.returncode: print(n, "did not run", p.stderr[-400:]); continue
        inner = collections.Counter(); edge = 0; places = []
        t = gzip.open(W / f"{n}.lyrdb.gz", "rt").read()
        for rule, pts in re.findall(r"<item><category>'([^']+)'</category>.*?<value>(.*?)</value>", t):
            q = [tuple(map(float, a)) for a in re.findall(r"(-?[\d.]+),(-?[\d.]+)", pts)]
            mx, my = sum(a for a, _ in q) / len(q), sum(b for _, b in q) / len(q)
            if x + 2 < mx < x + w - 2 and y + 2 < my < y + h - 2: inner[rule] += 1; places.append((rule, round(mx, 3), round(my, 3)))
            else: edge += 1
        res[n] = dict(box=[x, y, w, h], violations=sum(inner.values()), rules=dict(inner), places=places[:40], cut_wires=edge)
        print(f"{n:16s} {w:.0f} x {h:.0f} um   {sum(inner.values())} violations {dict(inner)}   (at the border, cut wires: {edge})", *places[:3], flush=True)
        (OUT / "rules.json").write_text(json.dumps(res, indent=1))


main()
