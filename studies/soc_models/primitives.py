#!/usr/bin/env python3
"""Every model split into primitive operations, with the rates one die must deliver. Writes primitives.json.

Counts: per token and layer (average over the layers that have the primitive, and how many layers have it).
Rates: per die and microsecond, averaged over a step, at 114K tokens of context (or the longest the model has) and `requests`:
128, or what HBM holds, or the number that still uses 90 % of the flash bandwidth, whichever is smallest."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import modelfile as mf                                                  # noqa: E402
import perf                                                             # noqa: E402

DIES = 2
RULE = dict(rule="ring first")
STEPS = {**mf.STEPS, "router": 4}


def row(m, ctx=114400):
    ctx = min(ctx, m["model"]["context"])
    q = 1 + m["draft"]["tokens"]
    e, ops, sch = m.get("moe"), mf.expand(m), mf.runs(m)
    n = max(1, min(128, perf.plan(m, 1, ctx, RULE)["max_requests"]))
    if e and perf.plan(m, n, ctx, RULE)["util"] < 0.9:
        n = max(1, perf.most(m, ctx, RULE)[1])
    r = perf.plan(m, n, ctx, RULE)
    step = r["step_ms"] * 1e3                                           # us
    c = {k: mf.cost(o, m, ctx, q) for k, o in ops.items()}
    prim = {}

    def add(name, per_token, layers, unit, steps=1, per_request=False):
        """per_token: list over the layers of a step."""
        total = sum(per_token)
        if total:
            prim[name] = dict(per_token_layer=round(total / layers), layers=layers, unit=unit, rate_per_die_us=round(total * n * (1 if per_request else q) / step / DIES, 1))

    def each(f):
        v = [f(k) for k in sch]
        return v, sum(1 for x in v if x)
    add("matrix, FP8 or BF16 weights", *each(lambda k: c[k]["matrix"]), "MAC")
    add("shared expert, dense, beside the routed ones", *each(lambda k: c[k]["beside"]), "MAC")
    add("softmax attention", *each(lambda k: c[k]["attend"]), "MAC")
    add("exponentials", *each(lambda k: c[k]["exp"]), "scores")
    add("index scan, 4-bit keys", *each(lambda k: c[k]["scan_fp4"]), "MAC")
    add("index scan, 8-bit keys", *each(lambda k: c[k]["scan_fp8"]), "MAC")
    add("index scores into top-k", *each(lambda k: c[k]["scores"]), "scores")
    add("linear attention with a state", *each(lambda k: c[k]["state"]), "MAC")
    add("LM head", [m["model"]["hidden"] * m["model"]["vocab"]], 1, "MAC")
    add("sampling: logits looked at", [m["model"]["vocab"]], 1, "numbers")
    dr, c1 = m["draft"], {k: mf.cost(o, m, ctx, 1) for k, o in ops.items()}
    fp8 = lambda x: x["matrix"] + x["attend"] + x["state"] + x["scan_fp4"] + x["scan_fp8"] + x["beside"]
    if dr["kind"] == "mtp" and e:                                       # one more layer with experts, one token of every request after the other
        k, runs_ = [k for k in sch if ops[k]["experts"]][-1], q - 1
        prim["draft: one more layer with experts per drafted token"] = dict(per_token_layer=round(fp8(c1[k])), layers=runs_, unit="MAC", rate_per_die_us=round(n * runs_ * (fp8(c1[k]) + m["model"]["hidden"] * m["model"]["vocab"]) / step / DIES, 1))
    else:                                                               # a small model that drafts all tokens at once
        runs_ = dr.get("runs", q - 1)
        per = dr.get("macs", dr.get("layers", 5) * sum(fp8(c1[k]) for k in sch) / len(sch) + m["model"]["hidden"] * m["model"]["vocab"])
        prim["draft: a small model without streamed experts"] = dict(per_token_layer=round(per), layers=1, unit="MAC", rate_per_die_us=round(n * runs_ * per / step / DIES, 1))
    if e:
        add("routed experts, 4-bit weights", [e["choices"] * mf.expert(m) if ops[k]["experts"] else 0 for k in sch], sum(ops[k]["experts"] for k in sch), "MAC")
        add("expert activation function", [e["choices"] * e["width"] if ops[k]["experts"] else 0 for k in sch], sum(ops[k]["experts"] for k in sch), "numbers")
        add("expert inputs and results", [2 * e["choices"] * e["input"] if ops[k]["experts"] else 0 for k in sch], sum(ops[k]["experts"] for k in sch), "numbers")
        if e.get("expert_norm"):
            add("norm of every expert's result", [e["choices"] * e["input"] if ops[k]["experts"] else 0 for k in sch], sum(ops[k]["experts"] for k in sch), "numbers")
        add("router scores into top-k", [e["experts"] + e.get("zero", 0) if ops[k]["experts"] else 0 for k in sch], sum(ops[k]["experts"] for k in sch), "scores")
    for v in ("norm", "rope", "gate", "act", "add", "mix", "round"):
        add(f"vector: {v}", *each(lambda k: ops[k]["vec"].get(v, 0)), "numbers")
    t = m.get("table")
    if t:
        add("table lookups", [t["lookups"]], 1, "rows")
    # HBM traffic of a step for attention, TB/s over the step
    hbm = sum(c[k]["weights"] + n * (c[k]["read"] + c[k]["blocks"] + c[k]["state_bytes"]) for k in sch)
    steps = {v: sum(ops[k]["vec"].get(v, 0) for k in sch) * STEPS[v] for v in ("norm", "rope", "gate", "act", "add", "mix", "round")}
    if e:
        steps["router"] = STEPS["router"] * (e["experts"] + e.get("zero", 0)) * sum(ops[k]["experts"] for k in sch)
    lanes = {k: v * n * q / (step * 1e3) / DIES for k, v in steps.items()}
    gap = max(0.05, r.get("att_share", 1.0) * (r.get("util") or 1.0)) if e else 1.0      # share of the step in which blocking work runs
    return dict(model=m["model"]["name"], ctx=ctx, requests=n, tokens_per_step=n * q, step_ms=r["step_ms"], use=r.get("util"), gap_share=round(gap, 3), primitives=prim,
                hbm_tbs=round(hbm / step / 1e6, 2), lanes_mean={k: round(v, 1) for k, v in lanes.items()}, lanes_total=round(sum(lanes.values())), lanes_in_gap=round(sum(lanes.values()) / gap),
                fixed_blocks_lanes=round(sum(lanes[k] for k in ("norm", "rope", "round"))), other_lanes=round(sum(v for k, v in lanes.items() if k not in ("norm", "rope", "round"))),
                other_lanes_in_gap=round(sum(v for k, v in lanes.items() if k not in ("norm", "rope", "round")) / gap))


if __name__ == "__main__":
    models = [mf.load(f) for f in sorted((HERE / "models").glob("*.toml")) + sorted((HERE / "models/future").glob("*.toml"))]
    out = [row(m) for m in models]
    (HERE / "primitives.json").write_text(json.dumps(out, indent=1))
    names = []
    for r in out:
        names += [k for k in r["primitives"] if k not in names]
    print("rates per die and us, over all models: least, most, model with the most")
    for k in names:
        v = [(r["primitives"][k]["rate_per_die_us"], r["primitives"][k]["per_token_layer"], r["model"]) for r in out if k in r["primitives"] and not r["model"].startswith("Future")]
        m4 = [x for x in v if x[2] == "MiniMax M4"]
        print(f"{k:45s} {len(v):3d} models  {min(v)[0]:14,.1f} {max(v)[0]:14,.1f}  {max(v)[2]:28s} M4 {m4[0][0] if m4 else 0:14,.1f}   per token-layer {min(x[1] for x in v):,} .. {max(x[1] for x in v):,}")
    print("vector lanes per die at one step per lane and ns")
    for r in out:
        print(f"{r['model']:46s} n {r['requests']:4d} step {r['step_ms']:7.2f} ms use {r['use']} gap {r['gap_share']:.2f}  mean {r['lanes_total']:5d}  in gap {r['lanes_in_gap']:5d}  without norm/rope/round: mean {r['other_lanes']:5d} in gap {r['other_lanes_in_gap']:5d}   {r['lanes_mean']}")
