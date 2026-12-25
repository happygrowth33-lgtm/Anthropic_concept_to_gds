#!/usr/bin/env python3
"""Picture of a layout that is not finished yet, from boxes.txt of stage_picture.tcl.  stage_picture.py <run> <title> <out.png> [pixels per um]"""
import sys
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
W = Path(__file__).resolve().parents[1]; run, title, out = sys.argv[1:4]; k = float(sys.argv[4]) if len(sys.argv) > 4 else 4.0
COLOR = dict(memory="#c9d3df", logic="#2f6fb0", register="#e08a1e", repeater="#5aa469", hold="#8a5fb5", clock="#c8323c", pin="#111111")
NAME = dict(memory="memory", logic="logic cell", register="register", repeater="buffer (repeater)", hold="delay cell", clock="clock buffer or gate", pin="pin")
box = [(w[0], *map(int, w[1:])) for w in (l.split() for l in (W / "runs" / run / "boxes.txt").open())]
box = [b for b in box if b[0] != "pin" or max(b[3] - b[1], b[4] - b[2]) < 2000]                 # not the power pins: their box is the whole block
_, x0, y0, x1, y1 = next(b for b in box if b[0] == "die"); px = lambda v: v * k / 1000
top, w, h = 34 + 24 * 4, round(px(x1 - x0)), round(px(y1 - y0)); im = Image.new("RGB", (max(w, 760) + 40, h + top + 20), "white"); d = ImageDraw.Draw(im)
font = lambda s: ImageFont.load_default(s); d.text((20, 8), title, fill="black", font=font(19)); n = Counter(b[0] for b in box)
for i, c in enumerate(c for c in COLOR if n[c]):
    x, y = 20 + 260 * (i % 3), 40 + 24 * (i // 3); d.rectangle((x, y, x + 14, y + 14), fill=COLOR[c]); d.text((x + 20, y - 1), f"{n[c]:,} x {NAME[c]}", fill="black", font=font(15))
ox, oy = 20, top; d.rectangle((ox, oy, ox + w, oy + h), outline="black", width=2)
for c in COLOR:
    for b in box:
        if b[0] != c: continue
        r = (ox + px(b[1] - x0), oy + h - px(b[4] - y0), ox + px(b[3] - x0), oy + h - px(b[2] - y0))
        if c == "pin": r = (r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1)
        d.rectangle(r, fill=COLOR[c], outline="#5b6b7c" if c == "memory" else None)
im.save(out, optimize=True); print(out, im.size, Path(out).stat().st_size, dict(n))
