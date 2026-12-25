"""The macros of the die: size, pins and power stripes from the LEF of their run; until a run is finished, pins from the pin file."""
import json
from types import SimpleNamespace
import geo
from lef import pins as read_lef

FILE = geo.LAY / "die/runs.json"            # which run stands for which cell; a strip without a run is an outline
RUN = json.loads(FILE.read_text())
STRIP, AON, BAND0, BAND1, STEP = "hbf_base_die_ch", "hbf_die_aon", "hbf_die_band_0", "hbf_die_band_1", "hbf_die_pins"
SIZE = {STRIP: (geo.STRIP_W, geo.STRIP_H), AON: (geo.AON_W, geo.AON_H), BAND0: (geo.BAND_W, geo.BAND_H), BAND1: (geo.BAND_W, geo.BAND_H), STEP: (geo.PINS_W, geo.PINS_H)}


def plan(cell):
    """[(pin, layer, x, y)] as the pin file asks for it"""
    if cell == STRIP: return [(n, "M5", x, y) for e, y in zip(geo.planned_strip(), (geo.STRIP_H, 0)) for n, x in e.items()]
    f = {BAND0: "hbf_die_bandODD0", BAND1: "hbf_die_bandODD1"}.get(cell, cell)
    return [(n, l, float(x), float(y)) for n, l, x, y in map(str.split, (geo.LAY / f"flow/{f}.pins").read_text().splitlines())]


def load(cell):
    run, (w, h) = RUN.get(cell), SIZE[cell]
    block = cell.removesuffix("_0").removesuffix("_1")
    base = geo.LAY / f"runs/{run}/results/asap7/{block}/base"
    p = SimpleNamespace(name=cell, width=w, height=h, run=run, lef=base / f"{block}.lef", gds=base / "6_final.gds", lib=geo.LAY / f"runs/{run}/views", power=None)
    if run and p.lef.exists() and p.gds.exists():
        m = read_lef(p.lef)
        assert (m.width, m.height) == (w, h), (cell, m.width, m.height)
        p.pins, p.power = m.pins, m.power
    else:
        r = 0.012; p.run = None
        p.pins = {n: (l, *((0, y - r, 0.084, y + r) if x <= 0 else (w - 0.084, y - r, w, y + r) if x >= w else
                           (x - r, 0, x + r, 0.084) if y <= 0 else (x - r, h - 0.084, x + r, h))) for n, l, x, y in plan(cell)}
    # places of the pins on M5 at the lower and at the upper edge
    m5 = [(n, round((x0 + x1) / 2, 3), y0, y1) for n, (l, x0, y0, x1, y1) in p.pins.items() if l == "M5"]
    p.low, p.up = {n: x for n, x, a, b in m5 if a < 0.01}, {n: x for n, x, a, b in m5 if b > h - 0.01}
    return p
