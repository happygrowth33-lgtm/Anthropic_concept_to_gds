#!/usr/bin/env python3
"""Architecture exploration: which package gets how close to the HBF roofline, and what stops it.

  python model/explore.py      sweep, results/explore.json, table of the Pareto points

Performance comes from m4_model.package(), which reproduces the RTL runs within 0.5 %.
This file adds what a package has to pay for it: HBF and HBM capacity, die edge, interposer,
power per token and heat. Every constant names its source; "assumed" marks our own choice.

  roofline of the package   total HBF read rate / bytes read per step x accepted tokens
  a design counts as built  when capacity and die edge hold; heat is reported apart, since
                            the only published thermal model is far below Speed Grade 3
"""
import json
from itertools import product
from pathlib import Path

import m4_model as m4

ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------ capacity
HBF_GB = 512 * 2**30 / 1e9               # OCP HBF 0.7.0: 512 GiB per stack
HBM_GB, HBM_TBS = 36.0, 2.4              # HBM4 12-high; 2.4 TB/s is Rubin's 19.2 over 8 stacks (2611.08299)
KV_GB = {114: 0.475, 294: 0.787}         # HBM per request at 114K and at the median 294K context (derived from 2612.09588)
SCAN_MB = 18 * 68 / 1e3                  # MB of index keys read per 1K tokens of context, request and step (2612.07395)

# ------------------------------------------------------------ die edge, interposer
DIE = (26.0, 33.0)                       # reticle, mm (2611.35524)
HBF_WH = (10.975, 16.0)                  # edge towards the die, depth (OCP HBF 0.7.0)
HBM_WH = (11.0, 13.0)                    # assumed outline, as in 2510.15893
IO_EDGE = 11.0                           # mm kept free on each short side for I/O (assumed)

# --------------------------------------------------------------------- energy
PJ_HBF = 8.0                             # pJ per bit read, stacked flash prototype (2607.10186); published range 6.1 to 20
PJ_UCIE = 0.3                            # pJ per bit, UCIe-A target at 32 GT/s (2510.06513)
PJ_HBM = 3.9                             # pJ per bit, HBM4 model, upper end of 3.4 to 3.9
HEAT_TBS = 0.94                          # TB/s per stack at 85 C and 8 pJ/bit, read only, derived from 2608.11668
ROWS = 16 * 2 * 32                       # FP4 rows per stack: 16 channels, two tiles, 32 rows


def layout(block, node):
    """Signed-off layout of one row: area in mm2, power busy and idle in W at 1 GHz."""
    for d in json.loads((ROOT / "results/layout.json").read_text()):
        if d["block"] == block and d["node"] == node and "power_busy_mw" in d:
            return d["die_um2"] / 1e6, d["power_busy_mw"] / 1e3, d["power_idle_mw"] / 1e3
    raise SystemExit(f"no layout of {block} in {node}: run flow/collect.py first")


def placement(hbf, hbm):
    """Smallest arrangement with every stack on a compute-die edge: dies, interposer mm2 without gaps."""
    w, h = DIE
    long1, long2 = h, 2 * w                                         # one die: 33 mm sides, two dies side by side: 52 mm sides
    for dies, side, short in ((1, long1, w), (2, long2, h)):
        for on_side in range(hbf // 2 + hbf % 2 + 1):               # HBF on each long side, the rest on the short sides
            a = on_side
            rest = hbf - 2 * a
            b = -(-hbm // 2)
            if rest < 0 or b * HBM_WH[0] + a * HBF_WH[0] > side or -(-rest // 2) * HBF_WH[0] > short - IO_EDGE:
                continue
            depth = max(HBM_WH[1] if b else 0, HBF_WH[1] if a else 0)
            width = side + 2 * (HBF_WH[1] if rest else 0)
            return dies, width * (short + 2 * depth)
    return None, None


NAND = {"2us": 192.0, "3us": 174.8, "4us": 131.1, "heat": HEAT_TBS * 1e3 / 16}      # GB/s per channel: three RTL runs, heat limit


def design(a):
    hbf, hbm, f8, n, nand, ctx = a
    r = dict(hbf=hbf, hbm=hbm, f8=f8, n=n, nand=nand, ctx=ctx)
    dies, mm2 = placement(hbf, hbm)
    req = m4.ATT_REQ + (ctx - 114.4) * SCAN_MB * 1e6 / m4.LAYERS     # longer context: more index to scan
    old, m4.ATT_REQ = m4.ATT_REQ, req
    p = m4.package(n=n, stacks=hbf, f8=f8, hbm=hbm * HBM_TBS, link=NAND[nand] * 1e3)
    m4.ATT_REQ = old
    r |= {k: p[k] for k in ("util", "stack_tbs", "step_ms", "tok_s_user", "tok_s", "ring_gb", "staged", "fp4_pflops", "fp8_pflops")}
    r["roof_user"] = round(m4.ACCEPT * hbf * 16 * NAND[nand] * 1e9 / m4.MODEL_B, 1)
    r["hbf_fill"] = round(m4.MODEL_B / 1e9 / (hbf * HBF_GB), 3)
    r["hbm_need"] = round(m4.FIXED_W / 1e9 + n * KV_GB[ctx] + p["ring_gb"], 1)
    r["hbm_have"] = hbm * HBM_GB
    r["dies"], r["interposer"] = dies, mm2 and round(mm2)
    # power, averaged over a step
    step = p["step_ms"] / 1e3
    hbf_bits = m4.MODEL_B * 8
    hbm_bits = 8 * (m4.LAYERS * (m4.ATT_W + n * req) + 2 * p["staged"] * m4.MODEL_B)
    _, busy, idle = layout("pe_row_fp4", "asap7")
    load = p["fp4_pflops"] / (hbf * ROWS * 512 * 2 * 1e9 / 1e15)     # share of the rows' cycles that do work
    w = dict(hbf=hbf_bits * PJ_HBF / step / 1e12, ucie=hbf_bits * PJ_UCIE / step / 1e12, hbm=hbm_bits * PJ_HBM / step / 1e12,
             fp4=hbf * ROWS * (idle + load * (busy - idle)))
    r["watt"] = {k: round(v, 1) for k, v in w.items()}
    r["memory_watt"] = round(sum(w.values()))
    r["mj_token"] = round(1e3 * sum(w.values()) / p["tok_s"], 1)
    r["hbf_stack_watt"] = round((w["hbf"] + w["ucie"]) / hbf)
    r["fails"] = [k for k, bad in (("HBF 용량", r["hbf_fill"] > 1), ("HBM 용량", r["hbm_need"] > r["hbm_have"]), ("다이 가장자리", dies is None)) if bad]
    r["hot"] = p["stack_tbs"] > HEAT_TBS * 1.001
    return r


def pareto(rows, keys, cost=("interposer", "f8", "hbm")):
    """Designs that no other one beats on every key (larger is better); of equals only the cheapest."""
    best = {}
    for r in rows:
        k = tuple(r[x] for x in keys)
        if k not in best or [r[c] for c in cost] < [best[k][c] for c in cost]:
            best[k] = r
    return [r for k, r in best.items() if not any(q != k and all(a >= b for a, b in zip(q, k)) for q in best)]


SPACE = [(3, 4, 6, 8), (4, 6, 8), (1.0, 2.5, 5.0, 10.0), (32, 64, 128, 192, 256), tuple(NAND), (294,)]
BASE = dict(hbf=4, hbm=8, f8=2.5, n=128, nand="2us", ctx=294)

if __name__ == "__main__":
    todo = list(product(*SPACE))
    todo += [(4, 8, 2.5, n, nand, 114) for n in SPACE[3] for nand in NAND]
    rows = [design(a) for a in todo]
    ok = [r for r in rows if not r["fails"]]
    for nand in NAND:
        best = pareto([r for r in ok if r["nand"] == nand and r["ctx"] == 294], ("tok_s_user", "tok_s"))
        for r in best:
            r["pareto"] = True
    (ROOT / "results/explore.json").write_text("[" + ",\n ".join(json.dumps(r, ensure_ascii=False) for r in rows) + "]\n")
    print(f"{len(rows)} designs, {len(ok)} fit")
    keys = ("nand", "hbf", "hbm", "f8", "n", "util", "stack_tbs", "tok_s_user", "roof_user", "tok_s", "hbm_need", "hbm_have", "dies", "interposer", "memory_watt", "mj_token", "hbf_stack_watt")
    print(" ".join(f"{k[:9]:>9s}" for k in keys))
    for r in sorted((r for r in ok if r.get("pareto") or all(r[k] == v for k, v in BASE.items())), key=lambda r: (r["nand"], -r["tok_s_user"])):
        print(" ".join(f"{str(r[k]):>9s}" for k in keys), "<- baseline" if all(r[k] == v for k, v in BASE.items()) else "")
