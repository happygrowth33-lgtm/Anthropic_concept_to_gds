#!/usr/bin/env python3
"""Whole steps of the real models on the package, simulated page by page: docs/notes/notes_package_sim.md."""
import argparse
import json
import math
import statistics
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
from core import ROOT, sim  # noqa: E402
from records import HALVES, Chain, Plan  # noqa: E402
from model.step import modelfile as mf  # noqa: E402

M4, V41F = "minimax-m4", "deepseek-v4.1-flash"
HEAD = dict(attend=[], scan=[], state=[], vec=dict(gate=0, act=0, add=0, mix=0), experts=False, grow=0.0)
# pages of the parts of an expert on one lane, its groups, words of a group (tb/m4.py; docs/hbf_layout.md)
EXPERT = {M4: dict(pages=[158, 79], grps=[20, 14], words=[504, 360], sum_w=4, sum_r=4), V41F: dict(pages=[48, 24], grps=[9, 10], words=[340, 153], sum_w=3, sum_r=3)}


@dataclass(frozen=True)
class Case:
    """One point: model, context, requests, and what differs from the base case of model/step/package.py."""
    model: str = M4
    ctx: int = 294912
    requests: int = 128
    share: int = 64                                 # part of HBM's time that attention is sure of, in 1/256
    waves: int = 4
    lag: int = 1
    ring: float = 0.5                               # of what a layer reads from flash
    slots: int = 128
    pins: int = 0
    tr: float = 2.0
    planes: int = 128
    link: float = 192.0
    least: float = 1.0                              # cycles per output of a tile at least
    writes: str = "pause"                           # when the flash writes: "", "pause", "spread", "any", "any64"
    aside: int = 0
    retry: float = 0.0                              # part of the pages that need a second read
    skew: float = 0.0
    steps: int = 3
    layers: int = 0                                 # 0: whole steps; else only so many layers of experts per step
    seed: int = 1
    more: tuple = ()                                # settings of the simulator itself


def load(c):
    m = mf.load(c.model)
    ops, order = mf.expand(m), mf.runs(m)
    head = dict(n="head", i=m["model"]["hidden"], o=m["model"]["vocab"], g=1, x=1, w=m["formats"].get("head", "bf16"), a="fp8", beside=False)
    ops["head"] = dict(HEAD, matrix=[head])
    return m, ops, order


def chains(c, m, ops, order):
    """Lines of all chains, the chain before and beside every layer of experts, names of the records."""
    q, e, dr = 1 + m["draft"]["tokens"], m["moe"], m["draft"]
    sums = 2 * e["input"] * HALVES * (1 - (1 - 1 / HALVES) ** e["choices"])
    known, lines, waves, lag, tags, before, beside, lead = {}, [], [], [], {}, [], [], []

    def make(key, fill):
        if key not in known:
            known[key] = len(known)
            x = Chain(m, ops, c.requests, c.ctx, sums, least=c.least, plan=Plan(c.waves, c.lag) if key[0] == "chain" else Plan())
            fill(x)
            lines.extend(x.lines(known[key], tags))
            waves.append(x.plan.waves), lag.append(x.plan.lag)
        return known[key]

    def layers(kinds):
        def fill(x):
            for i, k in enumerate(kinds):
                x.layer(k, q, i == 0)
        return fill

    def end(x):                                     # what lies between the last experts of a step and the first layer of the next one
        x.set("head", q), x.head(sums)
        n = dr["layers"]
        if "like" in dr:
            for _ in range(n):
                x.layer(dr["like"], dr["tokens"], False)
        else:
            x.set("head", dr["tokens"])
            for _ in range(4 * n):
                x.vector("draft, norm", x.D, 4 * x.D, x.D, x.D, x.D)
                x.counted("draft", dr["macs"] / n / 4, dr["weights"] / n / 4)
        x.set("head", dr["tokens"]), x.head()
        x.wait("control", 60000)

    pending = []
    for i, k in enumerate(order):
        pending.append(k)
        if ops[k]["experts"]:
            lead.append(-1 if before else make(("end",), end))
            before.append(make(("chain", *pending), layers(list(pending))))
            beside.append(make(("beside", k), lambda x: x.beside(k, q)) if any(y["beside"] for y in ops[k]["matrix"]) else -1)
            pending = []
    assert not pending
    return lines, waves, lag, tags, before, beside, lead, q


def duties(c, m, stripes, layers, accept):
    """Pages to program per page read: rewrites after 500,000 reads of a block of 1,024 pages, and new keys and values that go to flash."""
    read = stripes * 4 * layers
    new = c.requests * accept * (m.get("kv") or {}).get("flash", 0) / 4096 / 64
    return (read * 1024 / 500e3 + new) / read


def run(c, trace=False, **more):
    m, ops, order = load(c)
    lines, waves, lag, tags, before, beside, lead, q = chains(c, m, ops, order)
    e, x = m["moe"], EXPERT[c.model]
    accept, _ = mf.accepted(m)
    if c.layers:
        before, beside, lead = before[:c.layers], beside[:c.layers], lead[:c.layers]
    per = len(before)
    fresh = 96 - c.pins
    stripes = fresh * sum(x["pages"])
    rows = 32 if e["act"] == "fp4" else 16
    k = dict(x, ne=96, pins=c.pins, rows=rows, part_slots=c.slots, ring=round(c.ring * stripes * 64), tr=c.tr * 1000, planes=c.planes, link=c.link, share=c.share / 256,
             tokens=c.requests * q, choices=e["choices"], experts=e["experts"], skew=c.skew, sum_bytes=2 * e["input"], per_step=per, seed=c.seed,
             waves=waves, lag=lag, order=before * c.steps, side=beside * c.steps, lead=lead * c.steps, retry=c.retry, aside=c.aside)
    if c.writes in ("pause", "any", "any64"):
        k.update(per_read=duties(c, m, stripes, per, accept), plan=1 if c.writes == "pause" else 2, batch=64 if c.writes != "any" else 1)
    if c.retry or c.planes % 4 or c.writes in ("any", "any64"):
        k["nl"] = 4
    k.update(dict(c.more), **more)
    t0 = time.time()
    r = sim("package", lines="\n".join(lines) + "\n", **k)
    r["seconds"] = round(time.time() - t0, 1)
    r["case"], r["tags"] = c, list(tags)
    # steps from end to end, the first one starts with empty rings and is left out
    ends = [r["end"][per * (i + 1) - 1] for i in range(c.steps)]
    r["steps_us"] = [b - a for a, b in zip(ends, ends[1:])] or ends
    r["step_us"] = statistics.mean(r["steps_us"])
    r["user"], r["per"] = accept / r["step_us"] * 1e6, per
    r["package"] = r["user"] * c.requests
    r["layer_us"] = [b - a for a, b in zip([0.0] + r["end"], r["end"])]
    r["gap_us"] = [b - a for a, b in zip(r["start"], r["go"])]
    r["read_us"] = stripes * 16384 / c.link / 1000
    return r


def show(r):
    per, skip = r["per"], r["per"] if len(r["end"]) > r["per"] else 0
    lay, gap = r["layer_us"][skip:], r["gap_us"][skip:]
    mid = lambda v: statistics.median(v)
    idle = [sum(x[i] for x in r["idle"][skip:]) / (len(lay) / per) for i in range(6)]
    print(f"{r['case'].model} {r['case'].ctx // 1024}K share {r['case'].share} waves {r['case'].waves} lag {r['case'].lag}: step {r['step_us'] / 1000:.2f} ms, {r['user']:.1f} tok/s user, {r['package']:.0f} package; "
          f"layer {mid(lay):.0f} us (read {r['read_us']:.0f}), gap {mid(gap):.0f}, first gap {gap[0]:.0f}; idle us per step ring {idle[0]:.0f} HBM {idle[1]:.0f} slots {idle[2]:.0f} planes {idle[3]:.0f}; "
          f"HBM {r['hbm_busy']:.2f} A {r['tile_a']:.2f} B {r['tile_b']:.2f} matrix {r['busy']['matrix']:.2f} lists {r['busy']['lists']:.2f} vector {r['busy']['vector']:.2f}; {r['seconds']} s", flush=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("cmd", nargs="?", default="try")
    a.add_argument("values", nargs="*", help="name=value of a case")
    z = a.parse_args()
    v = {}
    for x in z.values:
        n, y = x.split("=")
        v[n] = type(getattr(Case, n))(y) if hasattr(Case, n) else float(y)
    case = replace(Case(), **{n: y for n, y in v.items() if hasattr(Case, n)}, more=tuple((n, y) for n, y in v.items() if not hasattr(Case, n)))
    show(run(case))
