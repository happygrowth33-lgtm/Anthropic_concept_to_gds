"""Pictures of every layout in the state it has reached: python raster.py <folder of the dumps> <folder of the runs> <folder for the pictures> [block ...]

A dump (pics/dump.tcl, OpenROAD) holds every cell with its box and kind, every macro and every clock wire from driver to sink. Placed blocks are drawn from it;
of routed blocks the picture of their metal is taken. Stage and violations come from stages.json."""
import json, math, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None
H = Path(__file__).resolve().parent
OUT, RUNS, PICS = (Path(x) for x in sys.argv[1:4]) if __name__ == "__main__" else (None, None, None)
INK, INK2, MUTED, GRID, SURF, BAD, GOOD, WARN = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#ffffff", "#d03b3b", "#006300", "#8a5a00"
WIRE = "#c2307c"      # wires between the blocks of a joint
KIND = {"l": "#2a78d6", "r": "#eb6834", "b": "#1baf7a", "h": "#4a3aa7", "c": "#0b0b0b", "g": "#0b0b0b"}      # logic, registers, repeaters, repeaters against hold, clock
MACRO, MEDGE = "#eceae3", "#898781"
STAGES = ["placed", "clock tree", "global routing", "routing", "routed", "accepted"]
STEPS = {"floorplan": 0, "drawn": 4}      # stages beside the six steps: a floor plan alone, and a joint of blocks whose wires a script has drawn instead of the router


def font(size, bold=False):
    return ImageFont.truetype(f"/usr/share/fonts/opentype/inter/Inter-{'SemiBold' if bold else 'Regular'}.otf", size)


class Dump:
    """One database: box, cells, macros, clock wires, all in µm from the lower left corner."""
    def __init__(self, path):
        k, b, m, c, v = [], [], [], [], []
        for l in open(path):
            w = l.split()
            if not w: continue
            if w[0] == "die": u = float(w[1]); self.x0, self.y0, self.x1, self.y1 = (float(v) / u for v in w[2:6])
            elif w[0] == "M": m.append((*[float(v) / u for v in w[1:5]], w[5], w[6], w[7] if len(w) > 7 else ""))
            elif w[0] == "W": v.append([float(x) / u for x in w[1:]])
            elif w[0] == "C": c.append([float(v) / u for v in w[1:]])
            elif w[0] in KIND and len(w) == 5: k.append(w[0]); b.append([float(v) for v in w[1:]])
        self.kind = np.array(k); self.box = np.array(b, float).reshape(-1, 4) / u; self.macros, self.clock, self.wires = m, c, v; self.w, self.h = self.x1 - self.x0, self.y1 - self.y0


def cells(d, s, clock=True, inner=None):
    """The block at s pixels per µm, upper edge at the top. inner(module, w, h, s) gives the picture of a macro or None."""
    k = max(1, math.ceil(3.7 / s)); r = s * k; W, Hh = max(1, round(d.w * s)), max(1, round(d.h * s)); im = Image.new("RGB", (W * k, Hh * k), SURF); g = ImageDraw.Draw(im)
    X = lambda x: (x - d.x0) * r; Y = lambda y: (d.y1 - y) * r
    for x0, y0, x1, y1, *_ in d.macros: g.rectangle([X(x0), Y(y1), X(x1), Y(y0)], fill=MACRO, outline=MEDGE, width=max(1, k))
    for kind in "lbhrcg":
        q = d.box[d.kind == kind] if len(d.kind) else d.box
        col = KIND[kind]
        for x0, y0, x1, y1 in q: g.rectangle([X(x0), Y(y1), max(X(x0) + 1, X(x1) - 1), max(Y(y1) + 1, Y(y0) - 1)], fill=col)
    im = im.reduce(k) if k > 1 else im
    for x0, y0, x1, y1, m, o, _ in d.macros if inner else []:
        q = inner(m, x1 - x0, y1 - y0, s)
        if q is None: continue
        q = turn(q, o); x, y = round((x0 - d.x0) * s), round((d.y1 - y1) * s); im.paste(q, (x, y)); ImageDraw.Draw(im).rectangle([x, y, x + q.width - 1, y + q.height - 1], outline=INK2)
    if d.wires:
        a = Image.new("L", (W * 3, Hh * 3), 0); g = ImageDraw.Draw(a)
        for x0, y0, x1, y1 in d.wires: g.rectangle([(x0 - d.x0) * s * 3, (d.y1 - y1) * s * 3, (x1 - d.x0) * s * 3, (d.y1 - y0) * s * 3], fill=255)
        im.paste(Image.new("RGB", (W, Hh), WIRE), (0, 0), a.reduce(3).point(lambda v: min(255, v * 2)))
    if clock and d.clock:
        a = Image.new("L", (W * 2, Hh * 2), 0); g = ImageDraw.Draw(a)
        for c in d.clock:
            x, y = (c[0] - d.x0) * s * 2, (d.y1 - c[1]) * s * 2
            for i in range(2, len(c) - 1, 2): g.line([x, y, (c[i] - d.x0) * s * 2, (d.y1 - c[i + 1]) * s * 2], fill=60 if len(d.clock) > 400 else 130, width=1)
        im.paste(Image.new("RGB", (W, Hh), INK), (0, 0), a.reduce(2))
    return im


def metal(run, module, w, h, s):
    """Picture of the metal of a finished block, cut to the block and brought to s pixels per µm."""
    p = RUNS / run / f"{module}.png"
    if not p.exists(): return None
    try: im = Image.open(p).convert("RGB")
    except OSError: return None                                  # its picture was cut off: the cells are drawn in its place
    q = max(im.size) / max(w, h); a, b = min(im.width, round(w * q)), min(im.height, round(h * q)); x, y = (im.width - a) // 2, (im.height - b) // 2
    return im.crop((x, y, x + a, y + b)).resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)


class Book:
    """Picture of any block at any scale: metal if it is routed, else its cells with the blocks inside it."""
    def __init__(self, stages, out):
        self.s, self.out, self.dumps, self.done = {}, Path(out), {}, {}
        for o in stages: self.s.setdefault(o["module"], o)
        for o in stages:
            if o["key"] == "mac_tile_fp4_core": self.s["mac_tile_fp4_core"] = o

    def dump(self, key):
        p = self.out / f"{key}.txt"
        if key not in self.dumps: self.dumps[key] = Dump(p) if p.exists() else None
        return self.dumps[key]

    def __call__(self, module, w, h, s):
        o = self.s.get(module)
        if not o: return None
        if (module, s) not in self.done:
            im = metal(o["run"], o["module"], w, h, s) if o["stage"] in ("routed", "accepted") else None
            if im is None:
                d = self.dump(o["key"]); im = cells(d, s, inner=self) if d else None
            self.done[module, s] = im
        return self.done[module, s]


def turn(im, o):
    return {"R0": lambda i: i, "MX": lambda i: i.transpose(Image.FLIP_TOP_BOTTOM), "MY": lambda i: i.transpose(Image.FLIP_LEFT_RIGHT), "R180": lambda i: i.transpose(Image.ROTATE_180)}[o](im)


def track(g, x, y, stage, s=1.0, stopped=False):
    """Six fields: placed, clock tree, global routing, detailed routing, routed, accepted."""
    n = STAGES.index(stage) if stage in STAGES else STEPS.get(stage, 0) - 1; w, h, gap = 26 * s, 9 * s, 3 * s
    for i in range(6): g.rounded_rectangle([x + i * (w + gap), y, x + i * (w + gap) + w, y + h], radius=3 * s, fill=(GOOD if stage == "accepted" else "#2a78d6") if i <= n else GRID)
    return x + 6 * (w + gap)
