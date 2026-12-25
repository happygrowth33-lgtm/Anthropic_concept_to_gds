#!/usr/bin/env python3
"""Fill the two design documents from the result files, so that no number is typed by hand where a file has it.

  python tools/filldoc.py         docs/parts/npu_hbf_design.in.md -> docs/npu_hbf_design.md
                                  docs/parts/hbf_sg3_plan.in.md   -> docs/hbf_sg3_plan.md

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
BASE = dict(hbf=4, hbm=8, f8=2.5, n=128, nand="2us", ctx=294, split=0)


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
    # what the ring can take in while attention runs, GB/s per channel; and the read speed that is lost, in %
    (gaps, *rest), kw = handed_over(model)
    take = sorted(round(s * kw["hbm"][1] / 1e3) for s in kw["share"][:m.layers])
    few = [x for x in take if x < 0.8 * take[len(take) // 2]]
    F |= {f"{key}.ring": f"{take[len(few)]} to {take[-1]}" if few else take[0], f"{key}.ring_few": take[0], f"{key}.few": len(few)}
    lost = lambda some=lambda i: False, share=True: 100 * (1 - pm.channel(
        [gaps[3] if some(i % m.layers) else g for i, g in enumerate(gaps)], *rest,
        **kw | dict(share=[kw["share"][3] if some(i % m.layers) else s for i, s in enumerate(kw["share"])] if share else None))["util"])
    end, scan = lambda i: i == 0, lambda i: model == "v41f" and i in (2, 8, 14, 20)
    F |= {f"{key}.lost": f"{lost():.1f}", f"{key}.lost_end": f"{lost() - lost(end):.1f}", f"{key}.lost_scan": f"{lost() - lost(scan):.1f}",
          f"{key}.lost_hbm": f"{lost() - lost(share=False):.1f}"}
    assert lost(lambda i: end(i) or scan(i), False) < 0.1, "the three reasons in the text do not explain the whole loss"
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
big, quick = both(hbf=6, hbm=6, f8=10.0), both(hbf=8, hbm=4, f8=5.0, n=64)
F["table.config"] = "\n".join([
    "| Configuration (tR 2 µs, 128 requests) | M4: tok/s per user / in total | M4: HBF utilization | M4: power | V4.1-Flash: tok/s per user / in total | V4.1-Flash: HBF utilization | Interposer |",
    "|---|---|---|---|---|---|---|",
    line("**Base: 4 HBF, 8 HBM4, 2.5 PFLOPS**", *both()),
    line("Base, tR 3 µs", *both(nand="3us")),
    line("Base, reading only up to the heat limit", *both(nand="heat")),
    line("Base, experts pinned in spare HBM", *both(split=1)),
    line("6 HBF, 6 HBM4, 10 PFLOPS", *big),
    line("8 HBF, 4 HBM4, 5 PFLOPS, 64 requests", *quick)])
u = sorted(100 * r["util"] for r in big + quick)
small = pick(model="v41f", **BASE | dict(hbf=1, hbm=2))
F |= {"big.util": f"{u[0]:.0f} to {u[-1]:.0f}", "big.mm2": num(max(r["interposer"] for r in big + quick)),
      "small.user": small["tok_s_user"], "small.watt": num(small["memory_watt"])}

# ------------------------------------------------------------------------ power
b, c = both()
strips = [pick(lay, block="noc_wire", variant=v) for v in ("L400", "L1000")]
busy = [(d["power_busy_mw"] - d["power_idle_mw"]) * d["clock_ps"] / 1e3 for d in strips]      # at 1 GHz
wire = (busy[1] - busy[0]) / (128 * 0.6)                                                      # 128 lines, 0.6 mm more of them
why = dict(hbf=("HBF reads", "8 pJ/bit ([2607.10186](https://arxiv.org/abs/2607.10186)). Published values: 6.1 to 20"),
           ucie=("UCIe", "0.3 pJ/bit ([2510.06513](https://arxiv.org/abs/2510.06513))"),
           hbm=("HBM4", f"Calculated from the commands counted in the controller test: writes {pm.HBM['pj_write']:.1f}, reads {pm.HBM['pj_read']:.1f} to {pm.HBM['pj_block']:.1f} pJ/bit, {64 * pm.HBM['rest_w']:.1f} W per stack at rest. Compute die side: 0.9 pJ/bit"),
           fp4=("FP4 units", "7 nm place and route. Includes the power of idle rows"), fp8=("FP8 units", "7 nm place and route. Includes the power of idle rows"),
           wires=("Wiring on the compute dies", f"{wire:.3f} pJ/bit/mm, from 7 nm place and route"))
F["table.power"] = "\n".join(["| Item | M4 | V4.1-Flash | Basis |", "|---|---|---|---|"]
                             + [f"| {why[k][0]} | {num(b['watt'][k])} W | {num(c['watt'][k])} W | {why[k][1]} |" for k in why]
                             + [f"| **Total** | **{num(b['memory_watt'])} W** | **{num(c['memory_watt'])} W** | |"])
F |= {"wire.lit": " to ".join(num(round(b["wire_tbit_mm"] * pj, -1)) for pj in (0.15, 0.25)), "wire.times": f"{0.15 / wire:.0f} to {0.25 / wire:.0f}"}

# ------------------------------------------ area and clock of the circuits: 7 nm, typical corner
cases = load("ucie_adapter_link_bandwidth")["cases"]                               # protocol layer and adapter are circuits, the PHY is a model
read = lambda name: f"{cases[name]['read_GBps']:.1f}"
F["link.read"] = read("read_bursts_4_ports")
area, clock = lambda um2: f"{um2:,.0f} µm²", lambda ps: f"{1e6 / ps:,.0f} MHz"
for key, d in dict(lane=pick(lay, block="hbf_rd_lane", node="asap7"), fp4=pick(lay, block="pe_row_fp4", node="asap7", variant="cg_hard"),
                   fp4first=pick(lay, block="pe_row_fp4", node="asap7", variant=None), fp8=pick(lay, block="fp8_row", node="asap7")).items():
    F |= {f"{key}.area": area(d["die_um2"]), f"{key}.clock": f"{d['fmax_mhz_TT']:,} MHz", f"{key}.slow": f"{d['fmax_mhz_SS']:,} MHz"}
attn, vec, crc = load("attn_synth"), load("vec_synth")["units"].values(), load("ucie_adapter_synth")
F |= {"attn.area": f"{attn['tile_of_128_rows']['logic_um2'] / 1e6:.2f} mm²", "attn.clock": clock(attn["tile_of_128_rows"]["slowest_module_ps"]),
      "vec.area": f"{min(v['area_um2'] for v in vec):,.0f} to {area(max(v['area_um2'] for v in vec))}", "vec.clock": clock(max(v["min_period_ps"] for v in vec)),
      "adapter.area": area(crc["area_um2"]), "adapter.clock": clock(crc["min_period_ps"]), "adapter.ram": f"{crc['calculated']['retry_ram_bits'] / 1e3:.0f} kbit"}
use = float(re.search(r"^FP8_USE = ([\d.]+)", (ROOT / "model/explore.py").read_text(), re.M)[1])
fp8 = BASE["f8"] / (64 * 2e-6 * use)                                                          # rows: 64 multipliers, 1 GHz, PFLOPS
mhz = pick(lay, block="fp8_row", node="asap7")["fmax_mhz_SS"]                                  # the slowest block of the final versions, slow corner
carries = float(F["link.read"]) * mhz / 1e3                                                   # GB/s of a link circuit at this clock: one flit per cycle
F |= {"slow.mhz": mhz, "slow.link": f"{carries:.0f}", "slow.need": f"{1e3 * pm.LINK / 1e3 / float(F['link.read']):.0f}"}
F |= {f"{key}.slow": f"{pm.package(k, ctx=294, f8=BASE['f8'] * mhz / 1e3, link=1e3 * carries)['tok_s_user']:.1f}" for key, k in (("m", "m4"), ("v", "v41f"))}
F |= {"fp4.stack_mm2": f"{b['fp4_mm2'] / BASE['hbf']:.0f}", "fp4.all_mm2": num(b["fp4_mm2"]),
      "fp8.mm2": num(fp8 * pick(lay, block="fp8_row")["die_um2"] / 1e6), "fp8.rows": num(fp8), "fp8.use": f"{100 * use:.0f}"}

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
