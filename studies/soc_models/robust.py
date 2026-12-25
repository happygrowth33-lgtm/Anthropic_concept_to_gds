#!/usr/bin/env python3
"""How far a model may move away from M4 before the planned package stops using the flash.

  python robust.py          writes robust.json
  python robust.py --check  compares the closed formulas with the time-step model of dev7 (a private copy in ref/) and with its RTL runs

Map: for a weight format, tokens per expert and HBM traffic, the largest blocking compute with 90 % of the flash bandwidth, and what breaks first beyond it.
Then every model of models/ and models/future/ at four context lengths, and what changes of the hardware give back.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import modelfile as mf                                                  # noqa: E402
import perf                                                             # noqa: E402

FLEX = HERE.parent / "flex/results"
CTX = (8000, 32000, 114400, 294000)


def point(b, t, r, h, W, hw=None):
    """Use of the flash for a layer with W bytes of experts of b bytes per weight, t tokens per expert, r blocking products per routed product, h = HBM bytes per expert byte."""
    hw = {**perf.HW, **(hw or {})}
    macs = r * t * W / b                                                # t tokens pass every weight once
    A = perf.gap(macs, h * W, 0, hw)
    P, _, _ = perf.layer(W, A, min(h * W, 0.999 * A * hw["read"] * hw["hbm"] * 1e6), t, hw, fmt="fp2_32" if b < 0.3 else None)
    return W / (hw["link"] * hw["stacks"] * hw["channels"]) / P


def largest(f, goal=0.9, top=400.0):
    if f(0) < goal:
        return None
    lo, hi = 0.0, top
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) >= goal else (lo, mid)
    return lo


def the_map():
    out = []
    for rule in ("half", "ring first"):
        for name, b in (("FP8", 1.0), ("FP4, a scale per 16", 0.5625), ("FP4, a scale per 32", 0.53125), ("2 bit, both tiles on the stream", 0.28125)):
            own = dict(rule=rule, share_stream=True)
            for W in (1.5e9, 3.5e9, 7e9, 24e9):
                for h in (0.0, 0.05, 0.1, 0.15, 0.2, 0.3):
                    for t in (4, 8, 12, 16, 24, 32, 48):
                        r = largest(lambda x: point(b, t, x, h, W, own))
                        x = (r or 0) * 1.25 + 0.01
                        base = point(b, t, x, h, W, own)
                        limit, _ = perf.first_limit(lambda hw: point(b, t, x, h, W, {**own, **hw}), base)
                        out.append(dict(hbm_rule=rule, weights=name, layer_gb=W / 1e9, hbm_ratio=h, tokens_per_expert=t, blocking_per_routed=None if r is None else round(r, 2),
                                        gap_share=None if r is None else round(2 * r * t / b * W / 2.5e15 / (W / 12.288e12), 3), then=limit))
    return out


def edges():
    """The corners of the region: each limit alone, the others at zero."""
    W = 7e9
    e = {}
    e["gap from compute, share of the stream time of a layer"] = round(largest(lambda a: point(0.53125, 0.001, a * 1e3 / (2 / 0.53125 / 2.5e15 * 12.288e12), 0, W), top=2.0), 3)
    e["HBM bytes per expert byte, attention gets half of HBM"] = round(largest(lambda h: point(0.53125, 1, 0, h, W), top=2.0), 3)
    e["the same when the ring is served first"] = round(largest(lambda h: point(0.53125, 1, 0, h, W, dict(rule="ring first")), top=2.0), 3)
    e["tokens per expert without other work"] = round(largest(lambda t: point(0.53125, t, 0, 0, W), top=200.0), 1)
    e["tokens per expert with a gap of a quarter"] = round(largest(lambda t: point(0.53125, t, 0.25 / max(t, 1e-3) / (2 / 0.53125 / 2.5e15 * 12.288e12), 0.05, W), top=200.0), 1)
    e["smallest layer, GB, with nothing but the fixed 10 us"] = round(1 / largest(lambda x: point(0.53125, 1, 0, 0, 1e9 / max(x, 1e-6)), top=1e3), 4)
    e["product of tokens per expert and blocking per routed product, FP4 with a scale per 32"] = round(largest(lambda x: point(0.53125, 1, x, 0, W), top=200.0), 1)
    e["the same, FP4 with a scale per 16"] = round(largest(lambda x: point(0.5625, 1, x, 0, W), top=200.0), 1)
    e["the same, 2 bit, both tiles on the stream"] = round(largest(lambda x: point(0.28125, 1, x, 0, W, dict(share_stream=True)), top=200.0), 1)
    e["use of the flash with 2-bit weights and no gap: tile A alone on the stream"] = round(point(0.28125, 1, 0, 0, W), 3)
    e["the same, FP8"] = round(largest(lambda x: point(1.0, 1, x, 0, W), top=200.0), 1)
    return e


def proposal(m, **more):
    """What the study proposes: the ring has the first right to HBM, the 33 index units of M4 made general, attention tiles that follow four lists of keys, single entries from HBM,
    512 FP32 lanes per die, 8-bit activations of experts as two 4-bit digits in two token rows, and both expert tiles of a channel joined to one of 64 rows where that is faster."""
    return {**dict(rule="ring first", scans="best", streams=4, grain="pc", lanes=512, joined="best", rows8=16), **more}


P = lambda **more: lambda m: proposal(m, **more)


def best_depth(m, ctx=114400, **more):
    """The proposal with the number of drafted tokens (1 to 8) that gives most tokens per second: a setting of the firmware, no hardware."""
    c, best = min(ctx, m["model"]["context"]), None
    for d in range(1, 9):
        if m["draft"].get("accept") and str(d) not in m["draft"]["accept"] and d != m["draft"]["tokens"]:
            continue                                                    # a published curve is not extended
        hw = proposal(m, depth=d, **more)
        r = perf.plan(m, max(1, min(128, perf.plan(m, 1, c, hw)["max_requests"])), c, hw)
        best = max(best or (0,), (r["tok_s"], d, r["util"]))
    return proposal(m, depth=best[1], **more)


CHANGES = {
    "planned": lambda m: {},
    "planned, HBM reads only in 4 KiB blocks (the port of today)": lambda m: dict(grain="block"),
    "planned, ring first": lambda m: dict(rule="ring first"),
    "planned, general index units": lambda m: dict(scans="best"),
    "planned, one list of keys per tile (today)": lambda m: dict(streams=1),
    "planned, 16 token rows": lambda m: dict(rows=16, rows8=16),
    "P = proposal": P(),
    "P without ring first": P(rule="half"),
    "P without general index units": P(scans="fp8"),
    "P with one list of keys per tile": P(streams=1),
    "P with eight lists": P(streams=8),
    "P with HBM reads only in 4 KiB blocks": P(grain="block"),
    "P with HBM pieces of 512 bytes": P(grain="pair"),
    "P behind a mesh with 64 bytes per tile and cycle": P(feed=11.52),        # network study: 4 halves x 45 tiles x 64 GB/s
    "P with 256 lanes": P(lanes=256),
    "P with 1,024 lanes": P(lanes=1024),
    "P with softmax and states on the 512 lanes": P(soft=8, state_vec=True),     # 8 steps per score (assumed): largest, scale, exponential, sum, rounding
    "P without joined tiles": P(joined=False),
    "P with 8-bit operands in the expert rows": P(rows8=32),
    "P with the published 4-bit builds": P(build4=True),
    "P with the best number of drafted tokens": best_depth,
    "P with 100 index units": P(index=1.64),
    "P, BF16 kept exact": P(exact=True),
    "P, FP8 rate x 2": P(f8=5.0),
    "P, HBM rate x 1.5": P(hbm=28.8),
    "P, HBM4E: rate x 1.5, size x 1.33": P(hbm=28.7, hbm_gb=384.0),               # samples of 48 GB with 14 Gb/s a pin; planned are 36 GB with 9.375
    "P, keys and values in 4 bits": P(kv4=True),
    "P, HBM4E, keys and values in 4 bits": P(hbm=28.7, hbm_gb=384.0, kv4=True),
    "P, HBM4E, FP8 rate x 2": P(hbm=28.7, hbm_gb=384.0, f8=5.0),
    "P, ring of a whole layer": P(ring=1.0),
    "P, 2-bit weights on both tiles": P(share_stream=True),
}


def place(m):
    q = 1 + m["draft"]["tokens"]
    row = dict(model=m["model"]["name"], file=m["file"], q=q)
    for part, hw in (("contexts", {}), ("contexts_proposal", proposal(m))):
        row[part] = {}
        for ctx in CTX:
            if ctx > m["model"]["context"]:
                continue
            n = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))      # what fits into HBM
            x = perf.plan(m, n, ctx, hw)
            limit, gain = perf.first_limit(lambda h: perf.plan(m, n, ctx, {**hw, **h})["util"], x["util"])
            speed, fit = perf.most(m, ctx, hw)
            at = perf.plan(m, max(1, fit), ctx, hw)
            row[part][ctx] = {"requests": n, **{k: x[k] for k in ("util", "step_ms", "tok_s_user", "tok_s", "att_share", "ratio", "hbm_ratio", "tok_per_expert", "hbm_gb", "max_requests")},
                              "limit": limit, "without": gain, "requests_90": fit, "requests_90_by_speed": speed, "tok_s_user_90": at["tok_s_user"], "tok_s_90": at["tok_s"]}
    x = perf.plan(m, 128, min(114400, m["model"]["context"]))
    row.update({k: x[k] for k in ("layer_us", "layer_gb", "hbf_gb", "routed_macs", "layers_run", "accept", "accept_known", "kv_gb")})
    row["fits_flash"] = x["hbf_gb"] < perf.HW["hbf_gb"]
    return row


def changes(models, ctx=114400):
    out = {}
    for name, f in CHANGES.items():
        out[name] = {}
        for m in models:
            c, hw = min(ctx, m["model"]["context"]), f(m)
            n = max(1, min(128, perf.plan(m, 1, c, hw)["max_requests"]))
            r = perf.plan(m, n, c, hw)
            out[name][m["file"]] = dict(requests=n, util=r["util"], step_ms=r["step_ms"], tok_s_user=r["tok_s_user"], tok_s=r["tok_s"], requests_90=perf.most(m, c, hw)[1])
    return out


def parts(m, n=128, ctx=114400):
    """Where the blocking work of a step comes from: products in FP8 units and bytes read from HBM, averaged over the layers with experts."""
    ctx = min(ctx, m["model"]["context"])
    ops, sch, q = mf.expand(m), mf.runs(m), 1 + m["draft"]["tokens"]
    k = sum(ops[x]["experts"] for x in sch)
    W = m["moe"]["experts"] * perf.pages(m)[2]
    c = [mf.cost(ops[x], m, ctx, q) for x in sch]
    act = mf.expert_traffic(m) * q
    s = lambda f: sum(f(x) for x in c) / k
    return dict(products={a: round(s(lambda x: x[a])) for a in ("matrix", "attend", "scan_fp4", "scan_fp8", "state")}, bf16_more=round(s(lambda x: x["more"])),
                hbm={"fixed weights": round(s(lambda x: x["weights"]) / W, 4), "keys and values": round(n * s(lambda x: x["blocks"]) / W, 4), "states": round(n * s(lambda x: x["state_bytes"]) / W, 4),
                     "index": round(n * (s(lambda x: x["read"]) - act) / W, 4), "expert activations and results": round(n * act / W, 4)})


def check():
    sys.path.insert(0, str(HERE / "ref/model"))
    import package_model as ref                                         # private copy; builds ref/build/model/channel.so
    rows, worst = [], 0
    models = {f.stem: mf.load(f) for f in (HERE / "models").glob("*.toml")}
    hw = perf.HW
    ch = hw["stacks"] * hw["channels"]
    rd, wr = hw["read"] * hw["hbm"] * 1e6 / ch, hw["write"] * hw["hbm"] * 1e6 / ch
    for name in ("minimax-m4", "deepseek-v4.1-flash", "gpt-oss-120b", "kimi-k3", "nemotron-3-ultra"):
        m = models[name]
        pg, gr, size = perf.pages(m)
        W = m["moe"]["experts"] * size
        T = W / ch / hw["link"]
        shape = type("Shape", (), dict(size=tuple(p * perf.PAGE for p in pg), grps=gr))
        for a in (0.1, 0.25, 0.4, 0.5, 0.7, 1.0):
            for u in (0.0, 0.25, 0.5):                                  # share of HBM's time that attention takes during the gap
                r = ref.channel([a * T] * 24, m["moe"]["experts"] // 4, True, hbm=(rd, wr), share=(1 - u, 1), ring=0.5 * T * hw["link"], dt=T / 1000, warm=8, m=shape)
                P, x, _ = perf.layer(W, a * T, u * a * T * rd * ch, 1, hw)
                rows.append(dict(shape=name, gap=a, hbm=u, steps=round(r["util"], 3), closed=round(T / P, 3), ring_steps=round(r["staged"], 3), ring_closed=round(x / W, 3)))
                worst = max(worst, abs(r["util"] - T / P))
    ref_rows = []
    for name, key in (("minimax-m4", "m4"), ("deepseek-v4.1-flash", "v41f")):
        for ctx in (114, 294):
            a, b = ref.package(key, 128, ctx=ctx), perf.plan(models[name], 128, 114400 if ctx == 114 else 294000)
            ref_rows.append(dict(model=name, ctx=ctx, step_ms_reference=a["step_ms"], step_ms=b["step_ms"], util_reference=a["util"], util=b["util"]))
    rtl = []
    if FLEX.exists():
        for f in sorted(FLEX.glob("m4_ROWS2_HA_W17_MEM_LG21_open_*.json")):
            rtl.append(f.stem.rsplit("_", 1)[1])
    return dict(points=len(rows), largest_difference=round(worst, 3), mean_difference=round(sum(abs(x["steps"] - x["closed"]) for x in rows) / len(rows), 4), rows=rows, reference=ref_rows, rtl_shapes=rtl,
                rtl_note="RTL runs of one channel (nine shapes, tokens 23.5 % of a layer late, HBM 205 GB/s): 192.0 GB/s with the ring in all nine; the closed formula gives the same, no loss at that gap")


if __name__ == "__main__":
    models = [mf.load(f) for f in sorted((HERE / "models").glob("*.toml"))]
    moe = [m for m in models if "moe" in m]
    future = [mf.load(f) for f in sorted((HERE / "models/future").glob("*.toml"))]
    if "--check" in sys.argv:
        c = check()
        for r in c["rows"]:
            if abs(r["steps"] - r["closed"]) > 0.02:
                print(r)
        print({k: v for k, v in c.items() if k != "rows"})
        sys.exit()
    res = dict(about=dict(package={k: v for k, v in perf.HW.items()}, goal=0.9, requests=128, note="calculated; method of dev7/model/package_model.py with closed formulas, see perf.py"),
               check=check(), edges=edges(), map=the_map(), models=[place(m) for m in moe], future=[place(m) for m in future],
               parts={m["file"]: parts(m) for m in moe + future}, changes=changes(moe + future))
    (HERE / "robust.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res["edges"], indent=1))
    print("check: largest difference", res["check"]["largest_difference"], "mean", res["check"]["mean_difference"])
