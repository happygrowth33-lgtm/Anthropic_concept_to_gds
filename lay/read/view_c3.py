#!/usr/bin/env python3
"""view_c3.py <cells file of view.tcl> <picture.png>: hbf_rd_core behind its clock tree, whole block, with a legend (stage, numbers).
Macros grey with their names, memories light blue, registers red, clock cells and delay cells orange, repeaters blue, other gates green."""
import re, sys
from PIL import Image, ImageDraw
rows = [l.split() for l in open(sys.argv[1])]; W, H, k = 430.272, 1900.8, 1.0
k = 1850 / H; ox, oy, side = 20, 20, 560; im = Image.new("RGB", (int(W * k) + side + 2 * ox, int(H * k) + 2 * oy), "white"); d = ImageDraw.Draw(im)
box = lambda x, y, w, h: [ox + x * k, oy + (H - y - h) * k, ox + (x + w) * k, oy + (H - y) * k]
n = dict(reg=0, clk=0, rep=0, gate=0, ram=0, macro=0); names = {"hbf_ecc_dec": "decoder", "hbf_rd_dir": "directory", "hbf_rd_port": "port"}
big, small = [], []
for r in rows: (big if float(r[4]) > 10 else small).append(r)
d.rectangle(box(0, 0, W, H), outline="black")
for i, m, x, y, w, h in big:
    x, y, w, h = map(float, (x, y, w, h)); t = names.get(m); n["macro" if t else "ram"] += 1
    d.rectangle(box(x, y, w, h), outline="#555555", fill="#dddddd" if t else "#e3edf9")
    if t: b = box(x, y, w, h); d.text(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), t, fill="black", anchor="mm")
col = dict(reg="#cc2222", clk="#ee8800", rep="#3355cc", gate="#229944")
for i, m, x, y, w, h in small:
    x, y, w, h = map(float, (x, y, w, h))
    c = "reg" if m.startswith("DFF") else "clk" if re.match(r"(clkbuf|clkinv|delaybuf|cs_|cp_|hold)", i) or m.startswith(("HB", "ICG")) else "rep" if m.startswith("BUF") else "gate"
    n[c] += 1; b = box(x, y, w, h); d.rectangle([b[0], b[1], max(b[2], b[0] + 1), max(b[3], b[1] + 1)], fill=col[c])
x0 = ox + W * k + 30; y = oy
def line(t, c="black", s=22):
    global y
    d.text((x0, y), t, fill=c); y += s
for t in sys.stdin.read().splitlines(): line(t)
y += 10
for c, t in (("reg", "registers"), ("clk", "clock gates, clock buffers, delay cells"), ("rep", "buffers (repeaters)"), ("gate", "other gates")): d.rectangle([x0, y + 2, x0 + 12, y + 12], fill=col[c]); d.text((x0 + 20, y), f"{t}: {n[c]:,}", fill="black"); y += 22
line(f"macros: {n['macro']}, memories: {n['ram']}")
im.save(sys.argv[2], optimize=True); print(n, im.size)
