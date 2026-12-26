#!/usr/bin/env python3
"""A third calculation of how fast an HBF stack can be read for hours, beside the two methods in model/heat.py. It shares no code with them and has another
grid, other values for most layers and other estimates for the memories and wires of the base die. The floor plan of the base die, the power of its logic,
the 0.3 pJ per bit of the link and the 8 pJ per bit read come from the same sources.

    python3 model/heat_3d.py            everything -> results/heat_3d.json (a minute or two on four cores; numpy only)
    python3 model/heat_3d.py --check    everything again and compared with the stored file, except the case with the fine grid and the random draws; the case
                                        with the inputs of model/heat.py also with results/heat.json (10 to 30 seconds)

Everything is calculated. Nobody has published heat measurements of a real HBF stack.

A quarter of the package with four HBF stacks, eight HBM4 stacks and two compute dies, in cells of 0.5 mm: one sheet each for the interposer, the base dies
and every flash die, two for the copper of the cold plate. Heat leaves only through the liquid above. All equations are linear: the temperature is a sum of
maps, one for each kind of heat, and the rate follows from the first cell that reaches its limit: 85, 95 or 105 C in the flash, 105 C in the base die.

Units: mm, W, K. Resistance of an area: mm2 K/W. Numbers such as 2611.35524 are papers on arxiv.org.
"""
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

FILE = Path(__file__).resolve().parent.parent / "results/heat_3d.json"
THEIR_FILE = FILE.with_name("heat.json")
K_SI, K_CU, K_MOULD = 0.120, 0.390, 0.0009      # W/mmK. Silicon: OCP paper "30 C Coolant - A Durable Roadmap for the Future", p. 27
HEIGHT, EDGE, DEPTH = 0.775, 11.0, 16.0         # mm of a stack: height, edge at the compute die, depth (OCP HBF 0.7.0: 10.975 x 16)
FULL = 3.072                                    # TB/s that the link allows with 16 dies
READ = 8.0                                      # pJ per bit read, measured on another flash chip (2607.10186)

# name: friendly, middle, unfriendly, where from. The draws take triangles between the ends, in the logarithm where marked with *
VALUES = {
    "layers": (10.0, 16.0, 36.0, "* mm2K/W from one flash die to the next, without its silicon: bond 8 (10 um at 1.25 W/mK, assumed; figure 16 of the OCP "
               "coolant paper implies a bond of about 12), wiring 3 (6 um at 2 W/mK; such layers have 1 to 3, 2610.26647), word lines 5 (10 um at 2 W/mK, own estimate). 10: bumps of 3.6 as in 2609.24343, word lines at 3 W/mK. "
               "36: assumed, between the 17 to 20 that the curve of 2608.11668 needs if its cold plate is as good as here (model/heat.py reads the same curve as a weak plate and layers of 2 to 9.4) "
               "and the 53 to 60 of the model in 2609.09800"),
    "interface": (5.0, 10.0, 20.0, "mm2K/W between top die and cold plate: 10 to 20 in the OAM base specification r2.0; 5: 20 um at 4 W/mK (2608.23977)"),
    "plate": (0.150, 0.080, 0.040, "* W/mm2K from the copper into the liquid: 40,000 to 100,000 W/m2K in 2611.35524, 150,000 assumed"),
    "inlet": (25.0, 35.0, 45.0, "C, liquid at the inlet (assumed)"),
    "warming": (2.4, 4.8, 7.2, "K that the liquid has gained at the stack: half of what 1.5 l/min for each kW allow (OCP coolant paper, p. 15); ends assumed"),
    "lines": (0.15, 0.05, 0.02, "share of the read heat in a strip of 1 mm in the middle of every flash die, where the vertical lines are (assumed)"),
    "base": (0.5, 1.0, 1.9, "* times the heat of the base die in the table of its parts (assumed)"),
    "compute": (300.0, 300.0, 600.0, "W of both compute dies together, spread evenly over them (assumed); drawn evenly"),
    "hbm": (37.0, 37.0, 60.0, "W of one HBM4 stack (assumed); drawn evenly"),
}
MIDDLE = {k: v[1] for k, v in VALUES.items()}

# The base die of a stack of 16 dies. part: W at rest, W for each TB/s, mm behind the edge at the compute die from and to, where from. Places: our floor plan
PARTS = {
    "PHY": (1.47, 1.50, 0.83, 1.87, "0.3 pJ per raw bit for both ends; each direction takes 15 % of its full power while it waits (2510.06513). 55 % of the direction of the reads and 45 % of the other one "
            "are here (assumed)"),
    "memories": (1.5, 2.40, 1.87, 4.36, "every bit written and read once at 0.15 pJ each, and leakage (assumed): 8.9 W at full rate, between the 5.7 W of our stand-ins (results/ppa.md) and the 13.7 W of model/heat.py"),
    "logic": (3.50, 2.27, 1.87, 4.36, "10.47 W at full rate with clocks, wires inside the channels and random data: our own layouts and estimates (results/ppa.md). A third of it at rest: 6 % for the decoders "
              "and 47 % for all else, as in the finished layouts (results/layout.json)"),
    "wires": (0.0, 1.50, 4.36, 7.50, "from the vertical lines to the channels: 3.1 mm at 0.06 pJ per bit and mm (assumed)"),
    "receivers of the vertical lines": (0.0, 1.20, 7.50, 8.50, "0.15 pJ per bit (assumed)"),
    "other": (2.0, 0.0, 0.0, DEPTH, "sensors, control, supply (assumed)"),
}
# The rest of the stack. y: mm from the middle of the package to the stack; base: mm of the base die; films: mm of a flash die that are not silicon;
# under: interposer of 100 um silicon in W/K, and its bumps with underfill (all assumed)
OWN = dict(parts=PARTS, y=2.5, base=0.060, films=0.026, under=(K_SI * 0.100, 26.0))
# The same for the inputs of model/heat.py, as of 25 December 2026: its function power(), its zones and its constants. The PHY of the compute die counts there, too.
# Not taken over: its cold plate without overhang and without resistance upwards in the copper, its four groups of PHYs, the strip of 8 W on its compute die, its HBM
# stacks and the 0.1 mm between stack and mirror plane. Together they change the speed by less than 2 %
THEIRS = dict(parts={"PHY": (1.475, 1.36, 0.83, 1.873, ""), "channels": (3.906, 6.727, 1.873, 4.361, ""), "PHY of the compute die": (1.475, 1.36, -1.643, -0.6, "")},
              y=0.0, base=0.100, films=0.0122, under=(0.011, 6.3))
THEIR_VALUES = dict(layers=9.9, interface=5.9, plate=0.040, inlet=35.0, warming=0.0, lines=0.0, compute=190.0, hbm=12.0)
THEIR_BASE = OWN | dict(parts={k: p for k, p in THEIRS["parts"].items() if p[2] >= 0})
EVEN = OWN | dict(parts={k: (*p[:2], 0.0, DEPTH, "") for k, p in PARTS.items()})


def maps(v, dies=16, cell=0.5, plan=OWN):
    """Kelvins in every cell of the base die and of the flash dies for: 1 W of reads, the base die at rest, the base die for each TB/s, 1 W of both compute dies, 1 W of every HBM stack."""
    parts, y, base = plan["parts"], plan["y"], plan["base"]
    nx, ny = round(51 / cell), round(38.5 / cell)                               # a quarter of the package (43 x 30.5 mm), the cold plate reaches 8 mm further
    cx, cy = np.meshgrid((np.arange(nx) + 0.5) * cell, (np.arange(ny) + 0.5) * cell, indexing="ij")
    box = lambda x0, x1, y0, y1: (cx > x0) & (cx < x1) & (cy > y0) & (cy < y1)
    near = 26.5                                                                 # x of the edge of the stack at the compute die
    package, compute, stack = box(0, 43, 0, 30.5), box(0, 26, 0, 16.5), box(near, near + DEPTH, y, y + EDGE)
    hbm = box(1, 12, 17, 30) | box(14, 25, 17, 30)
    mould = package & ~(compute | stack | hbm)
    pitch = (HEIGHT - base) / dies
    silicon = pitch - plan["films"]
    copper = 1.0                                                                # mm for each of its two sheets

    # sheets: 0 interposer, 1 base die, 2 .. dies+1 flash dies, dies+2 and dies+3 copper. along: W/K of a square of the sheet. up: mm2K/W to the next one
    along, up = np.zeros((dies + 4, nx, ny)), np.full((dies + 3, nx, ny), np.inf)
    along[0][package], up[0][package] = plan["under"]
    top = v["interface"] + copper / 2 / K_CU
    # an HBM stack: 12 dies of 0.030 mm silicon, 122.4 mm2K/W from its base die to the top, 30 % of its heat in the base die (all assumed)
    for where, lowest, die, layer, end in ((stack, K_SI * base, K_SI * silicon, v["layers"] + silicon / K_SI, silicon / K_SI), (compute, K_SI * pitch, K_SI * pitch, pitch / K_SI, pitch / 2 / K_SI),
                                           (hbm, K_SI * base, K_SI * 12 * 0.030 / dies, 122.4 / dies, 0.3), (mould, K_MOULD * base, K_MOULD * pitch, pitch / K_MOULD, pitch / 2 / K_MOULD)):
        along[1][where] = lowest
        along[2:dies + 2, where] = die
        up[1:dies + 1, where] = layer
        up[dies + 1][where] = end + top
    along[dies + 2:], up[dies + 2] = K_CU * copper, copper / K_CU

    mean = lambda a, b: np.where((a > 0) & (b > 0), 2 * a * b / np.maximum(a + b, 1e-30), 0)
    gx, gy, gz = mean(along[:, :-1], along[:, 1:]), mean(along[:, :, :-1], along[:, :, 1:]), cell**2 / up
    out = cell**2 / (1 / v["plate"] + copper / 2 / K_CU)                        # from the upper sheet of copper into the liquid
    main = np.zeros_like(along)
    main[:, :-1] += gx
    main[:, 1:] += gx
    main[:, :, :-1] += gy
    main[:, :, 1:] += gy
    main[:-1] += gz
    main[1:] += gz
    main[-1] += out
    main[main == 0] = 1                                                         # places without material

    def times(t):
        r = main * t
        r[:, :-1] -= gx * t[:, 1:]
        r[:, 1:] -= gx * t[:, :-1]
        r[:, :, :-1] -= gy * t[:, :, 1:]
        r[:, :, 1:] -= gy * t[:, :, :-1]
        r[:-1] -= gz * t[1:]
        r[1:] -= gz * t[:-1]
        return r

    pivot, factor = main.copy(), np.zeros_like(gz)
    for n in range(1, len(main)):
        factor[n - 1] = gz[n - 1] / pivot[n - 1]
        pivot[n] = main[n] - factor[n - 1] * gz[n - 1]

    def columns(r):
        """Every column of cells solved for itself."""
        t = r.copy()
        for n in range(1, len(t)):
            t[n] += factor[n - 1] * t[n - 1]
        t /= pivot
        for n in range(len(t) - 2, -1, -1):
            t[n] += factor[n] * t[n + 1]
        return t

    def solve(heat):
        """Conjugate gradients."""
        t, r = np.zeros_like(heat), heat.copy()
        z = columns(r)
        d, rz = z.copy(), (r * z).sum()
        for _ in range(4000):
            q = times(d)
            a = rz / (d * q).sum()
            t += a * d
            r -= a * q
            if np.sqrt((r * r).sum()) < 1e-7 * np.sqrt((heat * heat).sum()):
                break
            z = columns(r)
            rz, old = (r * z).sum(), rz
            d = z + rz / old * d
        assert abs((t[-1] * out).sum() / heat.sum() - 1) < 1e-5, "not all of the heat has reached the liquid"
        return t

    beside = (cy > y) & (cy < y + EDGE)                                         # share of every cell between two depths behind the edge at the compute die
    strip = lambda a, b: np.clip(np.minimum(cx - near + cell / 2, b) - np.maximum(cx - near - cell / 2, a), 0, None) / cell * beside
    flash, whole = range(2, dies + 2), stack * 1.0
    sources = dict(reads=[(1 - v["lines"], flash, whole), (v["lines"], flash, strip(7.5, 8.5))], rest=[(p[0], [1], strip(p[2], p[3])) for p in parts.values()],
                   rate=[(p[1], [1], strip(p[2], p[3])) for p in parts.values()], compute=[(1 / 4, [1], compute * 1.0)], hbm=[(2 * 0.3, [1], hbm * 1.0), (2 * 0.7, flash, hbm * 1.0)])
    each = {}
    for name, source in sources.items():
        heat = np.zeros_like(main)
        for watt, sheets, where in source:
            for n in sheets:
                heat[n] += watt / len(sheets) * where / where.sum()
        each[name] = solve(heat)[1:dies + 2, stack]
    return each | dict(depth=cx[stack] - near)


def lasting(m, v, limit=85.0, dies=16, read=READ, parts=PARTS):
    """TB/s at which the first cell settles at its limit, the watts of flash and base die then, and where that cell is. The limit is that of the flash; the base
    die may have 105 C (OCP HBF, section 9.1), so it decides only at 105 C. A stack of 8 dies has half the channels, so its base die takes half as much at rest and its link allows half the rate."""
    room = np.r_[105.0, np.full(dies, limit)][:, None] - v["inlet"] - v["warming"] - m["compute"] * v["compute"] - m["hbm"] * v["hbm"] - m["rest"] * v["base"] * dies / 16
    rate = room / (8 * read * m["reads"] + m["rate"] * v["base"])
    die, place = np.unravel_index(rate.argmin(), rate.shape)
    tbs = min(max(0.0, float(rate.min())), FULL * dies / 16)
    rest, per = (v["base"] * sum(p[n] for p in parts.values() if p[2] >= 0) for n in (0, 1))
    return dict(tbs=round(tbs, 3), flash_w=round(8 * read * tbs, 1), base_w=round(rest * dies / 16 + per * tbs, 1), hottest=f"{f'flash die {die}' if die else 'base die'}, {m['depth'][place]:.2f} mm behind the edge")


def case(change=None, dies=16, cell=0.5, read=READ, plan=OWN):
    v = MIDDLE | (change or {})
    m = maps(v, dies, cell, plan)
    return {f"{limit} C": lasting(m, v, limit, dies, read, plan["parts"]) for limit in (85, 95, 105)}


CASES = {
    "16 dies": {},
    "16 dies, cells of 0.25 mm": dict(cell=0.25),
    "16 dies, inputs of model/heat.py": dict(change=THEIR_VALUES, read=8.153, plan=THEIRS),
    "16 dies, liquid of 35 C at the stack, as in model/heat.py": dict(change=dict(warming=0.0)),
    "16 dies, that liquid and 9.9 mm2K/W from die to die, as in model/heat.py": dict(change=dict(warming=0.0, layers=9.9)),
    "16 dies, these two and the heat of the base die, as in model/heat.py": dict(change=dict(warming=0.0, layers=9.9), plan=THEIR_BASE),
    "16 dies, heat of the base die spread evenly over it": dict(plan=EVEN),
    "12 dies": dict(dies=12),
    "8 dies": dict(dies=8),
    "16 dies bonded copper to copper": dict(change=dict(layers=8.5)),
    "16 dies, cold plate of 300,000 W/m2K, interface of 2 mm2K/W": dict(change=dict(plate=0.300, interface=2.0)),
    "16 dies, 2.4 pJ per bit read": dict(read=2.4),
}


def drawn(count=72, seed=7):
    """Every value from its own triangle, spread evenly over the draws (Latin hypercube)."""
    rng = np.random.default_rng(seed)
    u = (np.argsort(rng.random((len(VALUES), count)), 1) + rng.random((len(VALUES), count))) / count
    def triangle(u, a, m, b):
        return np.where(u < (m - a) / (b - a), a + np.sqrt(u * (b - a) * (m - a)), b - np.sqrt((1 - u) * (b - a) * (b - m)))
    out = {}
    for row, (k, (one, middle, other, why)) in zip(u, VALUES.items()):
        a, b = sorted((one, other))
        out[k] = a + (b - a) * row if "drawn evenly" in why else np.exp(triangle(row, *np.log((a, middle, b)))) if why[0] == "*" else triangle(row, a, middle, b)
    return [{k: float(x[n]) for k, x in out.items()} for n in range(count)]


def one_draw(v):
    m = maps(v)
    return [lasting(m, v, limit)["tbs"] for limit in (85, 95, 105)]


def inputs():
    """What the file holds beside the cases and the draws."""
    return dict(values={k: dict(friendly=v[0], middle=v[1], unfriendly=v[2], source=v[3].lstrip("* ")) for k, v in VALUES.items()},
                base_die={k: dict(w_at_rest=p[0], w_per_tbs=p[1], mm_behind_the_edge=[p[2], p[3]], source=p[4]) for k, p in PARTS.items()})


def unlike(new, old, where=""):
    """Every place where two results differ by more than the rounding of another machine, 0.002 TB/s or 0.1 W."""
    if isinstance(new, dict) and isinstance(old, dict):
        return [line for k in [*new, *(k for k in old if k not in new)] for line in unlike(new.get(k), old.get(k), f"{where} / {k}")]
    if isinstance(new, float) and isinstance(old, float) and abs(new - old) < (0.0025 if where.endswith("tbs") else 0.15 if where.endswith("_w") else 0):
        return []
    return [] if new == old else [f"{where[3:]}: {new}, stored {old}"]


def check():
    """Everything but the fine grid and the draws against the stored file, the case with the inputs of model/heat.py against its results, too."""
    fine = {name for name, kw in CASES.items() if "cell" in kw}
    with Pool(4) as pool:
        new = {name: pool.apply_async(case, kwds=kw) for name, kw in CASES.items() if name not in fine}
        new = {name: job.get() for name, job in new.items()}
    old = json.loads(FILE.read_text())
    wrong = unlike(dict(cases=new, **inputs()), {k: v if k != "cases" else {n: r for n, r in v.items() if n not in fine} for k, v in old.items() if k not in ("about", "draws")})
    wrong += [f"{x} is missing" for x in fine - old["cases"].keys() | {"85 C", "95 C", "105 C"} - old.get("draws", {}).keys()]
    print("\n".join(wrong) or f"{len(new)} of {len(CASES)} cases and all inputs as stored; not calculated again: the case with the fine grid and the random draws")
    for limit, name in (("85 C", "4 stacks of 16 dies"), ("105 C", "limit 105 C, also for the base die")):
        ours, theirs = new["16 dies, inputs of model/heat.py"][limit]["tbs"], json.loads(THEIR_FILE.read_text())["package"][name]["tbs"]
        print(f"with the inputs of model/heat.py: {ours} TB/s at {limit}, there {theirs}")
        wrong += [name] * (abs(ours / theirs - 1) > 0.03)
    return bool(wrong)


def main():
    if sys.argv[1:] == ["--check"]:
        sys.exit(check())
    if sys.argv[1:]:
        sys.exit("the only option is --check")
    with Pool(4) as pool:
        cases = {name: pool.apply_async(case, kwds=kw) for name, kw in CASES.items()}
        draws = np.array(pool.map(one_draw, drawn(), chunksize=1))
        cases = {name: job.get() for name, job in cases.items()}
    out = dict(about="TB/s that an HBF stack can be read with for hours. Calculated by model/heat_3d.py, a third calculation with inputs of its own; nobody has measured a real stack.", cases=cases, draws={f"{limit} C": {f"{q} %": round(float(np.percentile(draws[:, n], q)), 2) for q in (10, 25, 50, 75, 90)} for n, limit in enumerate((85, 95, 105))} | {"draws": len(draws)}, **inputs())
    FILE.write_text(json.dumps(out, indent=1) + "\n")
    for name, r in cases.items():
        print(f"{name}: " + ", ".join(f"{k} {v['tbs']:.2f} TB/s ({v['flash_w']} + {v['base_w']} W)" for k, v in r.items()) + f"; {r['85 C']['hottest']}")
    print("draws, TB/s:", json.dumps(out["draws"]))


if __name__ == "__main__":
    main()
