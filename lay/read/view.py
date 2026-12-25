#!/usr/bin/env python3
"""view.py <cells file of view.tcl> <picture.png> [y0 y1]: where the cells of a stage of hbf_rd_core stand (macros outlined).
Colours: registers red, repeaters (put in by the tools) grey-blue, the rest green. Printed: cells and area per band."""
import re, sys
from PIL import Image, ImageDraw
rows = [l.split() for l in open(sys.argv[1])]
W, H = 430.272, 1900.8; y0, y1 = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else (0, H)
k = min(1900 / (y1 - y0), 1500 / W); im = Image.new("RGB", (int(W * k) + 1, int((y1 - y0) * k) + 1), "white"); d = ImageDraw.Draw(im)
bands = {}
def box(x, y, w, h): return [x * k, (y1 - y - h) * k, (x + w) * k, (y1 - y) * k]
for n, m, x, y, w, h in rows:
    x, y, w, h = map(float, (x, y, w, h))
    if w > 10: d.rectangle(box(x, y, w, h), outline="#444444", fill="#eeeeee"); continue
for n, m, x, y, w, h in rows:
    x, y, w, h = map(float, (x, y, w, h))
    if w > 10: continue
    c = "#cc2222" if m.startswith("DFF") else "#7788bb" if re.match(r"(rebuffer|place|wire|max_|load_|split|clone|hold|clkbuf|tree|buf|output|input)", n) or m.startswith(("BUF", "HB")) else "#229944"
    if y0 <= y <= y1: d.rectangle(box(x, y, w, h), fill=c)
    b = next((t for t, lo, hi in (("below decoders", 0, 10.8), ("beside decoders", 10.8, 248.4), ("band F", 248.4, 265.68), ("field low", 265.68, 926.2), ("middle", 926.2, 934.9), ("field high", 934.9, 1595.4), ("beside dirs", 1595.4, 1684), ("band T", 1684, 1701.4), ("ports", 1701.4, 1787.8), ("top", 1787.8, 1901)) if lo <= y < hi), "?")
    q = bands.setdefault(b, [0, 0.0, 0]); q[0] += 1; q[1] += w * h; q[2] += m.startswith("DFF")
im.save(sys.argv[2])
for b, q in bands.items(): print(f"{b:16s} {q[0]:6d} cells {q[1]:8.0f} um2 {q[2]:6d} registers")
