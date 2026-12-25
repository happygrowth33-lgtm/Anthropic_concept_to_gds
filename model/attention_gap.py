#!/usr/bin/env python3
"""Read speed of a stack when attention holds up every layer, not only some layers of a short run.

  python model/attention_gap.py      table, results/attention_gap.json

The RTL runs have four or eight short layers, and nothing holds up the first one. So attention takes less of such a run than of
a whole step, and without HBM the runs come out several percent too fast. Here the channel model of package_model.py goes through
the same cases with layers of real size, each with its gap: the first 24 let it settle, the next 24 count.

gap     how long the tokens of a layer keep its weights waiting, as a share of the time it takes to read a whole layer
pinned  share of the experts that stay in HBM; ring: room for that share of what is read of a layer
gbs     read from HBF by one channel; tbs: experts computed per stack, those from HBM included. rtl_*: the short run
hbm_gbs what HBM gives the ring per channel. The RTL runs have a fixed rate all the time. The rows with case "base" have the base configuration at
        294K tokens: while attention runs, HBM gives the ring only what attention leaves, here in the layer where that is least
"""
import json
from pathlib import Path

import package_model as pm

RES = Path(__file__).resolve().parent.parent / "results"
RUNS = ("gap_a", "gap_b", "hbm", "v41f", "res_v41f_none", "res_v41f", "res_v41f_half")
EXPERTS, SETTLE = 96, 24                 # experts of a layer on one of four stacks


def row(name, r):
    m, pinned = pm.MODELS[r["model"]], r.get("res", 0) / r["experts"]
    gap, ring = r["att"] * (1 - pinned), r["ring_mb"] * 1e6 / (r["layer_us"] * pm.LINK)      # the runs count from what is read
    pins, layer_us = round(EXPERTS * pinned), EXPERTS * sum(m.size) / pm.LINK
    ring_b = ring * layer_us * (1 - pinned) * pm.LINK
    got = pm.channel([gap * layer_us] * (2 * SETTLE), EXPERTS, bool(r["stage"]), hbm=r["hbm_gbs"] * 1e3, ring=ring_b, dt=layer_us / 1000,
                     warm=SETTLE, m=m, pins=pins)["util"] * pm.LINK / 1e3
    tbs = lambda gbs: round(gbs / (1 - pinned) * pm.CH / 1e3, 2)
    return dict(model=r["model"], gap=round(gap, 3), pinned=round(pinned, 3), stage=r["stage"], hbm_gbs=r["hbm_gbs"], ring=round(ring, 2), gbs=round(got, 1), tbs=tbs(got),
                rtl_gbs=r["hbf_gbs"], rtl_tbs=tbs(r["hbf_gbs"]), rtl_layers=r["layers"], rtl_experts=r["experts"], rtl_file=f"results/{name}.json", rtl_case=r["case"])


def base(model, gap, ring=0.5):
    ctx = 294
    p, m = pm.package(model, ctx=ctx, ring=ring), pm.MODELS[model]
    read, write = (pm.HBM[k] * p["hbm_tbs"] * 1e6 / p["stacks"] / pm.CH for k in ("read", "write"))
    layer_us = EXPERTS * sum(m.size) / pm.LINK
    got = pm.channel([gap * layer_us] * (2 * SETTLE), EXPERTS, hbm=(read, write), share=[p["hbm_ch_gbs"] * 1e3 / write] * (2 * SETTLE),
                     ring=ring * layer_us * pm.LINK, dt=layer_us / 1000, warm=SETTLE, m=m)["util"] * pm.LINK / 1e3
    return dict(model=model, case="base", ctx=ctx, gap=gap, pinned=0.0, stage=1, hbm_gbs=p["hbm_ch_gbs"], ring=ring, gbs=round(got, 1), tbs=round(got * pm.CH / 1e3, 2))


if __name__ == "__main__":
    rows = [row(n, r) for n in (f"m4_ROWS2_HA_W17_{k}" for k in RUNS) for r in json.loads((RES / f"{n}.json").read_text())]
    rows += [base("m4", 0.235), base("v41f", 0.18)]
    for r in rows:
        print(f"{r['model']:5s} gap {r['gap']:5.3f}  pinned {r['pinned']:5.3f}  {'through' if r['stage'] else 'without'} HBM {r['hbm_gbs']:3d} GB/s, ring {r['ring']:4.2f}"
              f"   {r['gbs']:6.1f} GB/s, {r['tbs']:.2f} TB/s   " + (r["case"] if "case" in r else f"RTL, {r['rtl_layers']} layers of {r['rtl_experts']:2d} experts: {r['rtl_gbs']:6.1f} GB/s, {r['rtl_tbs']:.2f} TB/s"))
    (RES / "attention_gap.json").write_text("[" + ",\n ".join(json.dumps(r) for r in rows) + "]\n")
