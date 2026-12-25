"""picture.py <box_*.txt> <picture.png> <caption>: hbf_link_dev at a stage of its layout, cells coloured by module."""
import re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
K, W, H, TOP = 3, 627.264, 293.76, 30               # pixels per um, outline, room for the caption
GROUPS = [("transmitter u_tx", r"u_tx", (214, 39, 40)), ("receiver, write data u_rx.u_w", r"u_rx\.u_w", (44, 140, 44)), ("receiver, requests u_rx.u_q", r"u_rx\.u_q", (255, 127, 14)),
          ("receiver, input u_rx", r"u_rx", (31, 119, 180)), ("control, credits u_ctl", r"u_ctl", (20, 20, 20)), ("clock buffers", r"clk", (188, 189, 34)),
          ("hold buffers", r"hold", (23, 190, 207)), ("other logic", r"", (190, 170, 160))]
rows = [l.rsplit(" ", 5) for l in open(sys.argv[1])]; w, h = int(W * K), int(H * K); im = Image.new("RGB", (w, h + TOP + 26), "white"); d = ImageDraw.Draw(im)
box = lambda r: [float(r[2]) * K, TOP + h - (float(r[3]) + float(r[5])) * K, (float(r[2]) + float(r[4])) * K, TOP + h - float(r[3]) * K]
count = {g[0]: 0 for g in GROUPS}; ram = 0
for r in rows:
    r[0] = r[0].replace("\\", ""); kind, name = r[0].split(" ", 1)
    if kind == "P": x, y = float(r[2]) * K, TOP + h - float(r[3]) * K; d.rectangle([x - 1, y - 2, x + 1, y + 2], fill=(148, 103, 189)); continue
    if r[1].startswith("ram2p"): d.rectangle(box(r), fill=(222, 226, 232), outline=(90, 100, 120)); ram += 1; continue
    if re.match("TAP|FILL|DECAP", r[1]): continue
    g = next(g for g in GROUPS if re.match(g[1], name)); count[g[0]] += 1; b = box(r); d.rectangle([b[0], b[1], max(b[0], b[2] - 1), max(b[1], b[3] - 1)], fill=g[2])
d.rectangle([0, TOP, w - 1, TOP + h - 1], outline="black")
try: font = ImageFont.truetype("DejaVuSans.ttf", 15)
except OSError: font = ImageFont.load_default()
d.text((6, 6), sys.argv[3], fill="black", font=font); x = 6
for name, _, c in GROUPS:
    if not count[name]: continue
    t = f"{name}: {count[name]:,}"; d.rectangle([x, TOP + h + 8, x + 12, TOP + h + 20], fill=c); d.text((x + 16, TOP + h + 5), t, fill="black", font=font); x += 26 + int(d.textlength(t, font=font))
im.save(sys.argv[2], optimize=True); print(im.size, ram, "memories", count)
