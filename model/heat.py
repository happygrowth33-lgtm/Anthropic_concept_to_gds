#!/usr/bin/env python3
"""How fast can an HBF stack be read for hours before the hottest place of its flash gets too warm?

    python3 model/heat.py                 all parts -> results/heat.json (about 10 seconds on one core; numpy only)
    python3 model/heat.py draws time      only these parts, the others stay as stored
    python3 model/heat.py --check         all parts again, compared with the stored file, and one case with a second method (about 10 seconds)

Everything here is calculated. Nobody has published heat measurements of a real HBF stack.

Method: finite volumes. The package is cut along x (depth of the HBF stack, from its far edge towards the compute die), along y (along the edge of the
compute die) and into its layers: interposer, base die, flash dies, and the copper of the cold plate that all chips share. Heat leaves only through the
liquid. A section (x and layers) is solved directly, the package (x, y and layers) with conjugate gradients. All equations are linear: the temperature is
a sum of maps, one for each kind of heat, and the rate follows from the place that reaches the limit first.
Second method: series() writes the same section, without the compute die beside it, as a sum of cosine waves. Both must give the same rate.

What the answer is: the middle of 400 random draws of all uncertain values, with the ends of 80 % of them. The case with every value at its middle lies
higher, because more values can turn out worse than better.

Units: mm, W, K, s, J. Resistance of an area: mm2 K/W. Conductance along a sheet: W/K. Numbers such as 2611.35524 are papers on arxiv.org. "OCP HBF" is
the OCP HBF architecture specification 0.7.0, "OCP coolant paper" is "30 C Coolant - A Durable Roadmap for the Future", rev 1.0.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "results/heat.json"

# ----------------------------------------------------------------------------- values, each with its source
W, D, H = 10.975, 16.0, 0.775          # OCP HBF, section 10.3: edge at the compute die, depth, height
FULL = 3.072                           # TB/s, OCP HBF, table 2
K_SI = 0.120                           # W/mmK: OCP coolant paper, section 6.1
PLATE = 25.0                           # 40,000 W/m2K (2611.35524)
TIM = 5.9                              # 50 um at 8.5 W/mK (2408.15024, section I)
BUMPS = 6.3                            # 10 um at 1.6 W/mK (2608.23977, table IX), base die to interposer
INTERPOSER = 0.100 * 0.110             # 110 um at 100 W/mK (2608.23977, table IX)
COPPER = 0.4 * 2.0                     # 2 mm of copper: assumed
BOND, FILM = 4.9, 5.0                  # between two flash dies: micro-bumps with underfill (3.6 to 6.3), layers of the die (assumed, no source)
DIE, BASE = 0.030, 0.100               # mm: flash die, base die
PHY_DEPTH, STRIP_DEPTH = 1.043, 2.488  # UCIe-A module at 45 um (2510.06513); channel strip of our floor plan
GROUPS = [(-4.720, -3.130), (-2.100, -0.520), (0.520, 2.090), (3.130, 4.700)]     # mm from the middle: the four groups of four modules in figure 37 of the
PHY_INSET = 0.83                       # specification, and their distance from the edge of the 16 mm outline; read from the picture, +-0.03 mm
HAUL = 0.018                           # pJ per bit and die on the way down: between 0.0021 (2612.32492) and 0.148 (2602.18568), geometric mean
CP = dict(si=1.61e-3, gap=1.9e-3, cu=3.45e-3)                                     # J/mm3K (2512.05823, table II)

# name: middle, friendly, unfriendly, unit, kind ("measured": on some other part, never on an HBF stack), source
VALUES = {
    "coolant": (35.0, 30.0, 40.0, "C", "assumed",
        "liquid at the place of the stack. The OCP paper '30 C Coolant - A Durable Roadmap for the Future' (rev 1.0) wants 30 C at the inlet of the servers and "
        "lets the liquid warm by about 10 K; 5 K of it are taken here"),
    "plate": (25.0, 10.0, 85.0, "mm2K/W", "modelled",
        "from the copper into the liquid: 40,000 W/m2K, better plate 100,000 (both 2611.35524, section IV). Figures 5 and 16 of the OCP coolant paper give "
        "about 70,000 for an HBM4 stack (8 % of some 65 K at 55 W). Unfriendly: 11,700, which the curve of 2608.11668 implies (see part curve); 2608.22787 "
        "gives about 11,000 (eqs. 7 and 10)"),
    "interface": (5.9, 5.0, 11.8, "mm2K/W", "modelled",
        "phase change material: 50 um at 8.5 W/mK (2408.15024, section I); 5.0: 20 um at 4 W/mK (2608.23977, table IX), 100 um at 20 W/mK (2607.09742, table "
        "III); unfriendly: twice as thick, assumed"),
    "silicon": (120.0, 130.0, 100.0, "W/mK", "measured",
        "OCP coolant paper, section 6.1; 130 in 2512.05823 (table II) and 2612.32492 (table I); 100 in 2607.09742 (table III)"),
    "die": (0.03, 0.03, 0.03, "mm", "assumed",
        "30 um as in 2503.04049; with 12.2 um between the dies the stack has the 0.775 mm of the specification"),
    "bond": (4.9, 3.6, 6.3, "mm2K/W", "modelled",
        "micro-bumps with underfill between two dies: 13 um at 3.6 W/mK (2609.24343) = 3.6; 10 um at 1.6 W/mK (2608.23977, table IX) = 6.3; mean as base"),
    "film": (5.0, 2.6, 8.2, "mm2K/W", "assumed",
        "word lines and wiring of one flash die, own estimate, no source gives it: 128 layers of 55 nm (assumed), half of it oxide at 1.36 W/mK (measured, "
        "2601.03106) = 2.6; 256 borders at 150 MW/m2K (measured, same paper) = 1.7; 2.5 um of wiring at 0.65 W/mK (measured, 2508.07740) = 3.9"),
    "base_die": (0.1, 0.1, 0.06, "mm", "assumed",
        "logic die of 2612.32492 (table I)"),
    "copper": (2.0, 4.0, 0.5, "mm", "assumed",
        "base of the cold plate: 0.3 mm in 2408.15024, 4 mm in 2608.22787"),
    "read energy": (8.0, 2.4, 20.0, "pJ per bit read", "measured",
        "2607.10186, which cites a measured flash prototype with hybrid bonds (another chip). Others: 3 (2512.03608), 6.8 (2609.39131, which also tries 10.2 and 13.6), 10.5 (2609.09800), "
        "20 (2612.02987 and 2608.25062, assumed), 30 (2608.11668, last point of a sweep; 2603.01175 names about 30 for today's flash). 2.4 is a what-if value. "
        "Drawn at random only in the last case of the draws; the rows for single changes show it"),
    "interposer": (0.110, 0.110, 0.110, "mm of silicon", "modelled", "110 um at 100 W/mK, bumps of 10 um at 1.6 W/mK (2608.23977, table IX); in the draws 0.045 to 0.165 mm"),
    "gap": (0.5, 0.1, 1.07, "mm between base die and compute die", "assumed", "the specification lets the UCIe link reach 2 mm; in figure 37 the PHY stands 0.83 mm inside the edge of the base die"),
}


def power(rest=1.0, per=1.0):
    """W at rest and W per TB/s of the base die: channels, PHY. Logic: our own layouts and estimates, 10.85 W at full rate, 36 % of it also at rest
    (results/ppa.json of 25 December, 16:00 UTC; with the 10.47 W that it has now, the speeds would rise by about 1 %). Memories: every bit goes in and out of the
    page buffer with its check bits, of the link's buffer and of its store for repeats, 0.10 pJ each time (2609.16161). Link: 0.3 pJ per raw bit for both ends,
    15 % of it at rest (2510.06513)."""
    logic, share, pj = 10.85, 0.36, 0.10
    uses = 2 * 576 / 512 + 2 + 256 / 192
    link = 0.30 / 2 * 256 / 192 * 8                                               # our end of the link, W per TB/s of data at 0.3 pJ per raw bit
    return dict(channels=(rest * logic * share, per * (logic * (1 - share) / FULL + 8 * uses * pj)),
                phy=(rest * 0.15 * 2 * link * FULL, per * 0.85 * link))


# ----------------------------------------------------------------------------- one stack as a ladder
def ladder(dies=16, layer=None, top=None, area=W * D):
    """Heat evenly over the die: K/W of the lowest flash die for the heat of all flash dies, and for heat of the base die."""
    die = DIE if dies == 16 else (H - BASE) / dies - 0.0122
    layer = die / K_SI + BOND + FILM if layer is None else layer
    top = die / K_SI + TIM + PLATE if top is None else top
    return (top + layer * (dies - 1) / 2) / area, (top + layer * (dies - 1)) / area


def rate(room, flash_kw, base_kw, pj, rest, per, dies=16):
    return (room - rest * base_kw) / (8 * (pj + HAUL * (dies + 1) / 2) * flash_kw + per * base_kw)


# ----------------------------------------------------------------------------- the network of a package
def edges(*parts):
    """Grid lines from pieces (end, number of cells); the first entry is the start."""
    out = [parts[0]]
    for end, n in parts[1:]:
        out += list(np.linspace(out[-1], end, n + 1)[1:])
    return np.array(out)


class Net:
    """Layers: 0 interposer, 1 base die (or the lowest slice of a compute die), 2 .. dies+1 flash dies (or slices), dies+2 copper of the cold plate."""

    def __init__(self, x, y, dies=16, plate=PLATE, copper=COPPER, layer=None, die=None, tim=TIM, bond=BOND, film=FILM, bumps=BUMPS, base=BASE, below=math.inf, interposer=INTERPOSER, k=K_SI):
        self.x, self.y, self.dies = np.asarray(x, float), np.asarray(y, float), dies
        self.dx, self.dy = np.diff(self.x), np.diff(self.y)
        self.cx, self.cy = (self.x[1:] + self.x[:-1]) / 2, (self.y[1:] + self.y[:-1]) / 2
        nx, ny, nz = len(self.dx), len(self.dy), dies + 3
        self.shape, self.tim = (nz, nx, ny), tim
        self.area = np.outer(self.dx, self.dy)
        slice_ = H / (dies + 1)
        self.sheet = np.full(self.shape, 0.8e-3 * slice_)                         # mould between the chips: 0.8 W/mK (assumed)
        self.up = np.full((nz - 1, nx, ny), slice_ / 0.8e-3)
        self.up[0] = bumps
        self.up[-1] = slice_ / 2 / 0.8e-3 + tim
        self.sheet[0], self.sheet[-1] = interposer, copper
        self.liquid, self.below = plate, below
        die = (DIE if dies == 16 else (H - base) / dies - 0.0122) if die is None else die
        self.stack_values = (k * base, k * die, die / k + bond + film if layer is None else layer, die / k + tim)
        self.k, self.slice = k, slice_
        self.heat = {}

    def where(self, r):
        """Share of every cell that lies in the rectangle x0, x1, y0, y1."""
        f = lambda e, a, b: np.clip(np.minimum(e[1:], b) - np.maximum(e[:-1], a), 0, None) / np.diff(e)
        return np.outer(f(self.x, r[0], r[1]), f(self.y, r[2], r[3]))

    def stack(self, r, flash=None):
        """An HBF stack (also used for HBM); flash: the rectangle that the flash dies cover if it is smaller than the base die."""
        m = self.where(r) > 0.5
        base, die, layer, top = self.stack_values
        self.sheet[1][m] = base
        if flash is not None:
            m = self.where(flash) > 0.5
        self.sheet[2:-1, m] = die
        self.up[1:-1, m] = layer
        self.up[-1][m] = top
        return m

    def solid(self, r):
        """A compute die, full height, circuits at the bottom."""
        m = self.where(r) > 0.5
        self.sheet[1:-1, m] = self.k * self.slice
        self.up[1:-1, m] = self.slice / self.k
        self.up[-1][m] = self.slice / 2 / self.k + self.tim

    def source(self, name, layers, rects):
        """1 W, evenly over the rectangles and layers."""
        w = sum(self.where(r) * self.area for r in rects)
        q = np.zeros(self.shape)
        for z in layers:
            q[z] += w / w.sum() / len(layers)
        self.heat[name] = q

    # ---- conductances
    def links(self):
        gz = self.area / self.up
        half = self.dx[None, :, None] / 2 / self.sheet
        gx = self.dy / (half[:, 1:] + half[:, :-1])
        half = self.dy[None, None, :] / 2 / self.sheet
        gy = self.dx[None, :, None] / (half[:, :, 1:] + half[:, :, :-1])
        return gx, gy, gz

    def diagonal(self, gx, gy, gz):
        d = np.zeros(self.shape)
        d[:-1] += gz
        d[1:] += gz
        d[:, 1:] += gx
        d[:, :-1] += gx
        d[:, :, 1:] += gy
        d[:, :, :-1] += gy
        d[-1] += self.area / self.liquid
        d[0] += self.area / self.below
        return d

    # ---- direct solution of a section (one cell along y): block elimination along x
    def section(self, extra=None):
        """K over the liquid for 1 W of each source. extra: heat capacity over time step, for implicit steps in time."""
        gx, gy, gz = self.links()
        nz, nx, _ = self.shape
        d = self.diagonal(gx, gy, gz)[:, :, 0]
        if extra is not None:
            d = d + extra[:, :, 0]
        q = np.stack([v[:, :, 0] for v in self.heat.values()], -1) if extra is None else self.rhs
        block = np.zeros((nx, nz, nz))
        i = np.arange(nz)
        block[:, i, i] = d.T
        block[:, i[:-1], i[1:]] = block[:, i[1:], i[:-1]] = -gz[:, :, 0].T
        inv, v = [], []
        for c in range(nx):
            m, b = block[c].copy(), q[:, c].copy()
            if c:
                g = gx[:, c - 1, 0]
                m -= g[:, None] * inv[-1] * g[None, :]
                b += g[:, None] * (inv[-1] @ v[-1])
            inv.append(np.linalg.inv(m))
            v.append(b)
        t = np.zeros((nz, nx, q.shape[-1]))
        t[:, -1] = inv[-1] @ v[-1]
        for c in range(nx - 2, -1, -1):
            t[:, c] = inv[c] @ (v[c] + gx[:, c, 0][:, None] * t[:, c + 1])
        return dict(zip(self.heat, np.moveaxis(t, -1, 0)[..., None])) if extra is None else t

    # ---- conjugate gradients for the package: every column of layers is solved exactly as preconditioner
    def package(self, tol=1e-5, most=2000):
        gx, gy, gz = self.links()
        d = self.diagonal(gx, gy, gz)
        nz = self.shape[0]

        def times(t):
            r = d * t
            r[:-1] -= gz * t[1:]
            r[1:] -= gz * t[:-1]
            r[:, :-1] -= gx * t[:, 1:]
            r[:, 1:] -= gx * t[:, :-1]
            r[:, :, :-1] -= gy * t[:, :, 1:]
            r[:, :, 1:] -= gy * t[:, :, :-1]
            return r
        c, e = np.zeros_like(gz), np.zeros(self.shape)                            # factors of the columns
        e[0] = d[0]
        for z in range(1, nz):
            c[z - 1] = gz[z - 1] / e[z - 1]
            e[z] = d[z] - gz[z - 1] * c[z - 1]

        def columns(r):
            s = r.copy()
            for z in range(1, nz):
                s[z] += c[z - 1] * s[z - 1]
            s[-1] /= e[-1]
            for z in range(nz - 2, -1, -1):
                s[z] = s[z] / e[z] + c[z] * s[z + 1]
            return s
        out, self.steps = {}, 0
        for name, q in self.heat.items():
            t = columns(q)
            r = q - times(t)
            z = columns(r)
            p, rz, goal = z.copy(), float((r * z).sum()), tol * np.linalg.norm(q)
            for n in range(most):
                a = times(p)
                step = rz / float((p * a).sum())
                t += step * p
                r -= step * a
                if np.linalg.norm(r) < goal:
                    break
                z = columns(r)
                rz, old = float((r * z).sum()), rz
                p = z + rz / old * p
            self.steps = max(self.steps, n)
            out[name] = t
        return out


# ----------------------------------------------------------------------------- one stack alone and one stack beside its compute die, as a section
def zones(plan, inset):
    phy = (D - inset - PHY_DEPTH, D - inset)                                      # x runs from the far edge (0) to the edge at the host (16)
    if plan == "drawn":
        return phy, (phy[0] - STRIP_DEPTH, phy[0])
    if plan == "spread":
        return phy, (0.0, D - 5.0)
    if plan == "even":
        return (0.0, D), (0.0, D)
    raise SystemExit(plan)


def section(plan="drawn", dies=16, inset=0.0, die=False, gap=0.5, fine=1, bridge=None, **kw):
    """Unit maps of a cut through the middle of the stack. die: with the compute die beside it, 26 mm deep, joined by the interposer and the cold plate.
    bridge: mm of silicon under the two PHYs and the gap only; elsewhere the interposer is wiring, about 6 um of copper (assumed)."""
    x = edges(0.0, (8, 8 * fine), (12, 8 * fine), (14, 8 * fine), (D, 16 * fine))
    if die:
        x = np.concatenate([x, edges(D, (D + gap, 2 * fine), (D + gap + 2, 10 * fine), (D + gap + 6, 8 * fine), (D + gap + 26, 10 * fine))[1:]])
    net = Net(x, [0.0, W], dies, **kw)
    flash = net.stack((0, D, 0, W))
    phy, strips = zones(plan, inset)
    if bridge is not None:
        net.sheet[0] = 0.0025
        net.sheet[0][(net.cx > phy[0] - 0.1) & (net.cx < D + gap + 1.25)] += 0.1 * bridge
    if plan == "spread":                                                          # the longer wires, evenly over their way: 7.4 W per TB/s, that is 0.10 pJ per bit and mm (2602.18568)
        net.source("wires", [1], [(0.0, phy[0], 0, W)])
    net.source("flash", range(2, dies + 2), [(0, D, 0, W)])
    net.source("channels", [1], [(*strips, 0, W)])
    net.source("phy", [1], [(*phy, 0, W)])
    if die:
        net.solid((D + gap, D + gap + 26, 0, W))
        net.source("die", [1], [(D + gap, D + gap + 26, 0, W)])
        net.source("die phy", [1], [(D + gap, D + gap + PHY_DEPTH, 0, W)])
    return net, net.section(), flash


def lasting(maps, flash, dies, room=50.0, pj=8.0, p=None, always=None, wires=0.0, link=None, spare=20.0):
    """TB/s at which the hottest place of a flash die settles `room` above the liquid, W then, and the kelvins there by origin.
    always: W of other parts that do not depend on the rate. The PHY of the compute die takes the same power as ours.
    spare: K that the base die may be hotter than this limit; its own is 105 C (OCP HBF, section 9.1)."""
    p = p or power()

    def sums(z):
        fixed = sum(maps[k][z] * w for k, w in (always or {}).items()) + maps["channels"][z] * p["channels"][0] + maps["phy"][z] * p["phy"][0]
        per = maps["flash"][z] * 8 * (pj + HAUL * (dies + 1) / 2) + maps["channels"][z] * p["channels"][1] + maps["phy"][z] * p["phy"][1]
        if "die phy" in maps:
            fixed, per = fixed + maps["die phy"][z] * p["phy"][0], per + maps["die phy"][z] * p["phy"][1]
        return (fixed, per + maps["wires"][z] * wires) if wires else (fixed, per)
    z = slice(2, dies + 2)
    fixed, per = sums(z)
    limit = np.where(flash, (room - fixed) / per, np.inf)
    at = np.unravel_index(limit.argmin(), limit.shape)
    below = sums(slice(1, 2))
    r = min(float(limit[at]), float(np.where(flash, (room + spare - below[0]) / below[1], np.inf).min()))
    capped = max(0.0, min(r, link or dies * 0.192))
    base = sum(v[0] + v[1] * capped for v in p.values()) + wires * capped
    t = (fixed + per * capped)
    origin = dict(flash=maps["flash"][z][at] * 8 * (pj + HAUL * (dies + 1) / 2) * capped, channels=maps["channels"][z][at] * (p["channels"][0] + p["channels"][1] * capped),
                  phy=maps["phy"][z][at] * (p["phy"][0] + p["phy"][1] * capped))
    return dict(tbs=round(capped, 3), without_link_limit=round(r, 3), watt_flash=round(8 * (pj + HAUL * (dies + 1) / 2) * capped, 1), watt_base=round(base, 1), flash_die=int(at[0]) + 1,
                kelvin={k: round(float(v), 1) for k, v in origin.items()}, mean_flash=round(float(t[np.broadcast_to(flash, t.shape)].mean()), 1), at=tuple(int(v) for v in at))


# ----------------------------------------------------------------------------- the package: a quarter of it, x and y are mirror planes
def halves(dies, spread):
    """Which of the four groups of modules an 8-high stack uses: all 16 modules, 2 of each group, or the modules 0 to 7 of figure 37 (one half)."""
    if dies == 16 or spread == "all":
        return GROUPS
    if spread == "half":
        return GROUPS[:2]
    return [((a + b) / 2 - (b - a) / 4, (a + b) / 2 + (b - a) / 4) for a, b in GROUPS]


def package(stacks=4, dies=16, inset=PHY_INSET, gap=0.5, groups="pairs", room=50.0, spare=20.0, pj=8.0, p=None, die_w=47.5, fp4_w=8.0, hbm_w=12.0, margin=0.0, fine=1, plan="drawn", detail=False, **kw):
    """TB/s per stack at which the hottest flash place settles `room` above the liquid. A quarter of the package: half a compute die (26 x 16.5 mm),
    one HBF stack at its 33 mm edge, two HBM stacks at its 26 mm edge, or (8 stacks) one HBM and one more HBF stack there.
    die_w, fp4_w: W of the half die, of these W in the expert strips next to an HBF stack; hbm_w: W of an HBM stack."""
    p = p or power()
    share = dies / 16                                                             # one channel per flash die: an 8-high stack has 8 channels
    p = {k: (v[0] * share, v[1]) for k, v in p.items()}
    e, top = D + gap, 16.5                                                        # x of the edge of the compute die, half its 33 mm
    far = top + gap
    y = edges(0.0, (0.1, 1), (0.1 + W, 44 * fine), (top, 5), (far, 2 * fine))
    x = edges(0.0, (8, 4), (12, 4), (14, 4 * fine), (D, 8 * fine), (e, 2 * fine))
    if stacks == 4:
        x = np.concatenate([x, edges(e, (e + 2, 4 * fine), (e + 10, 4), (e + 26, 6))[1:]])
        y = np.concatenate([y, edges(far, (far + 1, 2), (far + 13, 6))[1:]])
    else:
        x = np.concatenate([x, edges(e, (e + 0.5, 1), (e + 0.5 + W, 44 * fine), (e + 12.5, 2), (e + 23.5, 5), (e + 26, 2))[1:]])
        y = np.concatenate([y, edges(far, (far + 2, 8 * fine), (far + 4, 4 * fine), (far + 8, 4), (far + D, 4))[1:]])
    net = Net(x, y, dies, **kw)
    net.solid((e, e + 26, 0, top))
    phy, strips = zones(plan, inset)
    m = margin
    a = (0, D, 0.1, 0.1 + W)
    maps = [net.stack(a, (m, D - m, 0.1 + m, 0.1 + W - m))]
    mid = 0.1 + W / 2
    use = halves(dies, groups)
    span = lambda g: (g[0][0] - 0.43, g[-1][1] + 0.43) if groups != "even" else (-W / 2, W / 2)                   # strips: 16 of 0.644 mm = 10.3 mm wide
    heat = [([1], [(*phy, mid + u, mid + v) for u, v in use], "phy"), ([1], [(*strips, mid + span(use)[0], mid + span(use)[1])], "channels"),
            (range(2, dies + 2), [(m, D - m, 0.1 + m, 0.1 + W - m)], "flash"), ([1], [(e + 0.1, e + 0.1 + PHY_DEPTH, mid + u, mid + v) for u, v in use], "phy")]
    fp4 = [(e + 1.44, e + 9.6, 0.1, 0.1 + W)]
    hbm = [(e + 1.5, e + 12.5, far, far + 13), (e + 13.0, e + 24.0, far, far + 13)]
    if stacks == 8:
        c, mid = e + 0.5, e + 0.5 + W / 2
        maps.append(net.stack((c, c + W, far, far + D), (c + m, c + W - m, far + m, far + D - m)))
        turn = lambda q: (far + D - q[1], far + D - q[0])                         # depth is counted from the far edge, here the host is at y = far
        heat += [([1], [(mid + u, mid + v, *turn(phy)) for u, v in use], "phy"), ([1], [(mid + span(use)[0], mid + span(use)[1], *turn(strips))], "channels"),
                 (range(2, dies + 2), [(c + m, c + W - m, far + m, far + D - m)], "flash"), ([1], [(mid + u, mid + v, top - 0.1 - PHY_DEPTH, top - 0.1) for u, v in use], "phy")]
        fp4.append((c, c + W, top - 9.6, top - 1.44))
        hbm = [(e + 12.5, e + 23.5, far, far + 13)]
    for r in hbm:
        net.stack(r)
    cost = dict(p, flash=(0.0, 8 * (pj + HAUL * (dies + 1) / 2)))
    fixed, per = np.zeros(net.shape), np.zeros(net.shape)
    put = lambda layers, rects: (net.source("one", layers, rects), net.heat.pop("one"))[1]
    for layers, rects, kind in heat:
        q = put(layers, rects)
        fixed += q * cost[kind][0]
        per += q * cost[kind][1]
    for r in fp4:
        fixed += put([1], [r]) * fp4_w
    fixed += put([1], [(e, e + 26, 0, top)]) * (die_w - fp4_w * len(fp4))
    for r in hbm:
        fixed += put([1], [r]) * hbm_w * 0.4 + put(range(2, dies + 2), [r]) * hbm_w * 0.6
    net.heat = dict(fixed=fixed, per=per)
    t = net.package()
    out = []
    for f in maps:
        a, b = (t[k][2:dies + 2] for k in ("fixed", "per"))
        limit = np.where(f, (room - a) / b, np.inf)
        at = np.unravel_index(limit.argmin(), limit.shape)
        base = float(np.where(f, (room + spare - t["fixed"][1]) / t["per"][1], np.inf).min())
        out.append((min(float(limit[at]), base), int(at[0]) + 1, round(float(net.cx[at[1]]), 2), round(float(net.cy[at[2]]), 2)))
    r = min(v[0] for v in out)
    res = dict(tbs=round(r, 3), stacks=[dict(tbs_alone_at_limit=round(v[0], 3), flash_die=v[1], x=v[2], y=v[3]) for v in out], cells=int(np.prod(net.shape)), steps=net.steps)
    if detail:
        full = t["fixed"] + r * t["per"]
        q = net.area / net.liquid * full[-1]
        res.update(watt=round(float((fixed + r * per).sum()), 1), watt_into_liquid=round(float(q.sum()), 1), die_mean_k=round(float(full[1][net.where((e, e + 26, 0, top)) > 0.5].mean()), 1),
                   die_edge_k=round(float(full[1][net.where((e, e + 1.2, 0.1, 0.1 + W)) > 0.5].mean()), 1), flash_mean_k=round(float(full[2:dies + 2][:, maps[0]].mean()), 1),
                   base_die_max_k=round(float(full[1][maps[0]].max()), 1), flash_die_top_max_k=round(float(full[dies + 1][maps[0]].max()), 1))
    return res


# ----------------------------------------------------------------------------- what is asked of the models
HALF_DIE_W, FP4_W, HBM_REST_W = 47.5, 8.0, 12.0                                    # half a compute die while heat holds the flash back (190 W for both dies and 12 W per HBM
BUSY = dict(die_w=67.5, fp4_w=16.5, hbm_w=33.0)                                    # stack), of it in the expert strips; the same with 8 stacks. Own estimate
FRIENDLY = dict(plate=10.0, tim=5.0, bond=3.6, film=2.6, k=0.130)                  # ends of the ranges, sources in VALUES; middle values: the constants above
UNFRIENDLY = dict(plate=85.0, tim=11.8, bond=6.3, film=8.2, k=0.100)
SCALE = (5.0 / 8.09, 1.0, 14.38 / 8.09), (2.83 / 5.38, 1.0, 10.12 / 5.38)         # base-die heat per TB/s and at rest against the middle


def one(room=50.0, pj=8.0, p=None, dies=16, die=True, inset=PHY_INSET, plan="drawn", wires=7.4, spare=20.0, **kw):
    """TB/s of the stack from the section."""
    s = dies / 16
    p = {k: (v[0] * s, v[1]) for k, v in (p or power()).items()}
    net, m, f = section(plan, dies=dies, inset=inset if die else 0.0, die=die, **kw)
    return lasting(m, f, dies, room=room, pj=pj, p=p, spare=spare, always={"die": HALF_DIE_W * W / 16.5} if die else None, wires=wires if plan == "spread" else 0.0)


def series(plan="drawn", modes=600, points=1601):
    """The section without the compute die beside it once more, with cosine waves along x instead of cells: TB/s."""
    net = Net([0.0, D], [0.0, W])
    net.stack((0, D, 0, W))
    sheet, up = net.sheet[:, 0, 0], 1 / net.up[:, 0, 0]
    wave, i = np.arange(modes) * math.pi / D, np.arange(len(sheet))
    m = np.zeros((modes, len(sheet), len(sheet)))
    m[:, i, i] = np.outer(wave ** 2, sheet)
    m[:, i[:-1], i[:-1]] += up
    m[:, i[1:], i[1:]] += up
    m[:, i[:-1], i[1:]] -= up
    m[:, i[1:], i[:-1]] -= up
    m[:, -1, -1] += 1 / net.liquid
    x = np.linspace(0, D, points)

    def wide(a, b):                                                               # 1 W between the depths a and b, as cosine coefficients in W/mm2
        c = np.empty(modes)
        c[0], c[1:] = 1 / (W * D), 2 / (W * D) * (np.sin(wave[1:] * b) - np.sin(wave[1:] * a)) / (wave[1:] * (b - a))
        return c
    phy, strips = zones(plan, 0.0)
    maps = {}
    for name, layers, where in (("flash", range(2, 18), (0.0, D)), ("channels", [1], strips), ("phy", [1], phy)):
        q = np.zeros((modes, len(sheet)))
        for z in layers:
            q[:, z] = wide(*where) / len(layers)
        maps[name] = (np.linalg.solve(m, q[..., None])[..., 0].T @ np.cos(np.outer(wave, x)))[..., None]
    return lasting(maps, np.ones((points, 1), bool), 16)["without_link_limit"]


def part_two_methods():
    return {f"{plan}, no compute die": dict(cells=one(die=False, plan=plan)["without_link_limit"], cells_twice_as_fine=one(die=False, plan=plan, fine=2)["without_link_limit"],
                                            cosine_waves=round(series(plan), 3)) for plan in ("drawn", "even")}


def part_ladder():
    p, out = power(), {}
    rest, per = (sum(v[i] for v in p.values()) for i in (0, 1))
    out["base_die_w"] = dict(rest=round(rest, 2), per_tbs=round(per, 2), at_0_5=round(rest + per / 2, 1), at_3_072=round(rest + per * FULL, 1))
    for n in (16, 8):
        f, b = ladder(n)
        out[f"{n} dies, heat even"] = dict(kw_flash=round(f, 3), kw_base=round(b, 3), tbs=round(rate(50, f, b, 8.0, rest * n / 16, per, n), 3))
    return out


def part_curve():
    """The published stack (2608.11668, figure 12a): four points and one straight line give its fixed heat and its K/W."""
    watt = [round(8 * bw * (0.8 * e + 0.2 * 100) / 1e3, 1) for bw, e in ((283.5, 8), (267.3, 10), (207.9, 20), (170.1, 30))]
    slope, start = (85 - 27.9) / watt[0], 27.9                                    # 27.9 C at 0: read from the figure
    rest, per = 5.38, 8.09
    rebased = {}
    for r_base, note in ((slope, "base heat sees the same resistance"), (1.045, "layers of 2 mm2K/W, coolant 22 C"), (1.354, "layers of 9.4 mm2K/W, coolant 20 C")):
        rebased[note] = dict(coolant=round(start - 5.6 * r_base, 1), tbs_at_35=round(rate(50, slope, r_base, 8.0, rest, per), 2), tbs_at_35_base_fixed=round((50 - 5.6 * r_base) / slope / 64, 2))
    return dict(watt_above_fixed=watt, fixed_w=round(65.5 - watt[0], 1), kw=round(slope, 3), rebased=rebased, read_only_as_published=round(watt[0] / 64, 2))


def part_section():
    p, rows = power, {}
    layouts = dict(power(), channels=(power()["channels"][0], 10.85 * 0.64 / FULL + 5.70 / FULL))                # memories at the upper limit of our layouts
    cases = {"base: compute die beside it, gap 0.5 mm": {}, "no compute die, PHY at the edge": dict(die=False),
             "strips spread, no compute die": dict(die=False, plan="spread"), "strips spread": dict(plan="spread"), "strips spread, wires at 0.024 pJ/bit/mm": dict(plan="spread", wires=7.4 * 0.24),
             "base-die heat even": dict(plan="even"), "no silicon under the gap": dict(interposer=0.0003), "silicon bridge of 0.1 mm instead of an interposer": dict(bridge=0.1), "silicon bridge of 0.03 mm": dict(bridge=0.03), "gap 0.1 mm": dict(gap=0.1), "gap 1.07 mm": dict(gap=1.07),
             "a path down of 2,500 mm2K/W": dict(below=2500.0), "memories as in our layouts, 5.7 W": dict(p=layouts), "rest heat halved": dict(p=p(0.5)),
             "liquid 30 C": dict(room=55), "liquid 40 C": dict(room=45), "liquid 45 C": dict(room=40), "limit 95 C": dict(room=60, spare=10), "limit 105 C, also for the base die": dict(room=70, spare=0),
             "plate 10": dict(plate=10.0), "plate 85 (11,700 W/m2K)": dict(plate=85.5), "plate and interface of the coolant paper": dict(plate=13.5, tim=8.4),
             "film 2.6": dict(film=2.6), "film 8.2": dict(film=8.2), "film of 218 word lines, 8.9": dict(film=8.9), "bond 3.6": dict(bond=3.6), "bond 6.3": dict(bond=6.3), "copper-to-copper bonds": dict(bond=1.1, die_mm=0.040), "layer 61.8 (HBFSim)": dict(layer=61.8),
             "2.4 pJ/bit": dict(pj=2.4), "4 pJ/bit": dict(pj=4.0), "6.8 pJ/bit": dict(pj=6.8), "8 pJ per raw bit (576 for 512)": dict(pj=9.0), "10.2 pJ/bit": dict(pj=10.2), "20 pJ/bit": dict(pj=20.0),
             "all ends friendly": dict(FRIENDLY, room=55, p=p(SCALE[1][0], SCALE[0][0])), "all ends unfriendly": dict(UNFRIENDLY, room=45, p=p(SCALE[1][2], SCALE[0][2])),
             "4 dies": dict(dies=4), "8 dies": dict(dies=8), "8 dies, strips spread": dict(dies=8, plan="spread"), "8 dies, no compute die": dict(dies=8, die=False),
             "8 dies, limit 105 C": dict(dies=8, room=70, spare=0), "12 dies": dict(dies=12), "12 dies, strips spread": dict(dies=12, plan="spread")}
    for name, kw in cases.items():
        kw = dict(kw)
        if "die_mm" in kw:
            kw["layer"] = kw.pop("die_mm") / K_SI + kw.pop("bond") + FILM
        r = one(**kw)
        rows[name] = {k: r[k] for k in ("tbs", "watt_flash", "watt_base", "flash_die", "kelvin")} | ({"without_link_limit": r["without_link_limit"]} if r["tbs"] != r["without_link_limit"] else {})
    return rows


def part_cells():
    """How much of the flash is really hot, and the hours after which the hottest place must be written again: 24 h at 85 C (specification), 1.04 eV (2609.09800)."""
    p, out = power(), {}
    net, m, f = section("drawn", inset=PHY_INSET, die=True)
    for r in (0.6, 0.714, 0.9, 1.05):
        t = m["flash"] * 8 * (8 + HAUL * 8.5) * r + sum(m[k] * (p[k.split()[-1]][0] + p[k.split()[-1]][1] * r) for k in ("channels", "phy", "die phy")) + m["die"] * HALF_DIE_W * W / 16.5
        c = 35 + t[2:-1][:, f[:, 0], 0]
        w = np.broadcast_to(net.dx[f[:, 0]], c.shape) / D / 16
        out[f"{r} TB/s"] = dict(hottest_flash=round(float(c.max()), 1), base_die=round(35 + float(t[1][f].max()), 1), mean_flash=round(float((c * w).sum()), 1), share_over_85=round(float(w[c > 85].sum()), 3),
                                far_edge_of_the_hottest_die=round(float(c[0, 0]), 1), hours=round(24 * math.exp(1.04 / 8.617e-5 * (1 / (c.max() + 273.15) - 1 / 358.15)), 1))
    return out


def part_hbm():
    """The same layers as HBM: a 16-high stack of 143 mm2 with 55 W, PHY and half of the base-die heat at the edge, cooled as in the coolant paper. Rise over the liquid:
    65 K are planned there (95 C at 30 C)."""
    global D, W
    keep, out = (D, W), {}
    D, W = 13.0, 11.0
    for base in (0.3, 0.4):
        for watt in (200.0, 400.0):                                               # of the compute die, on the part beside the stack
            net, m, f = section("drawn", die=True, inset=0.5, plate=13.5, tim=8.4)
            t = m["flash"] * 55 * (1 - base) + (m["channels"] + m["phy"]) / 2 * 55 * base + m["die"] * watt
            out[f"{base:.0%} of the heat in the base die, compute die {watt:.0f} W"] = round(float(t[2:18][:, f[:, 0]].max()), 1)
    D, W = keep
    return out


def part_time():
    """ms until a flash place passes 85 C at full speed, implicit steps of 1 ms."""
    p, out = power(), {}
    for name, kw, dies, tbs, dt, start in (("16 dies, 3.072 TB/s, from the liquid temperature", {}, 16, FULL, 1e-3, None), ("the same without compute die", dict(die=False, inset=0.0), 16, FULL, 1e-3, None),
                                           ("16 dies, 3.072 TB/s, from rest", {}, 16, FULL, 1e-3, 0.0), ("8 dies, 1.536 TB/s, from rest", {}, 8, FULL / 2, 4e-3, 0.0)):
        net, _, f = section("drawn", dies=dies, **{"inset": PHY_INSET, "die": True, **kw})
        maps, s = net.heat, dies / 16

        def heat(r):
            q = maps["flash"] * 8 * (8 + HAUL * (dies + 1) / 2) * r + sum(maps[k] * (p[k.split()[-1]][0] * s + p[k.split()[-1]][1] * r) for k in maps if k in ("channels", "phy", "die phy"))
            return q + maps["die"] * HALF_DIE_W * W / 16.5 if "die" in maps else q
        cap = np.full(net.shape, net.slice * CP["si"])
        cap[0], cap[-1], cap[1][f] = 0.11 * CP["si"], 2.0 * CP["cu"], BASE * CP["si"]
        cap[2:-1][:, f] = net.stack_values[1] / net.k * CP["si"] + 0.0122 * CP["gap"]
        extra, now = cap * net.area / dt, np.zeros(net.shape[:2])
        if start is not None:
            net.heat = dict(a=heat(start))
            now = net.section()["a"][:, :, 0]
        q, t, last = heat(tbs)[:, :, 0], 0.0, 0.0
        while True:
            net.rhs = (extra[:, :, 0] * now + q)[..., None]
            now, t = net.section(extra=extra)[..., 0], t + dt
            top = float(now[2:-1][:, f[:, 0]].max())
            if top >= 50:
                break
            last = top
        out[name] = round(1e3 * (t - dt * (top - 50) / (top - last)), 1)
    return out


def part_package():
    """In three dimensions. With a grid twice as fine (fine=2) the first case gives 0.726 instead of 0.721 TB/s."""
    half = dict(die_w=HALF_DIE_W, fp4_w=FP4_W, hbm_w=HBM_REST_W)
    return {name: package(**{**half, **kw}) for name, kw in {
        "4 stacks of 16 dies": dict(detail=True), "gap 1.07 mm": dict(gap=1.07), "no silicon under the gap": dict(interposer=0.0003),
        "compute dies at full load, 118 W per half": dict(die_w=118.0, fp4_w=16.5, hbm_w=37.0), "flash dies 0.5 mm smaller on every side": dict(margin=0.5), "limit 105 C, also for the base die": dict(room=70.0, spare=0.0, detail=True)}.items()}


def part_eight():
    return {name: package(stacks=8, **{**BUSY, **kw}) for name, kw in {
        "8 stacks of 8 dies, two channels in each group": dict(dies=8, detail=True), "the same, channels 0 to 7 of figure 37": dict(dies=8, groups="half"), "8 stacks of 16 dies": dict(dies=16)}.items()}


def part_draws(n=400, seed=7):
    """All uncertain values at once: triangles in the logarithm between the ends above, the compute die, the gap and the size of the flash dies as well.
    Not the thickness of the base die, and the energy of a read only in the last case: the range that the documents name is for 8 pJ/bit."""
    global HAUL
    rng, out, keep = np.random.default_rng(seed), {}, HAUL
    tri = lambda a, m, b: math.exp(rng.triangular(math.log(a), math.log(m), math.log(b)))
    flat = lambda a, b: math.exp(rng.uniform(math.log(a), math.log(b)))
    for name, dies, die in (("16 dies", 16, True), ("8 dies", 8, True), ("16 dies, no compute die", 16, False), ("12 dies", 12, True),
                            ("16 dies, up to 105 C", 16, True), ("8 dies, up to 105 C", 8, True), ("16 dies, energy of a read drawn as well", 16, True)):
        got, hot, read = [], "105" in name, "energy" in name                      # new cases go to the end: the others keep their random numbers
        for _ in range(n):
            kw = {k: tri(FRIENDLY[k], m, UNFRIENDLY[k]) for k, m in dict(plate=PLATE, tim=TIM, bond=BOND, film=FILM).items()} | dict(k=rng.uniform(0.1, 0.13), copper=0.4 * flat(0.5, 4))
            m = rng.uniform(0, 0.5)                                               # mm that a flash die is smaller on every side: more K/W in the stack
            for k in ("tim", "bond", "film"):
                kw[k] *= W * D / (W - 2 * m) / (D - 2 * m)
            HAUL = flat(0.0021, 0.148)
            got.append(one(room=(70 if hot else 50) - rng.uniform(-5, 5), spare=0.0 if hot else 20.0, p=power(tri(*sorted(SCALE[1])), tri(*sorted(SCALE[0]))), dies=dies, die=die, inset=rng.uniform(0, PHY_INSET), gap=rng.uniform(0.1, 1.07),
                           interposer=tri(0.0045, 0.011, 0.0165), bumps=tri(3, BUMPS, 13), **kw, **(dict(pj=tri(2.4, 8.0, 20.0)) if read else {}))["without_link_limit"])
        got = np.maximum(got, 0)
        out[name] = {f"{q} %": round(float(np.percentile(got, q)), 2) for q in (10, 25, 50, 75, 90)} | dict(draws=n)
    HAUL = keep
    return out


def summary(d):
    """What other files read: TB/s per stack for hours, 10, 50 and 90 % of the draws; peak: what the link gives."""
    out = {}
    for name, dies, same_case in (("16 dies", 16, "base: compute die beside it, gap 0.5 mm"), ("12 dies", 12, "12 dies"), ("8 dies", 8, "8 dies"),
                                  ("16 dies, up to 105 C", 16, "limit 105 C, also for the base die"), ("8 dies, up to 105 C", 8, "8 dies, limit 105 C")):
        peak, row = round(0.192 * dies, 3), d["draws"][name]
        low, middle, high = (min(peak, row[q]) for q in ("10 %", "50 %", "90 %"))
        out[name] = dict(low=low, middle=middle, high=high, every_value_at_its_middle=d["section"][same_case]["tbs"], peak=peak)
    return out


CONDITIONS = dict(limit_c=85, liquid_c=35, pj_per_bit=8, reads="spread evenly over all channels and over time", base_die="as drawn", between_the_dies="silicon, gap 0.5 mm",
                  why_85_c="OCP HBF, table 33: data last 24 hours at 85 C with power on",
                  up_to_105_c="OCP HBF, section 9.1: junction up to 105 C. The hottest flash must then be written again about every 5 hours (part cells, 1.04 eV); a flash maker has to confirm this")


def differences(a, b, path=""):
    """Between two results; numbers may differ by 0.2 % or 0.002."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in sorted(a.keys() | b.keys()) for x in (differences(a[k], b[k], f"{path}/{k}") if k in a and k in b else [f"{path}/{k}: only on one side"])]
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == len(b):
        return [x for i, (u, v) in enumerate(zip(a, b)) for x in differences(u, v, f"{path}/{i}")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if abs(a - b) <= max(0.002, 0.002 * abs(a)) else [f"{path}: {a} against {b}"]
    return [] if a == b else [f"{path}: {a} against {b}"]


def beside(d):
    """What the file holds beside the parts: main() writes it, --check compares it."""
    lasting_tbs = summary(d)
    return dict(conditions=CONDITIONS, headline_tbs={k: round(v["middle"], 1) for k, v in lasting_tbs.items()}, lasting_tbs=lasting_tbs,
                values={k: dict(zip(("middle", "friendly", "unfriendly", "unit", "kind", "source"), v)) for k, v in VALUES.items()})


def main():
    args = sys.argv[1:]
    data = json.loads(FILE.read_text()) if FILE.exists() else {}
    parts = {k[5:]: f for k, f in globals().items() if k.startswith("part_")}
    if args == ["--check"]:
        new = {name: part() for name, part in parts.items()}
        new = json.loads(json.dumps(new | beside(new)))
        wrong = [x for name in new for x in differences(new[name], data.get(name, {}), name)]
        two = new["two_methods"]["drawn, no compute die"]
        if abs(two["cells"] - two["cosine_waves"]) > 0.01:
            wrong.append("the two methods differ")
        print("\n".join(wrong) or f"all {len(parts)} parts as stored; two methods for the same case: {two['cells']} and {two['cosine_waves']} TB/s")
        sys.exit(1 if wrong else 0)
    if set(args) - parts.keys():
        sys.exit(f"parts: {' '.join(parts)}")
    for name in parts:
        if name in args or not args or name not in data:
            t = time.time()
            data[name] = parts[name]()
            print(f"== {name} ({time.time() - t:.0f} s)", flush=True)
            for k, v in data[name].items():
                print(f"  {k:72s} {v}")
    more = beside(data)
    out = dict(about="TB/s that an HBF stack can be read with for hours. Calculated by model/heat.py with two methods; nobody has measured a real stack.",
               **{k: more[k] for k in ("conditions", "headline_tbs", "lasting_tbs")}, **{k: data[k] for k in parts}, values=more["values"])
    FILE.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(more["lasting_tbs"], indent=1))


if __name__ == "__main__":
    main()
