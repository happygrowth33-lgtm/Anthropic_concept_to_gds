#!/usr/bin/env python3
"""Names, sizes and a legend on the picture of the die: python3 label.py -> out/die_named.png (after c.sh picture.py die; needs PIL)"""
import ast
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

D = Path("lay/die"); OUT = D / "out"
die = json.loads((OUT / "die.json").read_text()); src = (D / "picture.py").read_text()
RAIL = ast.literal_eval(re.search(r"RAIL = (\[.*?\])", src)[1])
NAMES = ["VCCT 0.75 V: logic (assumption)", "VSS", "VCC", "VCCQ 1.2 V", "VPPH 12 V", "VPPL 5 V", "DA", "IEEE 1500", "UCIe", "global pins"]
KEYS = ["VCCT", "VSS", "VCC", "VCCQ", "VPPH", "VPPL", "DA", "IEEE"]
X0, Y0, X1, Y1 = ast.literal_eval(re.search(r'"die": \((\(.*?\))', src)[1])
pic = Image.open(OUT / "die.png").convert("RGB"); W, H = pic.size; k = W / (X1 - X0)
font = lambda s, b=False: ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if b else ''}.ttf", s)
im = Image.new("RGB", (W + 900, H), "white"); im.paste(pic, (0, 0)); g = ImageDraw.Draw(im)
px = lambda x, y: ((x - X0) * k, (Y1 - y) * k)


def name(x, y, s, size=20, bold=False, turn=False):                  # centred at a place of the die, on white
    f = font(size, bold); w, h = g.multiline_textbbox((0, 0), s, font=f)[2:]
    t = Image.new("RGBA", (w + 8, h + 6), (255, 255, 255, 225)); ImageDraw.Draw(t).multiline_text((4, 1), s, font=f, fill="#1a1817", align="center")
    if turn: t = t.rotate(90, expand=True)
    a, b = px(x, y); im.paste(t, (round(a - t.width / 2), round(b - t.height / 2)), t)


at = {p[2]: p for p in die["places"]}; mid = lambda n: (at[n][3] + at[n][5] / 2, at[n][4] + at[n][6] / 2)
for c in range(16): x, y = mid(f"phy[{c}]"); name(x, y, str(c), 24, True)
plan = json.loads((D.parent / "plan/channel.json").read_text())["blocks"]
s = at["strip[1]"]                                                   # the names of its blocks in one strip
for n, b in plan.items():
    x = b["x"] + b["width"] / 2; x = s[5] - x if s[7] else x
    turn = b["height"] > 2.2 * b["width"]; name(s[3] + x, s[4] + b["y"] + b["height"] / 2, n.removeprefix("hbf_"), 13, turn=turn)
name(*mid("gpio"), "pins of the stack\n(left out)", 15)
notes = [("phy[15]", 0.5, "UCIe-A x64 PHY, 388.8 x 1,043 um each: frame with its pins, circuit left out"),
         ("side[1].pair[3].u_band", 0.5, "hbf_die_band: 8 macros of 1,296 x 198.72 um, the wires from two PHYs to two strips"),
         ("strip[15]", 0.6, "strip of a channel, hbf_base_die_ch: 16 x 643.68 x 2,488.32 um"),
         ("pins[15].ch[1].step[1]", 0.0, "hbf_die_pins: 128 macros of 321.84 x 604.8 um, the registers on the way\nto the vertical connections"),
         ("field[15]", 0.5, f"vertical connections to the core dies, {die['vertical']['area_mm2']} mm2: {die['vertical']['per_channel']} places per channel at\n{die['vertical']['pitch_um']} um, half signals of 4 Gb/s, half supply (assumption); circuit left out")]
for n, f, t in notes:
    p = at[n]; a, b = px(p[3] + p[5], p[4] + p[6] * f); g.line([(a - 6, b), (W + 12, b)], fill="#1a1817", width=2); g.multiline_text((W + 20, b - 14), t, font=font(19), fill="#1a1817", spacing=6)
a, b = px(5250, -2600); g.multiline_text((W + 20, b), "free, no circuit: about 58 % of the die\n(bumps of the supplies and connections that only pass through)", font=font(19), fill="#1a1817", spacing=6)
g.text((W + 20, 30), "HBF base die, 10,975 x 16,000 um", font=font(30, True), fill="#1a1817")
g.text((W + 20, 74), "seen on the bumps, module hbf_base_die; numbers 0 to 15: channels", font=font(19), fill="#1a1817")
y = round(H * 0.80); g.text((W + 20, y), "Bumps (specification, figure 37)", font=font(21, True), fill="#1a1817"); y += 38
for i, n in enumerate(NAMES):
    c = die["bumps"]["rails"].get(KEYS[i]) if i < 8 else die["bumps"][("ucie", "global_")[i - 8]]
    g.ellipse([W + 24, y + 3, W + 40, y + 19], fill="#%06x" % RAIL[i]); g.text((W + 54, y - 1), f"{n}: {c:,}", font=font(19), fill="#1a1817"); y += 30
im.save(OUT / "die_named.png"); print(im.size)
