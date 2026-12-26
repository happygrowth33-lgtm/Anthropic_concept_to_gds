#!/usr/bin/env python3
"""Fill the design documents from the result files, so that no number is typed by hand where a file has it.

  python tools/filldoc.py         docs/parts/npu_hbf_design.in.md -> docs/npu_hbf_design.md
                                  docs/parts/hbf_sg3_plan.in.md   -> docs/hbf_sg3_plan.md
                                  docs/parts/heat.in.md           -> docs/heat.md

In a template, {{name}} is a value or a table of F below, and @@NAME@@ is the text of docs/parts/name_section.md.
Links in docs/parts/ are written as seen from there; every one loses one "../" on its way to docs/.
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

from laytab import table

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "docs/parts"
sys.path.insert(0, str(ROOT / "model"))
import attention_gap  # noqa: E402
import package_model as pm  # noqa: E402

load = lambda name: json.loads((ROOT / f"results/{name}.json").read_text())
num = lambda x: f"{x:,.0f}"
rows, lay, eff = load("explore"), load("layout"), load("hbm_efficiency")
BASE = dict(hbf=4, hbm=8, expert_tiles=2, f8=pm.F8, n=128, nand="2us", ctx=294, split=0)


def pick(of=rows, **kw):
    hit = [r for r in of if all(r.get(k) == v for k, v in kw.items())]
    assert len(hit) == 1, (kw, len(hit))
    return hit[0]


def handed_over(model):
    """What package() gives the model of one channel for a whole step: the gap before every layer first."""
    got, channel = [], pm.channel
    pm.channel = lambda *a, **kw: got.append((a, kw)) or channel(*a, **kw)
    pm.package(model, ctx=294)
    pm.channel = channel
    return got[0]


# ----------------------------------------------------------- one step of both models
F = {"table.layout": table(lay)}
for key, model in (("m", "m4"), ("v", "v41f")):
    r, p, hot = pick(model=model, **BASE), pick(model=model, **BASE | dict(split=1)), pick(model=model, **BASE | dict(nand="heat"))
    q, m = pm.package(model, ctx=294), pm.MODELS[model]
    assert r["tok_s"] == q["tok_s"], "explore.json is older than the package model"
    F |= {f"{key}.fill": f"{100 * r['hbf_fill']:.0f}", f"{key}.hbf_gb": num(q["hbf_gb"]), f"{key}.heat": f"{hot['tok_s_user']:.1f}", f"{key}.heat_all": num(hot["tok_s"]),
          f"{key}.kv": f"{m.kv(294) / 1e9:.2f}", f"{key}.kv_flash": f"{m.kv_flash(294) / 1e9:.2f}", f"{key}.kv_all": num(BASE["n"] * m.kv_flash(294) / 1e9)}
    F |= {f"{key}.tbs": f"{r['stack_tbs']:.2f}", f"{key}.util": f"{100 * r['util']:.0f}", f"{key}.user": f"{r['tok_s_user']:.1f}", f"{key}.all": num(r["tok_s"]),
          f"{key}.watt": num(r["memory_watt"]), f"{key}.fp4use": f"{100 * r['fp4_pflops'] / (4 * 1.048576):.0f}", f"{key}.hbm_gb": r["hbm_need"],
          f"{key}p.pins": p["pins"], f"{key}p.user": f"{p['tok_s_user']:.1f}"}
    # what the ring can take in while attention runs, GB/s per channel
    (gaps, *rest), kw = handed_over(model)
    take = sorted(round(s * kw["hbm"][1] / 1e3) for s in kw["share"][:m.layers])
    few = [x for x in take if x < 0.8 * take[len(take) // 2]]
    F |= {f"{key}.ring": f"{take[len(few)]} to {take[-1]}" if few else take[0], f"{key}.ring_few": take[0], f"{key}.few": len(few)}
room = BASE["hbf"] * 512 * 2**30
F |= {"m.kv_192": f"{100 * (pm.M4.model_b + 192 * pm.M4.kv_flash(294)) / room:.0f}", "m.max_n": int((room - pm.M4.model_b) / pm.M4.kv_flash(294))}
said = io.StringIO()
with contextlib.redirect_stdout(said):
    pm.check()
runs, none, worst, mean = re.search(r"channel model: (\d+) runs, (none) left out; difference in the rate ([\d.]+) % at most .*?, ([\d.]+) % in the mean", said.getvalue()).groups()
assert float(worst) <= 3, "the channel model is off by more than its limit"
F |= {"check.runs": runs, "check.worst": worst, "check.mean": f"{float(mean):.1f}"}
slow, fast = eff["9375_slow"], eff["9375_ccdl4"]
F |= {"hbm.r": num(slow["read_only"]["read"]), "hbm.w": num(slow["write_only"]["write"]), "hbm.r_fast": num(fast["read_only"]["read"])}

# ------------------------- whole steps with all work in its real order (model/whole_step.py), 294K tokens; and what heat allows for hours
EIGHT = "eight stacks of 8 dies, 4 HBM4"
CASES = {"base": "base", "pinned": "pinned experts", "hot": "heat limit", "hotlow": "heat limit, low end", "hothigh": "heat limit, high end", "hotpins": "heat limit, pinned experts",
         "hotpinslow": "heat limit, low end, pinned experts", "hotpinshigh": "heat limit, high end, pinned experts", "warm": "105 C", "warmpins": "105 C, pinned experts",
         "low8": f"{EIGHT}, heat limit", "low8low": f"{EIGHT}, heat limit, low end", "low8high": f"{EIGHT}, heat limit, high end", "low8pins": f"{EIGHT}, heat limit, pinned experts",
         "slow": "slow parts", "ports2": "two result ports per attention tile", "ports2hotpins": "two result ports per attention tile, heat limit, pinned experts", "free": "nobody plans the writes, one channel", "freehot": "nobody plans the writes, one channel, heat limit",
         "freehotpins": "nobody plans the writes, one channel, heat limit, pinned experts", "tr3": "3 us, 128 planes", "fit3": "3 us, 114 planes", "new": "with new requests"}
brief = lambda x: f"{x:.1f}" if x >= 1 else f"{x:.2f}"
steps = load("whole_step")
for key, name in (("m", "minimax-m4"), ("v", "deepseek-v4.1-flash")):
    for short, case in CASES.items():
        r = pick(steps, model=name, ctx=294, case=case)
        assert not r["provisional"], f"{name}, {case}: still an estimate"
        F |= {f"{key}.{short}.{k}": v for k, v in dict(
            user=f"{r['tok_s_user']:.1f}", all=num(r["tok_s"]), n=r["requests"], tbs=f"{r['tbs_used'] + 1e-9:.2f}", use=f"{100 * r['use']:.0f}", ms=num(r["step_ms"]),
            end=f"{r['end_ms']:.1f}", writes=f"{r['writes_ms']:.1f}", held=f"{100 * r['of_read']:.0f}", pins=4 * r["pins"], fp4=f"{100 * r['fp4_tflops'] / 1048.576:.0f}",
            years=brief(r["years_turns"]), years_pub=brief(r["years_published_turns"])).items()}
heat = load("heat")
STACK = {"16": "16 dies", "12": "12 dies", "8": "8 dies", "16w": "16 dies, up to 105 C", "8w": "8 dies, up to 105 C"}
for key, name in STACK.items():
    r = heat["lasting_tbs"][name]
    F |= {f"heat.{key}": heat["headline_tbs"][name]} | {f"heat.{key}.{k}": f"{r[v]:.2f}" for k, v in dict(low="low", high="high", mid="every_value_at_its_middle", peak="peak").items()}
    assert abs(r["middle"] - heat["headline_tbs"][name]) < .05, name
for key, short in (("16", "hot"), ("8", "low8"), ("16w", "warm")):
    assert pick(steps, model="minimax-m4", ctx=294, case=CASES[short])["heat_tbs"] == heat["headline_tbs"][STACK[key]], "whole_step.json and heat.json do not belong together"
change, times = heat["section"], heat["time"]
F |= {"heat.draws": heat["draws"]["16 dies"]["draws"], "heat.ms": f"{times['16 dies, 3.072 TB/s, from rest']:.0f}", "heat.ms_cold": f"{times['16 dies, 3.072 TB/s, from the liquid temperature']:.0f}",
      "heat.ms8": f"{times['8 dies, 1.536 TB/s, from rest']:.0f}", "heat.hours": f"{heat['cells']['1.05 TB/s']['hours']:.0f}",
      **{f"heat.wide.{k}": f"{heat['draws']['16 dies, energy of a read drawn as well'][q]:.2f}" for k, q in dict(low="10 %", high="90 %").items()},
      "heat.base_w": f"{heat['ladder']['base_die_w']['at_3_072']:.0f}", "heat.rest_w": f"{heat['ladder']['base_die_w']['rest']:.1f}", "heat.per_tbs": f"{heat['ladder']['base_die_w']['per_tbs']:.1f}",
      "heat.8.spread": f"{heat['eight']['8 stacks of 8 dies, two channels in each group']['tbs']:.2f}", "heat.8.half": f"{heat['eight']['the same, channels 0 to 7 of figure 37']['tbs']:.2f}", "heat.hbm": f"{min(heat['hbm'].values()):.0f} to {max(heat['hbm'].values()):.0f}",
      "heat.rest_gain": f"{100 * (change['rest heat halved']['tbs'] / change['base: compute die beside it, gap 0.5 mm']['tbs'] - 1):.0f}"}
third = load("heat_3d")                                                                       # a calculation of its own, values of 85 C
F |= {f"third.{k}": f"{third['cases'][n]['85 C']['tbs']:.2f}" for k, n in {"16": "16 dies", "8": "8 dies", "even": "16 dies, heat of the base die spread evenly over it", "same": "16 dies, inputs of model/heat.py",
      "ours": "16 dies, that liquid and 9.9 mm2K/W from die to die, as in model/heat.py"}.items()}
F |= {f"third.{k}": f"{third['draws']['85 C'][q]:.2f}" for k, q in dict(low="10 %", half="50 %", high="90 %").items()}
CHANGE = [("2.4 pJ/bit", "2.4 pJ per bit read instead of 8"), ("20 pJ/bit", "20 pJ per bit read, as some papers assume"),
          ("copper-to-copper bonds", "Dies bonded copper to copper instead of with micro-bumps"), ("film 2.6", "Word lines and wiring that conduct heat twice as well"),
          ("film of 218 word lines, 8.9", "218 word lines instead of 128"), ("layer 61.8 (HBFSim)", "Resistance of a flash die as in [another published model](https://arxiv.org/abs/2609.09800), six times ours"),
          ("rest heat halved", "Base die takes half as much power at rest"), ("memories as in our layouts, 5.7 W", "Memories of the base die as in our own layouts, not as published"),
          ("strips spread", "Channel circuits spread over the whole base die"), ("no silicon under the gap", "No silicon under the gap between stack and compute die"),
          ("plate 10", "Best published cold plate"), ("plate 85 (11,700 W/m2K)", "Weak cold plate"), ("liquid 30 C", "Liquid of 30 °C at the stack instead of 35"), ("liquid 45 C", "Liquid of 45 °C"),
          ("limit 95 C", "Hottest flash at 95 °C instead of 85"), ("limit 105 C, also for the base die", "Base die at 105 °C, hottest flash at about 102 °C"),
          ("all ends friendly", "All values at their friendly end"), ("all ends unfriendly", "All values at their unfriendly end")]
F["table.heat"] = "\n".join(["| Change | TB/s |", "|---|---|"] + [f"| {text} | {change[name]['tbs']:.2f} |" for name, text in CHANGE])
arxiv = lambda s: re.sub(r"\b(2\d{3}\.\d{5})\b", r"[\1](https://arxiv.org/abs/\1)", s)
units = lambda s: re.sub(r"\b(\d+) C\b", r"\1 °C", s.replace("mm2K/W", "mm²K/W").replace("W/m2K", "W/m²K").replace(" um ", " µm "))
NAMES = {"coolant": "Liquid at the stack", "plate": "Cold plate to liquid", "interface": "Top die to cold plate", "silicon": "Silicon", "die": "Thickness of a flash die", "bond": "Bond between two dies",
         "film": "Word lines and wiring of a flash die", "base_die": "Thickness of the base die", "copper": "Base of the cold plate", "read energy": "Energy of a read",
         "interposer": "Silicon under both dies", "gap": "Gap between the dies"}
span = lambda v: "fixed" if v["friendly"] == v["unfriendly"] else f"{v['friendly']:g} to {v['unfriendly']:g}"
F["table.heat_values"] = "\n".join(["| Value | Used | From friendly to unfriendly | Unit | Kind | Source (numbers are arXiv papers) |", "|---|---|---|---|---|---|"]
                                   + [f"| {NAMES[k]} | {v['middle']:g} | {span(v)} | {'°C' if v['unit'] == 'C' else units(v['unit'])} | {v['kind']} | {arxiv(units(v['source']))} |" for k, v in heat["values"].items()])

# the same steps in other packages, all of them with what heat allows for hours (model/explore.py --lasting)
packages = [r for r in load("lasting")["rows"] if r["ctx"] == 294 and r["flash_at"] == 85]
def lasting(model, hbf, dies, hbm, gb=36):                      # the faster one of: spare HBM filled with experts, or not
    d = [r for r in packages if (r["model"], r["hbf"], r["flash_dies"], r["hbm"], r["hbm_stack_gb"], r["expert_tiles"]) == (model, hbf, dies, hbm, gb, 2)]
    assert d, (model, hbf, dies, hbm, gb)
    return max(d, key=lambda r: (r["tok_s_user"], r["tok_s"]))
pack_rows = ["| Package | Flash | Read for hours | Interposer | M4: one user | M4: whole package | M4: the flash lasts | V4.1-Flash: one user | V4.1-Flash: the flash lasts |", "|---|---|---|---|---|---|---|---|---|"]
for hbf, dies, hbm in ((4, 16, 8), (6, 16, 6), (8, 16, 4), (8, 12, 4), (8, 8, 4)):
    one_m, one_v = (lasting(k, hbf, dies, hbm) for k in ("minimax-m4", "deepseek-v4.1-flash"))
    years = lambda r: f"{brief(r['years_turns'])} / {brief(r['years_published_turns'])} years"
    text = f"{hbf} stacks of {dies} dies, {hbm} HBM4"
    pack_rows.append(f"| {f'**Base: {text}**' if hbf == 4 else text} | {hbf * dies / 32:g} TiB | {hbf * heat['headline_tbs'][f'{dies} dies']:.1f} TB/s | {num(one_m['interposer_mm2'])} mm² | {one_m['tok_s_user']:.1f}{'' if one_m['requests'] == 128 else f''' ({one_m['requests']} requests)'''} | {num(one_m['tok_s'])} "
                f"| {years(one_m)} | {one_v['tok_s_user']:.1f} | {years(one_v)} |")
F["table.lasting"] = "\n".join(pack_rows)
for key, name in (("m", "minimax-m4"), ("v", "deepseek-v4.1-flash")):
    for short, pack in dict(p416=(4, 16, 8), p616=(6, 16, 6), p816=(8, 16, 4), p812=(8, 12, 4), p88=(8, 8, 4)).items():
        for gb in (36, 48):
            r = lasting(name, *pack, gb)
            F |= {f"{key}.{short}.{gb}.{k}": v for k, v in dict(user=f"{r['tok_s_user']:.1f}", all=num(r["tok_s"]), n=r["requests"], years=brief(r["years_turns"]), years_pub=brief(r["years_published_turns"]),
                  user5=f"{r['tok_s_user_5_years_as_built']:.1f}", user5_pub=f"{r['tok_s_user_5_years_published']:.1f}").items()}

F["m.five"] = f"{max(r['tok_s_user_5_years_as_built'] for r in packages if r['model'] == 'minimax-m4'):.1f}"

# ------------------------------------------------- one channel while attention runs
gaps = load("attention_gap")
again = attention_gap.row("m4_ROWS2_HA_W17_gap_a", pick(load("m4_ROWS2_HA_W17_gap_a"), att=0.235, stage=0))
assert again in gaps, "attention_gap.json is older than the channel model"
one = lambda **kw: pick(gaps, **dict(model="m4", hbm_gbs=205, ring=0.5, pinned=0.0) | kw)
cells = lambda *names: "| " + " | ".join(names) + " |"
F["table.gap"] = "\n".join([cells("Attention takes this share", "Without HBM: every layer (calculated)", "four layers (RTL)", "Through HBM: every layer (calculated)", "four layers (RTL)"), "|---|---|---|---|---|"]
                           + [cells(f"{100 * g:g} % ({'V4.1-Flash' if k == 'v41f' else 'M4'})", *(f"{r[x]:.1f}" for r in (one(model=k, gap=g, stage=s) for s in (0, 1)) for x in ("gbs", "rtl_gbs")))
                              for g, k in ((0.1, "m4"), (0.18, "v41f"), (0.235, "m4"), (0.35, "m4"), (0.45, "m4"), (0.5, "m4"), (0.6, "m4"))])
F["gap.hbm128"] = f"{one(gap=0.235, stage=1, hbm_gbs=128)['gbs']:.1f}"
F["gap.half"] = f"{one(gap=0.5, stage=1)['rtl_gbs'] * pm.CH / 1000:.2f}"
pins = [one(model="v41f", stage=1, hbm_gbs=231, pinned=q, ring=g) for q, g in ((0.0, 0.5), (0.333, 0.3), (0.5, 0.1))]
short = [pick(json.loads((ROOT / r["rtl_file"]).read_text()), case=r["rtl_case"]) for r in pins]
F["table.pinned"] = "\n".join([cells("Experts of V4.1-Flash size", "All from HBF", "1/3 in HBM", "Half in HBM"), "|---|---|---|---|",
                              cells("Experts computed, whole stack, every layer held up (calculated)", *(f"**{r['tbs']:.2f} TB/s**" for r in pins)),
                              cells("The same in a short RTL run", *(f"{r['rtl_tbs']:.2f} TB/s" for r in pins)),
                              cells("Read from HBF in this run, one channel", *(f"{r['rtl_gbs']:.1f} GB/s" for r in pins)),
                              cells("Time for the eight layers of this run", *(f"{r['finish_us']:.0f} µs" for r in short))])

# --------------------------------------------------------------- configurations
once = [r for r in rows if (r["ctx"], r["split"]) == (294, 0)]                    # each is there a second time, with experts pinned in HBM
F |= {"designs": num(len(once)), "designs.fit": num(sum(not r["fails"] for r in once)), "rows.all": num(len(rows)), "rows.fit": num(sum(not r["fails"] for r in rows))}
both = lambda **kw: (pick(model="m4", **BASE | kw), pick(model="v41f", **BASE | kw))
line = lambda name, a, c: (f"| {name} | {a['tok_s_user']} / {num(a['tok_s'])} | {100 * a['util']:.0f} % | {num(a['memory_watt'])} W "
                           f"| {c['tok_s_user']} / {num(c['tok_s'])} | {100 * c['util']:.0f} % | {num(c['interposer'])} mm² |")
big = both(hbf=6, hbm=6, f8=1.0)                                                   # more FP8 has no place beside the expert tiles of six stacks
F["table.config"] = "\n".join([
    "| Configuration (tR 2 µs, 128 requests) | M4: tok/s per user / in total | M4: HBF utilization | M4: power | V4.1-Flash: tok/s per user / in total | V4.1-Flash: HBF utilization | Interposer |",
    "|---|---|---|---|---|---|---|",
    line(f"**Base: 4 HBF, 8 HBM4, {BASE['f8']} PFLOPS**", *both()),
    line("Base, tR 3 µs", *both(nand="3us")),
    line("Base, reading only up to the heat limit", *both(nand="heat")),
    line("Base, experts pinned in spare HBM", *both(split=1)),
    line("6 HBF, 6 HBM4, 1 PFLOPS", *big)])
assert not any(r["fails"] for r in both() + big), "a configuration of the table has no place"
u = sorted(100 * r["util"] for r in big)
small = pick(model="v41f", **BASE | dict(hbf=1, hbm=2))
F |= {"big.util": f"{u[0]:.0f} to {u[-1]:.0f}", "big.mm2": num(max(r["interposer"] for r in big)),
      "small.user": small["tok_s_user"], "small.watt": num(small["memory_watt"])}

# ------------------------------------------------------------------------ power
b, c = both()
strips = [pick(lay, block="noc_wire", variant=v) for v in ("L400", "L1000")]
busy = [(d["power_busy_mw"] - d["power_idle_mw"]) * d["clock_ps"] / 1e3 for d in strips]      # at 1 GHz
wire = (busy[1] - busy[0]) / (128 * 0.6)                                                      # 128 lines, 0.6 mm more of them
why = dict(hbf=("HBF reads", "8 pJ/bit ([2607.10186](https://arxiv.org/abs/2607.10186)), measured on another flash chip. Other papers use 3 to 30 ([heat.md](heat.md))"),
           ucie=("UCIe", "0.3 pJ/bit ([2510.06513](https://arxiv.org/abs/2510.06513))"),
           hbm=("HBM4", f"Calculated from the commands counted in the controller test: writes {pm.HBM['pj_write']:.1f}, reads {pm.HBM['pj_read']:.1f} to {pm.HBM['pj_block']:.1f} pJ/bit, {64 * pm.HBM['rest_w']:.1f} W per stack at rest. Compute die side: 0.9 pJ/bit"),
           fp4=("FP4 units", "7 nm place and route. Includes the power of idle rows"), fp8=("FP8 units", "7 nm place and route. Includes the power of idle rows"),
           wires=("Wiring on the compute dies", f"{wire:.3f} pJ/bit/mm, from 7 nm place and route"))
F["table.power"] = "\n".join(["| Item | M4 | V4.1-Flash | Basis |", "|---|---|---|---|"]
                             + [f"| {why[k][0]} | {num(b['watt'][k])} W | {num(c['watt'][k])} W | {why[k][1]} |" for k in why]
                             + [f"| **Total** | **{num(b['memory_watt'])} W** | **{num(c['memory_watt'])} W** | |"])
F["m.base_w"] = num(BASE["hbf"] * (heat["ladder"]["base_die_w"]["rest"] + heat["ladder"]["base_die_w"]["per_tbs"] * b["stack_tbs"]))      # not in the table
peak = max((r for r in rows if r["hbf"] == BASE["hbf"] and r["hbm"] == BASE["hbm"] and not r["fails"]), key=lambda r: r["memory_watt"])      # of all calculated cases of this package
assert peak["model"] == "m4"
F |= {"peak.w": num(peak["memory_watt"]), "peak.n": peak["n"], "peak.ctx": peak["ctx"], "peak.kw": f"{(peak['memory_watt'] + BASE['hbf'] * (heat['ladder']['base_die_w']['rest'] + heat['ladder']['base_die_w']['per_tbs'] * peak['stack_tbs'])) / 1e3:.1f}"}
F |= {"wire.lit": " to ".join(num(round(b["wire_tbit_mm"] * pj, -1)) for pj in (0.15, 0.25)), "wire.times": f"{0.15 / wire:.0f} to {0.25 / wire:.0f}"}

# ------------------------------------------ area and clock of the circuits: 7 nm, typical corner
cases = load("ucie_adapter_link_bandwidth")["cases"]                               # protocol layer and adapter are circuits, the PHY is a model
read = lambda name: f"{cases[name]['read_GBps']:.1f}"
F["link.read"] = read("read_bursts_4_ports")
area, clock = lambda um2: f"{um2:,.0f} µm²", lambda ps: f"{1e6 / ps:,.0f} MHz"
for key, d in dict(lane=pick(lay, block="hbf_rd_lane", node="asap7"), fp4=pick(lay, block="pe_row_fp4", node="asap7", variant="cg_hard"),
                   fp4first=pick(lay, block="pe_row_fp4", node="asap7", variant=None), fp8=pick(lay, block="fp8_row_core", node="asap7", variant="cg_hard")).items():
    F |= {f"{key}.area": area(d["die_um2"]), f"{key}.clock": f"{round(d['fmax_mhz_TT']):,} MHz", f"{key}.slow": f"{round(d['fmax_mhz_SS']):,} MHz"}
attn, vec, crc = load("attn_synth"), load("vec_synth")["units"].values(), load("ucie_adapter_synth")
F |= {"attn.area": f"{attn['tile_of_128_rows']['logic_um2'] / 1e6:.2f} mm²", "attn.clock": clock(attn["tile_of_128_rows"]["slowest_module_ps"]),
      "vec.area": f"{min(v['area_um2'] for v in vec):,.0f} to {area(max(v['area_um2'] for v in vec))}", "vec.clock": clock(max(v["min_period_ps"] for v in vec)),
      "adapter.area": area(crc["area_um2"]), "adapter.clock": clock(crc["min_period_ps"]), "adapter.ram": f"{crc['calculated']['retry_ram_bits'] / 1e3:.0f} kbit"}
use = float(re.search(r"^FP8_USE = ([\d.]+)", (ROOT / "model/explore.py").read_text(), re.M)[1])
fp8 = BASE["f8"] / (64 * 2e-6 * use)                                                          # rows: 64 multipliers, 1 GHz, PFLOPS
mhz = round(pick(lay, block="fp8_row_core", node="asap7", variant="cg_hard")["fmax_mhz_SS"])  # the slowest block of the final versions, slow corner
carries = float(F["link.read"]) * mhz / 1e3                                                   # GB/s of a link circuit at this clock: one flit per cycle
F |= {"slow.mhz": mhz, "slow.link": f"{carries:.0f}", "slow.need": f"{1e3 * pm.LINK / 1e3 / float(F['link.read']):.0f}"}
F |= {f"{key}.slow": f"{pm.package(k, ctx=294, f8=BASE['f8'] * mhz / 1e3, link=1e3 * carries)['tok_s_user']:.1f}" for key, k in (("m", "m4"), ("v", "v41f"))}
F |= {"fp4.stack_mm2": f"{b['fp4_mm2'] / BASE['hbf']:.0f}", "fp4.all_mm2": num(b["fp4_mm2"]),
      "fp8.mm2": num(fp8 * pick(lay, block="fp8_row_core", node="asap7", variant="cg_hard")["die_um2"] / 1e6), "fp8.rows": num(fp8), "fp8.use": f"{100 * use:.0f}"}

# --------------------------------------------------------------- tests and planted faults
of = lambda caught, planted: f"{caught} of {planted}"
for key, name in dict(attn="attn_mutants", vec="vec_bugs", read="hbf_read_bugs", adapter="ucie_adapter_mutants").items():
    d = load(name)
    F[f"bugs.{key}"] = of(d["caught"], d["planted"])
ecc = load("ecc_mutate").values()
F["bugs.ecc"] = of(sum(d["caught"] for d in ecc), len(ecc))
sets = {k: load("ucie_adapter_tests")[k]["tests"] for k in ("func", "link_func", "link_bw")}
assert all(v == "passed" for t in sets.values() for v in t.values()), "a test of the adapter has failed"
F |= {f"tests.{k}": len(t) for k, t in sets.items()} | {"tests.adapter": sum(map(len, sets.values()))}

# ------------------------------------------------------------------ UCIe modules
F |= {"link.share": f"{100 * cases['read_bursts_4_ports']['read_of_raw']:.1f}", "link.single": read("read_64B_4_ports"),
      "link.writes": " / ".join(f"{cases[f'read_bursts_{p}pct_writes']['write_GBps']:.1f}" for p in (2, 5, 10)),
      "link.lost": " / ".join(read(f"read_bursts_one_flit_in_{n}_lost") for n in (1000, 200)), "link.wires": " / ".join(read(f"read_bursts_wire_{n}") for n in (20, 30, 40))}
assert len({read(n) for n in cases if re.fullmatch(r"read_bursts_\d+pct_writes", n)} | {F["link.read"]}) == 1, "writes slow the reads down"
mods = load("link_stack")
assert all(m["wrong"] == 0 and m["complete"] == 1 for m in mods), "a run of the UCIe modules is not clean"
F |= {f"mod16.{us}us": f"{pick(mods, modules=16, gts=32, tr_ns=1000 * us)['stack_gbs'] / 1000:.2f}" for us in (2, 3)}
GRADE = {(16, 32): "SG3", (16, 16): "SG2", (8, 8): "SG1"}
SPEC = {8: 48, 16: 96, 32: 192}
F["table.modules"] = "\n".join(["| Modules | Lane rate | tR | Stack read (measured) | Effective rate of the specification | One module: slowest to fastest |", "|---|---|---|---|---|---|"]
                               + [f"| {m['modules']}{' (' + GRADE[m['modules'], m['gts']] + ')' if (m['modules'], m['gts']) in GRADE else ''} | {m['gts']} GT/s | {m['tr_ns'] // 1000} µs "
                                  f"| **{m['stack_gbs'] / 1000:.2f} TB/s** | {m['modules'] * SPEC[m['gts']] / 1000:.2f} TB/s | {m['slowest_gbs']:.0f} to {m['fastest_gbs']:.0f} GB/s |" for m in mods])

# --------------------------------------------------------------------- documents
body = lambda path: re.sub(r"\A<!--.*?-->\n+", "", path.read_text())              # without the line that says what the file is
for src in sorted(PARTS.glob("*.in.md")):
    name = src.name.replace(".in.md", ".md")
    text = re.sub(r"^@@(\w+)@@$", lambda m: body(PARTS / f"{m[1].lower()}_section.md").rstrip("\n"), body(src), flags=re.M)
    fields = set(re.findall(r"\{\{([\w.]+)\}\}", text))
    assert fields <= set(F), f"{src.name}: unknown fields {sorted(fields - set(F))}"
    text = re.sub(r"\{\{([\w.]+)\}\}", lambda m: str(F[m[1]]), text).replace("](../", "](")
    (ROOT / "docs" / name).write_text(f"<!-- Made by tools/filldoc.py from docs/parts/{src.name}. Change the text there. -->\n\n{text}")
    print(f"docs/{name}: {len(fields)} fields filled")
