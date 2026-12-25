#!/usr/bin/env python3
"""The die as far as it exists: whole die and one strip larger, with the stage of every part: python3 now.py -> out/hbf_base_die_now.png
(after c.sh build.py and c.sh picture.py die_now strip_now; needs PIL)"""
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "out"; D = json.loads((OUT / "die.json").read_text())
font = lambda s, b=False: ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if b else ''}.ttf", s)
INK, HEAD = "#1a1817", 150
die, strip = (Image.open(OUT / f"{n}.png").convert("RGB") for n in ("die_now", "strip_now"))
im = Image.new("RGB", (die.width + strip.width + 470, max(die.height, strip.height) + HEAD), "white"); g = ImageDraw.Draw(im)
im.paste(die, (0, HEAD)); XS = die.width + 30; im.paste(strip, (XS, HEAD))
at = {p[2]: p for p in D["places"]}


def name(x, y, s, size, turn=False):
    f = font(size, True); w, h = g.multiline_textbbox((0, 0), s, font=f)[2:]
    t = Image.new("RGBA", (w + 8, h + 6), (255, 255, 255, 235)); ImageDraw.Draw(t).multiline_text((4, 1), s, font=f, fill=INK, align="center")
    if turn: t = t.rotate(90, expand=True)
    im.paste(t, (round(x - t.width / 2), round(y - t.height / 2)), t)


k = die.width / 11200
for c in range(16):
    p = at[f"phy[{c}]"]; name((p[3] + p[5] / 2 + 5600) * k, HEAD + (8100 - p[4] - p[6] / 2) * k, str(c), 24)
s = at["strip[2]"]; ks = strip.width / (s[5] + 20); X0, Y1 = s[3] - 10, at["phy[2]"][4] + 60
where = lambda x, y: (XS + (x - X0) * ks, HEAD + (Y1 - y) * ks)
inner = {n: r for n, *r in D["inside"] if n.split("_")[-1] not in ("dec", "dir", "port")}
for n, (x, y, w, h, stage, run) in inner.items():
    turn = h > 2.2 * w; name(*where(s[3] + x + w / 2, s[4] + y + h / 2), f"{n}{chr(10) if h > 120 and not turn else ': '}{stage}", 15, turn)
b = at["side[0].pair[2].u_band"]; name(*where(s[3] + s[5] / 2, b[4] + b[6] / 2), "hbf_die_band", 15)
g.text((20, 18), "HBF base die, 10,975 x 16,000 um, as far as it exists", font=font(34, True), fill=INK)
g.text((20, 66), "hbf_base_die, 7 nm predictive kit ASAP7; " + sys.argv[1], font=font(20), fill=INK)
g.text((20, 98), "coloured wires: routed layouts (M4 to M7); blue areas: outline from the floor plan, not routed; 0 to 15: channels", font=font(20), fill=INK)
g.text((XS, 66), "Strip of channel 2, 643.68 x 2,488.32 um", font=font(21, True), fill=INK); g.text((XS, 98), "stage of every block", font=font(19), fill=INK)
x, y = XS + strip.width + 24, HEAD + 40


def para(title, lines):
    global y
    g.text((x, y), title, font=font(20, True), fill=INK); y += 32
    for l in lines: g.text((x, y), l, font=font(17), fill=INK); y += 25
    y += 22


para("Inside the strip", [f"{n}: {r[4]}" for n, r in inner.items()])
rest = {}
for n, *r in D["inside"]:
    if n not in inner: rest[n, r[4]] = rest.get((n, r[4]), 0) + 1
para("Macros inside hbf_rd_core", [f"{n[0]} x {c}: {n[1]}" for n, c in rest.items()] + ["memories: outlines (sand), models only"])
para("Macros of the die", [f"{n}: {st}" for n, st in D["stages"].items() if n != "hbf_base_die_ch"] + ["(drawn as outlines with their pins)", "strip as one layout: trial with clock tree"])
para("Drawn by script", ["wires between the parts, power grid", "M8, M9 and thick metal, bumps,", "seal ring; UCIe PHY and vertical", "connections: empty frames"])
para("Order of the stages", ["netlist > placed > clock tree >", "global routing > routed"])
im.save(OUT / "hbf_base_die_now.png", optimize=True); print(im.size, round((OUT / "hbf_base_die_now.png").stat().st_size / 1e6, 2), "MB")
