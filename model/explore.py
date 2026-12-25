#!/usr/bin/env python3
"""Architecture exploration: which package gets how close to the HBF roofline, and what stops it.

  python model/explore.py      sweep for both models, results/explore.json, table of the Pareto points

Performance comes from package_model.package(), whose channel model reproduces the RTL runs within 2.2 %, 0.3 % on average.
This file adds what a package has to pay for it: HBF and HBM capacity, die edge, interposer,
power per token and heat. Every constant names its source; "assumed" marks our own choice.

  roofline of the package   total HBF read rate / bytes read from HBF per step x accepted tokens
  experts in HBM            what KV cache, fixed weights and ring leave free may hold experts for good;
                            how many, and how large a ring next to them, is chosen for the best speed
  a design counts as built  when capacity and die edge hold; heat is reported apart, since
                            the only published thermal model is far below Speed Grade 3
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import product
from pathlib import Path

import package_model as pm

ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------ capacity
HBF_GB = 512 * 2**30 / 1e9               # OCP HBF 0.7.0: 512 GiB per stack
HBM_GB, HBM_TBS = 36.0, 2.4              # HBM4 12-high; 2.4 TB/s is Rubin's 19.2 over 8 stacks (2611.08299)
HBM_USE = 0.95                           # share of HBM that experts may fill up to (assumed)

# ------------------------------------------------------------ die edge, interposer
DIE = (26.0, 33.0)                       # reticle, mm (2611.35524)
HBF_WH = (10.975, 16.0)                  # edge towards the die, depth (OCP HBF 0.7.0)
HBM_WH = (11.0, 13.0)                    # assumed outline, as in 2510.15893
IO_EDGE = 11.0                           # mm kept free on each short side for I/O (assumed)

# --------------------------------------------------------------------- energy
PJ_HBF = 8.0                             # pJ per bit read, stacked flash prototype (2607.10186); published range 6.1 to 20
PJ_UCIE = 0.3                            # pJ per bit, UCIe-A target at 32 GT/s (2510.06513)
PJ_HBM_PHY = 0.9                         # pJ per bit, compute-die side of the HBM interface, HBM3 implementation (2510.06513)
HBM_PC = 64                              # pseudo-channels of an HBM4 stack; the power of the DRAM itself is package_model.HBM
HEAT_TBS = 0.94                          # TB/s per stack at 85 C and 8 pJ/bit, read only, derived from 2608.11668
PE = 16 * 2 * 4 * 32                     # pe_row_fp4 blocks per stack: 16 channels, two tiles, four lanes, 32 rows
PE_MACS = 128
FP8_MACS = 64                            # one fp8_row
WIRE_BITS = 128                          # bus of the noc_wire strips
FP8_USE = 0.85                           # share of its peak that the attention tile reaches (tb/attn, cycle counts)
MM = dict(tile=3.0, ring=20.0, fp8=10.0) # mm a byte travels on the compute dies (assumed from the floorplan of the baseline):
                                         # HBF port to its FP4 tiles, HBF port to HBM port, HBM port to the FP8 rows


def layout(block, node, variant):
    """Signed-off layout of one block: area in mm2, power busy and idle in W at 1 GHz."""
    for d in json.loads((ROOT / "results/layout.json").read_text()):
        if (d["block"], d["node"], d.get("variant")) == (block, node, variant) and "power_busy_mw" in d:
            ghz = 1e3 / d["clock_ps"]                       # the power was reported at the clock of the run
            return d["die_um2"] / 1e6, d["power_busy_mw"] / 1e3 / ghz, d["power_idle_mw"] / 1e3 / ghz
    raise SystemExit(f"no layout of {block} {variant or ''} in {node}: run flow/collect.py first")


def wire_pj():
    """pJ per bit and mm for random data: two laid-out strips of one bus; the difference holds no registers."""
    a, b = sorted((d for d in json.loads((ROOT / "results/layout.json").read_text()) if d["block"] == "noc_wire"), key=lambda d: d["cells"])
    mw = [(d["power_busy_mw"] - d["power_idle_mw"]) * d["clock_ps"] / 1e3 for d in (a, b)]      # at 1 GHz
    mm = [int(d["variant"][1:]) / 1e3 for d in (a, b)]                                          # L400, L1000
    return (mw[1] - mw[0]) / (WIRE_BITS * (mm[1] - mm[0]))


def placement(hbf, hbm):
    """Smallest arrangement with every stack on a compute-die edge: dies, interposer mm2 without gaps."""
    w, h = DIE
    for dies, side, short in ((1, h, w), (2, 2 * w, h)):            # one die: 33 mm sides, two dies side by side: 52 mm sides
        for a in range(hbf // 2 + hbf % 2 + 1):                     # HBF on each long side, the rest on the short sides
            rest = hbf - 2 * a
            b = -(-hbm // 2)
            if rest < 0 or b * HBM_WH[0] + a * HBF_WH[0] > side or -(-rest // 2) * HBF_WH[0] > short - IO_EDGE:
                continue
            depth = max(HBM_WH[1] if b else 0, HBF_WH[1] if a else 0)
            width = side + min(rest, 2) * HBF_WH[1]
            return dies, width * (short + 2 * depth)
    return None, None


NAND = {"2us": 192.0, "3us": 174.8, "4us": 131.1, "heat": HEAT_TBS * 1e3 / 16}      # GB/s per channel: three RTL runs, heat limit


def best_split(run, model, hbf, hbm_gb):
    """Experts per layer and stack that stay in HBM, and the ring, for the shortest step."""
    m = pm.MODELS[model]
    tried = {(0, 0.5): run()}

    def go(pins, ring):
        if (pins, ring) not in tried:
            tried[pins, ring] = run(pins=pins, stage=ring > 0, ring=ring or 0.5)
        p = tried[pins, ring]
        return p["step_ms"] if p["hbm_gb"] <= hbm_gb * HBM_USE else 1e9

    one = m.layers * hbf * pm.CH * sum(m.size) / 1e9                # GB for one expert per layer and stack
    top = min(int((hbm_gb * HBM_USE - run(pins=0, stage=False)["hbm_gb"]) / one), m.experts // hbf * 7 // 8)
    if top <= 0:
        return None
    pins = min(range(0, 5), key=lambda k: go(top * k // 4, 0.2)) * top // 4
    for _ in range(2):
        ring = min((0, 0.1, 0.2, 0.3, 0.5), key=lambda r: go(pins, r))
        near = {max(0, min(top, pins + top * k // 16)) for k in (-3, -2, -1, 0, 1, 2, 3)}
        pins = min(sorted(near), key=lambda q: go(q, ring))
    pins, ring = min((k for k in tried if tried[k]["hbm_gb"] <= hbm_gb * HBM_USE or k == (0, 0.5)), key=lambda k: tried[k]["step_ms"])
    return tried[pins, ring] | dict(ring=ring)


def design(a):
    model, hbf, hbm, f8, n, nand, ctx, split = a
    run = partial(pm.package, model, n=n, stacks=hbf, f8=f8, hbm=hbm * HBM_TBS, link=NAND[nand] * 1e3, ctx=ctx)
    p = run() | dict(ring=0.5)
    dies, mm2 = placement(hbf, hbm)
    if split and dies and p["hbm_gb"] <= hbm * HBM_GB and p["hbf_gb"] <= hbf * HBF_GB:
        p = best_split(run, model, hbf, hbm * HBM_GB) or p
    r = dict(model=model, hbf=hbf, hbm=hbm, f8=f8, n=n, nand=nand, ctx=ctx, split=split, pins=p["pins"] * hbf, ring=p["ring"])
    r |= {k: p[k] for k in ("util", "stack_tbs", "step_ms", "tok_s_user", "roof_user", "tok_s", "staged", "fp4_pflops", "fp8_pflops")}
    r |= dict(hbf_fill=round(p["hbf_gb"] / (hbf * HBF_GB), 3), hbm_need=p["hbm_gb"], hbm_have=hbm * HBM_GB, dies=dies, interposer=mm2 and round(mm2))
    # power, averaged over a step
    step = p["step_ms"] / 1e3
    hbf_bits, hbm_bits, block = (p[k] * 8e9 for k in ("hbf_step_gb", "hbm_step_gb", "hbm_block_gb"))
    staged = p["staged"] * hbf_bits                                  # goes to HBM and comes back
    pinned = pm.MODELS[model].model_b * 8 - hbf_bits
    travel = (hbf_bits + pinned) * MM["tile"] + (2 * staged + pinned) * MM["ring"] + (hbm_bits - 2 * staged - pinned) * MM["fp8"]
    dram = staged * pm.HBM["pj_write"] + block * pm.HBM["pj_block"] + (hbm_bits - staged - block) * pm.HBM["pj_read"]
    w = dict(hbf=hbf_bits * PJ_HBF / step / 1e12, ucie=hbf_bits * PJ_UCIE / step / 1e12,
             hbm=(dram + hbm_bits * PJ_HBM_PHY) / step / 1e12 + hbm * HBM_PC * pm.HBM["rest_w"], wires=travel * PJ_WIRE / step / 1e12)
    for name, (area, busy, idle), blocks, load in (                  # load: share of the blocks' cycles that do work
            ("fp4", FP4, hbf * PE, p["fp4_pflops"] / (hbf * PE * PE_MACS * 2e-6)),
            ("fp8", FP8, f8 / (FP8_MACS * 2e-6 * FP8_USE), p["fp8_pflops"] / f8 * FP8_USE)):
        w[name] = blocks * (idle + load * (busy - idle))
        r[name + "_mm2"] = round(blocks * area, 1)
    r["watt"] = {k: round(v, 1) for k, v in w.items()}
    r["wire_tbit_mm"] = round(travel / step / 1e12)                 # Tbit/s times mm, to see what another wire energy would mean
    r["memory_watt"] = round(sum(w.values()))
    r["mj_token"] = round(1e3 * sum(w.values()) / p["tok_s"], 1)
    r["hbf_stack_watt"] = round((w["hbf"] + w["ucie"]) / hbf)
    r["fails"] = [k for k, bad in (("HBF capacity", r["hbf_fill"] > 1), ("HBM capacity", r["hbm_need"] > r["hbm_have"]), ("die edge", dies is None)) if bad]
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


FP4, FP8 = layout("pe_row_fp4", "asap7", "cg_hard"), layout("fp8_row", "asap7", "cg")
PJ_WIRE = wire_pj()
F8, N = (1.0, 2.5, 5.0, 10.0), (32, 64, 128, 192, 256)
SPACE = [*product(("m4",), (3, 4, 6, 8), (4, 6, 8), F8, N, NAND, (294,), (0, 1)),
         *product(("v41f",), (1, 2, 4, 6, 8), (2, 4, 6, 8), F8, N, NAND, (294,), (0, 1)),
         *product(("m4", "v41f"), (4,), (8,), (2.5,), N, NAND, (114,), (0, 1))]
BASE = dict(hbf=4, hbm=8, f8=2.5, n=128, nand="2us", ctx=294)

if __name__ == "__main__":
    with ThreadPoolExecutor(os.cpu_count()) as ex:               # the channel model is C and runs outside the interpreter lock
        rows = list(ex.map(design, SPACE))
    ok = [r for r in rows if not r["fails"]]
    for model, nand in product(pm.MODELS, NAND):
        for r in pareto([r for r in ok if (r["model"], r["nand"], r["ctx"]) == (model, nand, 294)], ("tok_s_user", "tok_s")):
            r["pareto"] = True
    (ROOT / "results/explore.json").write_text("[" + ",\n ".join(json.dumps(r, ensure_ascii=False) for r in rows) + "]\n")
    print(f"{len(rows)} designs, {len(ok)} fit")
    keys = ("model", "nand", "hbf", "hbm", "f8", "n", "util", "stack_tbs", "tok_s_user", "roof_user", "tok_s", "hbm_need", "hbm_have", "dies", "interposer", "memory_watt", "mj_token", "hbf_stack_watt")
    print(" ".join(f"{k[:9]:>9s}" for k in keys))
    base = lambda r: all(r[k] == v for k, v in BASE.items())
    for r in sorted((r for r in ok if r.get("pareto") or base(r)), key=lambda r: (r["model"], r["nand"], -r["tok_s_user"])):
        print(" ".join(f"{str(r[k]):>9s}" for k in keys), "<- baseline" if base(r) else "")
