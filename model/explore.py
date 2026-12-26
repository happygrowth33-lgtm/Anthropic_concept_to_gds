#!/usr/bin/env python3
"""Architecture exploration: which package gets how close to the HBF roofline, what stops it, and which one keeps its speed for hours.

  python model/explore.py            sweep for both models: results/explore.json, table of the best designs; then the second one
  python model/explore.py --lasting  packages at the heat limit of the flash: results/lasting.json

Two models calculate the speed:
  every design         package_model.package(): all work between two layers overlaps. An upper limit
  the best designs     model/step: all work in its real order, as in results/whole_step.json. Fields real_*, for every design within 15 % of the best ones of the
                       first model
`pareto` marks the designs that no other one beats in the first model, `real_pareto` those that no other one beats in the second.

This file adds what a package has to pay for it: HBF and HBM capacity, die edge, area of the compute dies, interposer, power per token and heat. Every constant
names its source; "assumed" marks our own choice.

  roofline of the package   total HBF read rate / bytes read from HBF per step x accepted tokens
  experts in HBM            what KV cache, fixed weights and ring leave free may hold experts for good; how many, and how large a ring next to them, is chosen for
                            the best speed
  a design counts as built  when capacity, die edge and die area hold. Heat and the size of the interposer are reported apart: `hot` if it reads faster than a stack
                            can bear for hours, `reticles` and the year from which such an interposer is on offer (OFFERED in model/step/package.py)
"""
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from itertools import product
from pathlib import Path

import package_model as pm
import whole_step
from step import flash
from step import modelfile as mf
from step.package import HEAT, Package, heat, in_rows, offer, placement
from step.step import Step, best_pins

ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------ capacity
PLANES = 128                             # per channel; 114 of the published size have a place on a flash die (results/whole_step.json has cases with fewer)
HBF_GB = Package(flash=1, planes=PLANES).flash_gb       # planes times their size, and no more than the 512 GiB of a stack (OCP HBF 0.7.0)
HBM_GB, HBM_TBS = 36.0, 2.4              # HBM4 12-high; 2.4 TB/s is Rubin's 19.2 over 8 stacks (2611.08299)
HBM_USE = 0.95                           # share of HBM that experts may fill up to (assumed)

# --------------------------------------------------------------------- energy
PJ_HBF = 8.0                             # pJ per bit read, measured on another flash chip (2607.10186); other papers use 3 to 30 (docs/heat.md)
PJ_UCIE = 0.3                            # pJ per bit, UCIe-A target at 32 GT/s (2510.06513)
PJ_HBM_PHY = 0.9                         # pJ per bit, compute-die side of the HBM interface, HBM3 implementation (2510.06513)
HBM_PC = 64                              # pseudo-channels of an HBM4 stack; the power of the DRAM itself is package_model.HBM
PE = 16 * 2 * 4 * 32                     # pe_row_fp4 blocks per stack: 16 channels, two tiles, four lanes, 32 rows
PE_MACS = 128
FP8_MACS = 64                            # one fp8_row
WIRE_BITS = 128                          # bus of the noc_wire strips
FP8_USE = 0.85                           # share of its peak that the attention tile reaches (tb/attn, cycle counts)
TILE = 128 * FP8_MACS * 2e-6 * FP8_USE   # PFLOPS of an attention tile of 128 rows at 1 GHz
MM = dict(tile=3.0, ring=20.0, fp8=10.0) # mm a byte travels on the compute dies (assumed from the floorplan of the baseline):
                                         # HBF port to its FP4 tiles, HBF port to HBM port, HBM port to the FP8 rows


def layout(block, node, variant):
    """Signed-off layout of one block: area in mm2, power busy and idle in W at 1 GHz."""
    for d in json.loads((ROOT / "results/layout.json").read_text()):
        if (d["block"], d["node"], d.get("variant")) == (block, node, variant) and "power_busy_mw" in d:
            ghz = 1e3 / d.get("check_ps_TT", d["clock_ps"])   # the power was reported at the sign-off clock when present
            return d["die_um2"] / 1e6, d["power_busy_mw"] / 1e3 / ghz, d["power_idle_mw"] / 1e3 / ghz
    raise SystemExit(f"no layout of {block} {variant or ''} in {node}: run flow/collect.py first")


def wire_pj():
    """pJ per bit and mm for random data: two laid-out strips of one bus; the difference holds no registers."""
    a, b = sorted((d for d in json.loads((ROOT / "results/layout.json").read_text()) if d["block"] == "noc_wire"), key=lambda d: d["cells"])
    mw = [(d["power_busy_mw"] - d["power_idle_mw"]) * d["clock_ps"] / 1e3 for d in (a, b)]      # at 1 GHz
    mm = [int(d["variant"][1:]) / 1e3 for d in (a, b)]                                          # L400, L1000
    return (mw[1] - mw[0]) / (WIRE_BITS * (mm[1] - mm[0]))


def place(hbf, hbm, f8):
    """The fewest compute dies on which everything has a place: dies, interposer mm2, attention tiles per die, use of a die's area. If the area is too small on two
    dies as well, two dies all the same."""
    found = []
    for dies in (1, 2):
        if mm2 := placement(hbf, hbm, (dies,))[1]:
            tiles = math.ceil(f8 / TILE / dies)
            found.append((dies, mm2, tiles, Package(flash=hbf, hbm=hbm, dies=dies, tiles=tiles).die_use))
    return next((x for x in found if x[3] < 1.0005), found[-1] if found else (None,) * 4)


NAND = {"2us": 192.0, "3us": 174.6, "4us": 131.1, "heat": heat(16)[0] * 1e3 / 16}      # GB/s per channel: three RTL runs, the rate that a stack of 16 dies keeps for hours
FLASH = {"2us": dict(), "3us": dict(tr=3.0), "4us": dict(tr=4.0), "heat": dict(cool=heat(16)[0])}        # the same for the step model


def design(a):
    model, hbf, hbm, f8, n, nand, ctx, split = a
    run = partial(pm.package, model, n=n, stacks=hbf, f8=f8, hbm=hbm * HBM_TBS, link=NAND[nand] * 1e3, ctx=ctx)
    p = run()
    dies, mm2, tiles, use = place(hbf, hbm, f8)
    if split and dies and p["hbm_gb"] <= hbm * HBM_GB and p["hbf_gb"] <= hbf * HBF_GB:
        p = run(room=hbm * HBM_GB * HBM_USE)                        # experts in HBM and the ring beside them for the shortest step
    size, since = offer(mm2) if mm2 else (None, None)
    r = dict(model=model, hbf=hbf, hbm=hbm, f8=f8, n=n, nand=nand, ctx=ctx, split=split, expert_tiles=2, planes=PLANES, stack_gib=round(HBF_GB * 1e9 / 2**30), pins=p["pins"] * hbf, ring=p["ring"])
    r |= {k: p[k] for k in ("util", "stack_tbs", "step_ms", "tok_s_user", "roof_user", "tok_s", "staged", "fp4_pflops", "fp8_pflops")}
    r |= dict(hbf_fill=round(p["hbf_gb"] / (hbf * HBF_GB), 3), hbm_need=p["hbm_gb"], hbm_have=hbm * HBM_GB, dies=dies, tiles_per_die=tiles, die_use=use and round(use, 3),
              interposer=mm2 and round(mm2), reticles=size, offered=since)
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
    r["fails"] = [k for k, bad in (("HBF capacity", r["hbf_fill"] > 1), ("HBM capacity", r["hbm_need"] > r["hbm_have"]), ("die edge", dies is None),
                                   ("compute die area", bool(use) and use >= 1.0005)) if bad]
    r["hot"] = p["stack_tbs"] > heat(16)[0] * 1.001
    return r


def pareto(rows, keys, cost=("interposer", "f8", "hbm")):
    """Designs that no other one beats on every key (larger is better); of equals only the cheapest."""
    best = {}
    for r in rows:
        k = tuple(r[x] for x in keys)
        if k not in best or [r[c] for c in cost] < [best[k][c] for c in cost]:
            best[k] = r
    return [r for k, r in best.items() if not any(q != k and all(a >= b for a, b in zip(q, k)) for q in best)]


def near(rows, keys, by=1.15):
    """Designs that no other one beats on every key by more than 15 %."""
    best = [tuple(r[k] for k in keys) for r in pareto(rows, keys)]
    return [r for r in rows if not any(all(q > by * r[k] for q, k in zip(b, keys)) for b in best)]


def real(r):
    """The design on the step model, with whole rows of attention tiles: the multiple of 16 per die that is closest and has a place."""
    m, ctx, n = STEP[r["model"]], {114: 114400, 294: 294000}[r["ctx"]], r["n"]
    p = Package(flash=r["hbf"], hbm=r["hbm"], dies=r["dies"], planes=PLANES, slots=pm.slots_for(m["moe"]["experts"] // r["hbf"]), **FLASH[r["nand"]])
    p = replace(p, tiles=max(16, min(p.most_tiles, 16 * round(r["f8"] / TILE / r["dies"] / 16))))
    p = best_pins(m, ctx, n, p) if r["split"] else p
    s = Step(m, ctx, n, p)
    most, why = s.most()
    if most < n:
        return dict(real_fails=why)
    b = s.best()
    return dict(real_tiles=p.tiles, real_pins=p.pins * p.groups, real_ring=p.ring, real_ms=round(b["us"] / 1e3, 1), real_tok_s_user=round(s.accept / b["us"] * 1e6, 1),
                real_tok_s=round(n * s.accept / b["us"] * 1e6), real_tbs=round(b["read"] * s.stream / p.flash / b["us"] / 1e6, 2))


def falls(rows):
    """More of a part must not make a step slower: the largest loss of speed between two designs that differ in one step of FP8, HBM or HBF only."""
    out = []
    for key, steps in dict(f8=F8, hbm=(2, 4, 6, 8), hbf=(1, 2, 3, 4, 6, 8)).items():
        at = {tuple(r[k] for k in ("model", "hbf", "hbm", "f8", "n", "nand", "ctx", "split") if k != key) + (r[key],): r["tok_s"]
              for r in rows if not {"HBF capacity", "HBM capacity", "die edge"} & set(r["fails"])}
        for k, v in at.items():
            more = next((at[(*k[:-1], x)] for x in steps if x > k[-1] and (*k[:-1], x) in at), None)
            if more:
                out.append((v / more - 1, key, k))
    return max(out), len(out)


# ------------------------------------------------------------- what lasts for hours
PLACES = ((4, 16, 8), (6, 16, 6), (8, 16, 4), (8, 12, 4), (8, 8, 4))           # flash stacks, dies in one of them, HBM stacks: 12 places at the edges of two compute
                                                                   # dies. An expert is cut over 16 channels of one die, so six stacks of 8 or 12 dies do not work


def lasting():
    """Packages at the rate that their flash can be read with for hours: rows of the step model, and what is left if the flash is to live for five years."""
    rows = []
    for name, (stacks, high, hbm), stack, at, fp4, pinned in product(STEP, PLACES, (36.0, 48.0), (85, 105), (2, 1), (False, True)):
        m, p = STEP[name], Package(flash=stacks, high=high, hbm=hbm, hbm_stack=stack, fp4=fp4)
        if p.most_tiles and (high, at) in HEAT:
            p = replace(p, tiles=p.most_tiles, cool=heat(high, at)[0])
            p = best_pins(m, 294000, 128, p) if pinned else p
            case = f"{at} C: {stacks} stacks of {high} dies, {hbm} HBM4 of {stack:g} GB" + ", one expert tile per channel" * (fp4 == 1) + ", pinned experts" * pinned
            r = whole_step.row(m, 294000, p, case) | dict(flash_at=at, expert_tiles=fp4, pinned=pinned, rows_mm2=round(in_rows(stacks, hbm)))
            for what, x in (("as_built", p), ("published", replace(p, **whole_step.PUBLISHED))):
                rate = flash.lasting(x, whole_step.YEARS)
                x = replace(x, cool=min(rate, p.cool or rate))
                slow = whole_step.row(m, 294000, best_pins(m, 294000, 128, x) if pinned else x, brief=True)
                r |= {f"tbs_5_years_{what}": round(rate, 3)} | {f"{k}_5_years_{what}": slow[k] for k in ("tok_s_user", "tok_s", "pins")}
            rows.append(r)
    return sorted(rows, key=lambda r: (r["model"], r["flash_at"], -r["tok_s"]))


def save_lasting(rows):
    """results/lasting.json and the table of packages in docs/step_model.md: of every place for the stacks the fastest package at 85 C with the HBM of the base."""
    rates = {at: ", ".join(f"{x:.2f} with {high} dies" for (high, t), x in HEAT.items() if t == at) for at in (85, 105)}
    about = dict(
        what="Packages whose flash is read as fast as heat allows for hours: 128 requests of 294,000 tokens, or as many as have a place. Calculated with the step model (model/step), nothing measured. "
             "Made by: python model/explore.py --lasting",
        fields="As in results/whole_step.json, and those below",
        flash_at=f"C at the hottest place of the flash. TB/s that a stack is read with at most, on average over every layer, for 85 C: {rates[85]}; for 105 C: {rates[105]}. These are the middle values of "
                 "lasting_tbs in results/heat.json. 105 C needs the word of the flash maker that data live until they are written again every 5 hours",
        expert_tiles="per flash channel. Beside them every compute die has as many attention tiles as have a place: tiles_per_die",
        pinned="true: as many experts in HBM (pins), and a ring beside them, as give the most tokens. pins is 0 where HBM has no room; a smaller ring then lets more requests in",
        years="years_turns: life of the flash at this speed as built (1,024 pages per block, 0.5 million reads); years_published_turns: with 256 pages and 1 million reads",
        five_years=f"tbs_{whole_step.YEARS}_years_*: TB/s per stack with which the flash lives {whole_step.YEARS} years, as built and with the published values; tok_s_user, tok_s and pins at that rate, or at the heat limit where it is lower",
        area="interposer_mm2, reticles: compute dies as drawn, no gaps; offered: year from which that size is on offer. rows_mm2: the same with the stacks in two rows along joined compute dies, "
             "which needs a new floor plan")
    (ROOT / "results/lasting.json").write_text('{"about": ' + json.dumps(about, indent=1) + ',\n"rows": [' + ",\n ".join(json.dumps(r) for r in rows) + "]}\n")
    lines = ["| For hours at 85 °C | " + " | ".join(f"{m['model']['name']}, tok/s per user | life in years | tok/s per user for {whole_step.YEARS} years" for m in STEP.values()) + " | Interposer |", "|---" * 8 + "|"]
    both = lambda r, *k: " / ".join(f"{r[x]:.1f}" for x in k)
    for flash_stacks, high, hbm in PLACES:
        cells = []
        for m in STEP.values():
            r = next(r for r in rows if (r["model"], r["flash_at"], r["hbf"], r["flash_dies"], r["hbm"], r["hbm_stack_gb"]) == (m["file"], 85, flash_stacks, high, hbm, HBM_GB))
            cells += [f"{r['tok_s_user']:.1f}" + f" ({r['requests']} requests)" * (r["requests"] < 128), both(r, "years_turns", "years_published_turns"), both(r, "tok_s_user_5_years_as_built", "tok_s_user_5_years_published")]
        lines.append(f"| {flash_stacks} stacks of {high} dies, {hbm} HBM4 | " + " | ".join(cells) + f" | {r['interposer_mm2']:,} mm² |")
    whole_step.fill("packages", lines)


def show_lasting(rows):
    print(f"{'model':20s} {'package':88s} {'req':>3s} {'user':>5s} {'tok/s':>6s} {'TB/s':>5s} {'years as built, published':>25s} {'user for 5 years':>16s} {'mm2':>5s} {'reticles':>8s} {'in rows':>7s}  held up most by")
    for r in rows:
        life = f"{r['years_turns']:16.2f} {r['years_published_turns']:8.2f} {r['tok_s_user_5_years_as_built']:8.1f} {r['tok_s_user_5_years_published']:7.1f}" if r["tbs_used"] else " " * 42
        print(f"{r['model']:20s} {r['case'][:88]:88s} {r['requests']:3d} {r['tok_s_user']:5.1f} {r['tok_s']:6d} {r['tbs_used']:5.2f} {life} {r['interposer_mm2']:5d} {r['reticles']:8.1f} {r['rows_mm2']:7d}  {r['limit']}")


FP4, FP8 = layout("pe_row_fp4", "asap7", "cg_hard"), layout("fp8_row_core", "asap7", "cg_hard")
PJ_WIRE = wire_pj()
STEP = {"m4": mf.load("minimax-m4"), "v41f": mf.load("deepseek-v4.1-flash")}
F8, N = (1.0, pm.F8, 2.5, 5.0, 10.0), (32, 64, 128, 192, 256)
SPACE = [*product(("m4",), (3, 4, 6, 8), (4, 6, 8), F8, N, NAND, (294,), (0, 1)),
         *product(("v41f",), (1, 2, 4, 6, 8), (2, 4, 6, 8), F8, N, NAND, (294,), (0, 1)),
         *product(("m4", "v41f"), (4,), (8,), (pm.F8, 2.5), N, NAND, (114,), (0, 1))]
BASE = dict(hbf=4, hbm=8, f8=pm.F8, n=128, nand="2us", ctx=294)


def base(r):
    return all(r[k] == v for k, v in BASE.items())


def best_ones(rows):
    """The better designs on the step model, and the marks of those that no other one beats."""
    for model, nand in product(pm.MODELS, NAND):
        some = [r for r in rows if not r["fails"] and (r["model"], r["nand"], r["ctx"]) == (model, nand, 294)]
        for r in near(some, ("tok_s_user", "tok_s")) + [r for r in some if base(r)]:
            if "real_ms" not in r:
                r |= real(r)
        for name, keys in (("pareto", ("tok_s_user", "tok_s")), ("real_pareto", ("real_tok_s_user", "real_tok_s"))):
            for r in pareto([r for r in some if keys[0] in r], keys):
                r[name] = True


def sweep():
    with ThreadPoolExecutor(os.cpu_count()) as ex:               # the channel model is C and runs outside the interpreter lock
        rows = list(ex.map(design, SPACE))
    (loss, key, where), pairs = falls(rows)
    print(f"{len(rows)} designs, {sum(not r['fails'] for r in rows)} fit; {pairs} pairs of neighbours, more {key} costs {100 * loss:.2f} % at most {where}", flush=True)
    assert loss < 0.005, "more of a part makes a design slower"
    best_ones(rows)
    (ROOT / "results/explore.json").write_text("[" + ",\n ".join(json.dumps(r, ensure_ascii=False) for r in rows) + "]\n")
    show(rows)


def show(rows):
    keys = ("model", "nand", "hbf", "hbm", "f8", "n", "split", "tok_s_user", "tok_s", "real_tok_s_user", "real_tok_s", "real_tbs", "real_pins", "hbm_need", "hbm_have", "dies", "die_use", "interposer", "memory_watt")
    print(f"{sum('real_ms' in r for r in rows)} of them on the step model\n" + " ".join(f"{k[-10:]:>10s}" for k in keys))
    for r in sorted((r for r in rows if r.get("real_pareto") or "real_ms" in r and base(r)), key=lambda r: (r["model"], r["nand"], -r["real_tok_s_user"])):
        print(" ".join(f"{str(r[k]):>10s}" for k in keys), "<- base" if base(r) else "")


if __name__ == "__main__":
    if "--lasting" not in sys.argv:
        sweep()
    rows = lasting()
    save_lasting(rows)
    show_lasting(rows)
