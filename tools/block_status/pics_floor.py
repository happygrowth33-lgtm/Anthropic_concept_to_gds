"""python pics_floor.py <clone>: the five floor plans of docs/img (made by tools/floorplan_check.py --write) for the page, with a small picture of each drawing without its list."""
import re, sys
from pathlib import Path
from PIL import Image
H = Path(__file__).resolve().parent; R = Path(sys.argv[1]) / "docs/img"
(H / "img/layouts/small").mkdir(parents=True, exist_ok=True)
for p in sorted(R.glob("floorplan_*.png")):
    (H / "img" / p.name).write_bytes(p.read_bytes()); im = Image.open(p).convert("RGB"); w, h = im.size
    # the drawing is the first thing below the legend with a frame of its own: rows whose dark or coloured part spans the same width over many rows
    px = im.resize((w // 4, h // 4)); W, Hh = px.size; data = px.load(); bg = data[1, 1]
    far = lambda a: abs(a[0] - bg[0]) + abs(a[1] - bg[1]) + abs(a[2] - bg[2]) > 24
    full = []
    for y in range(Hh):
        xs = [x for x in range(W) if far(data[x, y])]; full.append((xs[0], xs[-1]) if xs else None)
    best, y = (0, 0), 0
    while y < Hh:                                        # longest run of rows that begin at the same place: the frame of the drawing
        if not full[y]: y += 1; continue
        z = y
        while z + 1 < Hh and full[z + 1] and abs(full[z + 1][0] - full[y][0]) <= 1: z += 1
        if z - y > best[1] - best[0]: best = (y, z)
        y = z + 1
    a, b = best; x0 = min(full[y][0] for y in range(a, b + 1)); x1 = max(full[y][1] for y in range(a, b + 1)); m = 3
    box = (max(0, x0 - m) * 4, max(0, a - m) * 4, min(W, x1 + m) * 4, min(Hh, b + m) * 4); c = im.crop(box); c.thumbnail((520, 700)); c.save(H / "img/layouts/small" / (p.stem + ".webp"), quality=82); print(p.name, im.size, box, c.size)
