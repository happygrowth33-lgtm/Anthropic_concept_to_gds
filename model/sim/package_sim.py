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
    lag: int = 1                                    # records that a wave stays behind the one before
    parts: int = 1                                  # of a list of keys, computed on different rows at the same time
    ring: float = 0.5                               # of what a layer reads from flash
    slots: int = 128
    pins: int = 0
    tr: float = 2.0
    planes: int = 128
    link: float = 192.0
    least: float = 1.0                              # cycles per output of a tile at least
    writes: str = "pause"                           # when the flash writes: "", "pause", "spread" (on planes that some layers leave out), "any" (single pages at any moment), "any64" (64 at once)
    owed: float = 0.0                               # part of a step's writes that the step before has left for the pause before the first layer
    aside: int = 0                                  # planes left out for the writes, the same ones for `run` layers
    run: int = 2
    paging: str = ""                                # units of keys and values in flash: "", "wait", "ahead" (records.py)
    table: bool = True                              # with the matrices of the lookup tables, if the model has them
    retry: float = 0.0                              # part of the pages that need a second read
    skew: float = 0.0
    steps: int = 3
    part: int = 1                                   # 1: whole steps; else only one of so many layers of every kind is played and counts for the others
    layers: int = 0                                 # with `only`: how many
    seed: int = 1
    plans: tuple = ()                               # ((kind of layer, waves, lag, parts, scan parts), ...): how the chains of a kind are run
    only: str = ""                                  # only layers of this kind, one after the other
    more: tuple = ()                                # settings of the simulator itself


def load(c):
    m = mf.load(c.model)
    ops, order = mf.expand(m), mf.runs(m)
    head = dict(n="head", i=m["model"]["hidden"], o=m["model"]["vocab"], g=1, x=1, w=m["formats"].get("head", "bf16"), a="fp8", beside=False)
    ops["head"] = dict(HEAD, matrix=[head])
    if "table" in m:
        ops["table"] = dict(HEAD, matrix=[dict(g=1, w=m["formats"].get("table", "fp8"), a="fp8", beside=False, **{**y, "x": 1}) for y in m["table"]["matrix"]])
    return m, ops, order


def plan(c, key):
    """Waves, order and parts of a chain: found by trying (tune)."""
    if key[0] != "chain":
        return Plan()
    return next((Plan(*p[1:]) for p in c.plans if p[0] == key[-1]), Plan(c.waves, c.lag, c.parts))


def chains(c, m, ops, order):
    """Lines of all chains, the chain before and beside every layer of experts, names of the records."""
    q, e, dr = 1 + m["draft"]["tokens"], m["moe"], m["draft"]
    sums = 2 * e["input"] * HALVES * (1 - (1 - 1 / HALVES) ** e["choices"])
    known, lines, waves, lag, tags, before, beside, lead = {}, [], [], [], {}, [], [], []

    def make(key, fill):
        if key not in known:
            known[key] = len(known)
            x = Chain(m, ops, c.requests, c.ctx, sums, least=c.least, plan=plan(c, key), paging=c.paging)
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
        if "table" in m and c.table:                # Engram: the matrices behind the looked-up rows, for both of its modules at the start of the step
            x.set("table", q)
            for _ in range(m["table"]["matrix"][0].get("x", 1)):
                x.products("lookup tables", "table")

    pending = []
    for i, k in enumerate(order):
        pending.append(k)
        if ops[k]["experts"]:
            lead.append(-1 if before else make(("end",), end))
            before.append(make(("chain", *pending), layers(list(pending))))
            beside.append(make(("beside", k), lambda x: x.beside(k, q)) if any(y["beside"] for y in ops[k]["matrix"]) or c.paging == "ahead" else -1)
            pending = []
    assert not pending
    return lines, waves, lag, tags, before, beside, lead, q


def ceil(x):
    return math.ceil(x - 1e-9)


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
    kinds, pending = [], []
    for y in order:
        pending.append(y)
        if ops[y]["experts"]:
            kinds.append("+".join(pending)), pending.clear()
    many = {k: kinds.count(k) for k in kinds}
    if c.only:                                      # the last chain of that kind: M4 has another one with its dense layers before it
        i = max(i for i, k in enumerate(kinds) if k.split("+")[-1] == c.only)
        before, beside, lead, kinds = [before[i]] * (c.layers or 5), [beside[i]] * (c.layers or 5), [-1] * (c.layers or 5), [c.only] * (c.layers or 5)
    elif c.part > 1:                                # the first ones of every kind, in their order; the very first layer also has the end of a step in it
        keep = {k: max(ceil(n / c.part), min(n, 2 if k == kinds[0] else 1)) for k, n in many.items()}
        at = [i for i, k in enumerate(kinds) if kinds[:i].count(k) < keep[k]]
        before, beside, lead, kinds = ([x[i] for i in at] for x in (before, beside, lead, kinds))
    per, full = len(before), sum(many.values())
    fresh = 96 - c.pins
    stripes = fresh * sum(x["pages"])
    rows = 32 if e["act"] == "fp4" else 16
    k = dict(x, ne=96, pins=c.pins, rows=rows, part_slots=c.slots, ring=round(c.ring * stripes * 64), tr=c.tr * 1000, planes=c.planes, link=c.link, share=c.share / 256,
             tokens=c.requests * q, choices=e["choices"], experts=e["experts"], skew=c.skew, sum_bytes=2 * e["input"], per_step=per, seed=c.seed,
             waves=waves, lag=lag, order=before * c.steps, side=beside * c.steps, lead=lead * c.steps, retry=c.retry, aside=c.aside, aside_run=c.run)
    if c.writes:                                    # in the pauses: most of them lie before the first layer, so a shortened step has the writes of a whole one
        rate = duties(c, m, stripes, full, accept)
        k.update(per_read=rate * (full / per if c.writes == "pause" and not c.only else 1), owed=round(c.owed * rate * stripes * 4 * full) if c.writes == "pause" and not c.only else 0,
                 plan={"pause": 1, "spread": 3}.get(c.writes, 2), batch=64 if c.writes != "any" else 1)
    if c.retry or c.planes % 4 or c.writes in ("any", "any64"):
        k["nl"] = 4
    k.update(dict(c.more), **more)
    t0 = time.time()
    r = sim("package", lines="\n".join(lines) + "\n", **k)
    r["seconds"] = round(time.time() - t0, 1)
    r["case"], r["tags"] = c, list(tags)
    # steps from end to end. The first one starts with empty rings, which are full again long before its first layer
    ends = [0.0] + [r["end"][per * (i + 1) - 1] for i in range(c.steps)]
    r["layer_us"] = [b - a for a, b in zip([0.0] + r["end"], r["end"])]
    r["steps_us"] = [b - a for a, b in zip(ends, ends[1:])]
    if per < full and not c.only:                   # the layers that were left out
        left = {k: n - kinds.count(k) for k, n in many.items() if n > kinds.count(k)}
        rest = sum(n * statistics.mean(us for i, us in enumerate(r["layer_us"]) if i % per and kinds[i % per] == k) for k, n in left.items())
        r["steps_us"] = [us + rest for us in r["steps_us"]]
    r["step_us"] = statistics.mean(r["steps_us"])
    r["user"], r["per"] = accept / r["step_us"] * 1e6, per
    r["package"] = r["user"] * c.requests
    r["gap_us"] = [b - a for a, b in zip(r["start"], r["go"])]
    r["read_us"] = stripes * 16384 / c.link / 1000
    r["full"] = full
    r["kinds"], r["chain_of"] = kinds * c.steps, before * c.steps
    return r


def show(r):
    per, skip = r["per"], 0
    lay, gap = r["layer_us"][skip:], r["gap_us"][skip:]
    mid = lambda v: statistics.median(v)
    idle = [sum(x[i] for x in r["idle"][skip:]) / (len(lay) / per) for i in range(6)]
    print(f"{r['case'].model} {r['case'].ctx // 1024}K share {r['case'].share} waves {r['case'].waves} lag {r['case'].lag}: step {r['step_us'] / 1000:.2f} ms, {r['user']:.1f} tok/s user, {r['package']:.0f} package; "
          f"layer {mid(lay):.0f} us (read {r['read_us']:.0f}), gap {mid(gap):.0f}, first gap {gap[0]:.0f}; idle us per step ring {idle[0]:.0f} HBM {idle[1]:.0f} slots {idle[2]:.0f} planes {idle[3]:.0f}; "
          f"HBM {r['hbm_busy']:.2f} A {r['tile_a']:.2f} B {r['tile_b']:.2f} matrix {r['busy']['matrix']:.2f} lists {r['busy']['lists']:.2f} vector {r['busy']['vector']:.2f}; {r['seconds']} s", flush=True)


def row(r):
    """What is kept of a run."""
    c, per, skip = r["case"], r["per"], 0
    base, n = Case(model=c.model), len(r["end"]) - skip
    by, us = {}, r["end"][-1] - (r["end"][skip - 1] if skip else 0)
    for i in range(skip, len(r["end"])):
        by.setdefault(r["kinds"][i], []).append(i)
    first = [i for i in range(skip, len(r["end"])) if i % per == 0]
    lead = lambda i: r["lead"][i // per] if i % per == 0 and r["lead"] else 0
    mean = lambda v: round(statistics.mean(v), 1)
    read = r["read_us"] * c.link * 64 * 1e3 * r["full"]                # bytes of a step from flash
    return dict(model=c.model, ctx=c.ctx // 1024, requests=c.requests, seed=c.seed, steps=c.steps, layers_played=per, layers=r["full"],
                settings={k: v for k, v in vars(c).items() if v != getattr(base, k) and k not in ("model", "ctx", "requests", "seed", "steps", "layers", "part", "more")} | dict(c.more),
                tok_s_user=round(r["user"], 2), tok_s=round(r["package"]), step_ms=round(r["step_us"] / 1000, 2), steps_ms=[round(x / 1000, 2) for x in r["steps_us"]],
                tbs_used=round(read / r["step_us"] / 1e6 / 4, 3), of_read=round(r["read_us"] * r["full"] / r["step_us"], 4),
                end_ms=mean(r["lead"]) / 1000 if r["lead"] else None,
                kinds={k: dict(n=len(v) // c.steps, gap_us=mean([r["gap_us"][i] - lead(i) for i in v]), layer_us=mean([r["layer_us"][i] for i in v]),
                               layer_us_min=round(min(r["layer_us"][i] for i in v), 1), layer_us_max=round(max(r["layer_us"][i] for i in v), 1)) for k, v in by.items()},
                link_waits_us_per_layer=dict(zip(("ring full or activations not there", "HBM takes the words too slowly", "part slots", "planes"),
                                                 [round(sum(r["idle"][i][j] for i in range(skip, len(r["end"])) if i not in first) / max(1, n - len(first)), 1) for j in range(4)])),
                through_ring=round(r["hbm_bytes"]["ring_in"] / r["link_bytes"], 3), hbm_pins=r["hbm_busy"], tile_a=r["tile_a"], tile_b=r["tile_b"], busy=r["busy"], programmed_pages=r["programmed"],
                erased_blocks=r.get("erased", 0), copied_pages=r.get("copied", 0), simulated_ms=round(r["us"] / 1000, 1), seconds=r["seconds"])


def details(r):
    """Gaps by kind of layer, and how long the records take: from their release, from their first group."""
    per = r["per"]
    by = {}
    for i, k in enumerate(r["kinds"]):
        by.setdefault((k, r["chain_of"][i]), []).append((r["gap_us"][i] - (r["lead"][i // per] if i % per == 0 and r["lead"] else 0), r["layer_us"][i]))
    for (k, ch), v in by.items():
        g, l = zip(*v)
        print(f"  {k:28s} x{len(v):3d} gap {statistics.mean(g):7.1f} ({min(g):.0f} to {max(g):.0f})  layer {statistics.mean(l):7.1f}")
        print("     " + "; ".join(f"{r['tags'][t]} {a:.0f}/{b:.0f}" for c, t, a, b in r["records"] if c == ch))
    print("  end of a step", [round(x) for x in r["lead"]])


WAYS = [(4, 0, 1, 0), (4, 1, 1, 0), (4, 1, 2, 0), (2, 0, 2, 0), (2, 1, 1, 0), (1, 0, 1, 0)]


def tune(c, kind, shares, rings, ways=WAYS):
    """How layers of one kind run fastest: some in a row, the first one does not count."""
    for s in shares:
        for g in rings:
            for w in ways:
                r = run(replace(c, only=kind, steps=1, writes="", share=s, ring=g, plans=((kind, *w),)))
                lay = r["layer_us"][1:]
                print(f"{c.model} {c.ctx // 1024}K {kind}: layer {statistics.mean(lay):7.1f} +- {statistics.pstdev(lay) / len(lay) ** .5:4.1f} us, gap {statistics.mean(r['gap_us'][1:]):7.1f}, share {s}, ring {g}, waves, lag, parts, scan parts {w}", flush=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("cmd", nargs="?", default="try")
    a.add_argument("values", nargs="*", help="name=value of a case")
    z = a.parse_args()
    v = {}
    for x in z.values:
        n, y = x.split("=")
        v[n] = type(getattr(Case, n))(y) if hasattr(Case, n) else y if n in ("shares", "rings", "ways", "out", "name") else float(y)
    out, name = v.pop("out", ""), v.pop("name", "")
    case = replace(Case(), **{n: y for n, y in v.items() if hasattr(Case, n)}, more=tuple((n, y) for n, y in v.items() if not hasattr(Case, n)))
    if z.cmd == "tune":
        more = lambda n, f: [f(x) for x in v.get(n + "s", str(getattr(case, n))).split(",")]
        ways = [tuple(map(int, w.split("/"))) for w in v["ways"].split(",")] if "ways" in v else WAYS
        for kind in case.only.split(","):
            tune(replace(case, more=()), kind, more("share", int), more("ring", float), ways)
        sys.exit()
    r = run(case)
    show(r)
    if z.cmd == "case":                             # one row for results/package_sim.json
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(dict(name=name, **row(r))) + "\n")
    if z.cmd == "details":
        details(r)
