#!/usr/bin/env python3
"""Bump map of the base die -> bumps.json: [[rail, x, y], ...] in um, origin in the middle of the die, seen from the bump side
(that is the side on which the metals lie, so this is the view of the GDS).

  bumps.py <figure 37 of the specification, 1139 x 791 pixels>

Measured from the figure: the stripes (x, colour along y), +-15 um. From table 36: lattice X 70, Y 110 um, every second column
shifted by 55 um; diameter 25 um. A stripe in the figure is as wide as three such columns. Assumed: the places of the global
signals of table 6 (the figure does not show them), see frames.py. The bumps of the UCIe modules belong to the PHY.
"""
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image

RAIL = {"VCCT": (219, 50, 54), "VCC": (30, 30, 240), "VSS": (98, 208, 66), "VCCQ": (232, 160, 60), "VPPH": (140, 48, 200), "VPPL": (110, 212, 218),
        "DA": (240, 60, 170), "IEEE": (150, 90, 40)}
X0, XS, Y0, YS = 117 + 6000 * 567 / 12000, 567 / 12000, 99.5 + 6000 * 541.5 / 12000, 541.5 / 12000      # pixel = X0 + x * XS, Y0 - y * YS

im = np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(float)
names, col = list(RAIL), np.array(list(RAIL.values()), float)
sat = im.max(axis=2) - im.min(axis=2)
rows = [int(round(Y0 - y * YS)) for y in range(-6900, 5600, 40)]
share = np.array([(sat[rows, i] > 70).mean() for i in range(im.shape[1])])
xs = (np.arange(im.shape[1]) - X0) / XS
# stripes: runs of columns that are coloured almost everywhere, centre weighted with the colour
stripes, run = [], []
for i in range(len(xs)):
    if share[i] > 0.45 and abs(xs[i]) < 4900: run.append(i)
    elif run:
        w = share[run]; stripes.append((float((xs[run] * w).sum() / w.sum()), len(run))); run = []
out, wide = [], []
for c, n in stripes:
    width = n / XS
    for m in ([c] if width < 190 else [c - width / 4, c + width / 4]):          # two stripes that touch
        wide.append(round(m, 1))
        for k in (-1, 0, 1):
            y = -7150 + (55 if k == 0 else 0)
            while y < 5750:
                j, i = int(round(Y0 - y * YS)), int(round(X0 + m * XS))
                p = im[j - 1:j + 2, i - 1:i + 2].reshape(-1, 3)
                if (p.max(axis=1) - p.min(axis=1) > 70).mean() > 0.6:
                    d = ((np.median(p, axis=0) - col) ** 2).sum(axis=1)
                    out.append([names[int(d.argmin())], round(m + 35 * k, 2), float(y)])
                y += 110
Path(__file__).with_name("bumps.json").write_text(json.dumps(out))
n = {r: sum(b[0] == r for b in out) for r in names}
print(len(wide), "stripes at", wide)
print(len(out), "bumps:", n)
