#!/usr/bin/env python3
"""Whole steps of the real models on the package, simulated page by page: docs/notes/notes_package_sim.md.

    python3 model/sim/package_sim.py table      all cases into results/package_sim.json (about 7 minutes of a processor; one case: name=CASE_WITH_UNDERSCORES model=... seed=...)
    python3 model/sim/package_sim.py show       the table calculated / simulated / difference
    python3 model/sim/package_sim.py trace      the time line of one step into results/package_sim_trace.json
"""
import argparse
import fcntl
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
# pages of the parts of an expert on one lane, its groups, words of a group (tb/m4.py, docs/design/hbf_channel.md)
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
    tail: int = 1                                   # waves of the end of a step: output matrix and draft model
    ring: float = 0.5                               # of what a layer reads from flash
    slots: int = 128
    pins: int = 0
    tr: float = 2.0
    planes: int = 128
    link: float = 192.0
    cool: float = 0.0                               # GB/s that a channel reads on average at most, but at full speed in between; 0: no limit
    least: float = 1.0                              # cycles per output of a tile at least
    writes: str = "pause"                           # when the flash writes: "", "pause", "spread" (on planes that some layers leave out), "any" (single pages at any moment), "any64" (64 at once)
    owed: float = 0.0                               # part of a step's writes that the step before has left over
    aside: int = 0                                  # planes left out for the writes, the same ones for `run` layers
    run: int = 2
    paging: str = ""                                # units of keys and values in flash: "", "wait", "ahead" (records.py)
    latency: float = 470                            # ns from the end of a record to the start of the next one, beside the ways that are simulated (records.py)
    control: float = 60                             # us of the controller between two steps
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
        return Plan(c.tail, int(c.tail > 1), 1) if key[0] == "end" else Plan()
    return next((Plan(*p[1:]) for p in c.plans if p[0] == key[-1]), Plan(c.waves, c.lag, c.parts))


def chains(c, m, ops, order):
    """Lines of all chains, the chain before and beside every layer of experts, names of the records."""
    q, e, dr = 1 + m["draft"]["tokens"], m["moe"], m["draft"]
    sums = 2 * e["input"] * HALVES * (1 - (1 - 1 / HALVES) ** e["choices"])
    known, lines, waves, lag, tags, before, beside, lead = {}, [], [], [], {}, [], [], []

    def make(key, fill):
        if key not in known:
            known[key] = len(known)
            x = Chain(m, ops, c.requests, c.ctx, sums, least=c.least, plan=plan(c, key), paging=c.paging, latency=c.latency)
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
        x.wait("control", 1000 * c.control)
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


def run(c, **more):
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
    k = dict(x, ne=96, pins=c.pins, rows=rows, part_slots=c.slots, ring=round(c.ring * stripes * 64), tr=c.tr * 1000, planes=c.planes, link=c.link, cool=c.cool, share=c.share / 256,
             tokens=c.requests * q, choices=e["choices"], experts=e["experts"], skew=c.skew, sum_bytes=2 * e["input"], per_step=per, seed=c.seed,
             waves=waves, lag=lag, order=before * c.steps, side=beside * c.steps, lead=lead * c.steps, retry=c.retry, aside=c.aside, aside_run=c.run, latency=c.latency)
    if c.writes:                                    # owed = 1: the layers leave no pause, so a shortened step has the writes of a whole one before its first layer
        rate = duties(c, m, stripes, full, accept)
        k.update(per_read=rate * (full / per if c.owed >= 1 and not c.only else 1), owed=round(c.owed * rate * stripes * 4 * full) if not c.only else 0,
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
    print(f"{r['case'].model} {r['case'].ctx // 1000}K share {r['case'].share} waves {r['case'].waves} lag {r['case'].lag}: step {r['step_us'] / 1000:.2f} ms, {r['user']:.1f} tok/s user, {r['package']:.0f} package; "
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
    return dict(model=c.model, ctx=c.ctx // 1000, requests=c.requests, seed=c.seed, steps=c.steps, layers_played=per, layers=r["full"],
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
    known = set(r["chain_of"])
    print("  end of a step", [round(x) for x in r["lead"]], "; ".join(f"{r['tags'][t]} {a:.0f}/{b:.0f}" for c, t, a, b in r["records"] if c not in known and a > 0))


WAYS = [(4, 0, 1, 0), (4, 1, 1, 0), (4, 1, 2, 0), (2, 0, 2, 0), (2, 1, 1, 0), (1, 0, 1, 0)]


def tune(c, kind, shares, rings, ways=WAYS):
    """How layers of one kind run fastest: some in a row, the first one does not count."""
    for s in shares:
        for g in rings:
            for w in ways:
                r = run(replace(c, only=kind, steps=1, writes="", share=s, ring=g, plans=((kind, *w),)))
                lay = r["layer_us"][1:]
                print(f"{c.model} {c.ctx // 1000}K {kind}: layer {statistics.mean(lay):7.1f} +- {statistics.pstdev(lay) / len(lay) ** .5:4.1f} us, gap {statistics.mean(r['gap_us'][1:]):7.1f}, share {s}, ring {g}, waves, lag, parts, scan parts {w}", flush=True)


# ---------------------------------------------------------------------------------------------------- the rows of results/package_sim.json
# settings that were found by trying (tune), then used for every case unless it names others
BEST = {V41F: Case(model=V41F, share=224, ring=.33, waves=4, lag=1, owed=.03, part=4, steps=1), M4: Case(model=M4, share=64, ring=.5, waves=2, lag=1, tail=2, owed=1.0, part=10, steps=1)}
SLOW, HEAT = dict(tr=3.0, planes=114), dict(link=37.5)                              # 0.60 TB/s per stack is what 85 C allow (model/heat_3d.py)
# name of the case: name of the row in results/whole_step.json, settings for V4.1-Flash, settings for M4
WAITS = (("patience", 20000), ("patient", 1))                                       # section 6, 1 of the notes: not in the circuit
CASES = {
    "base": ("base", {}, {}),
    "ring of 0.7 of a layer": ("base", None, dict(ring=.7)),
    "two result ports per attention tile": ("two result ports per attention tile", dict(least=75.5), dict(least=75.5)),
    "30 experts in HBM": (None, dict(pins=30, ring=.05), None),
    "pinned experts": ("pinned experts", dict(pins=35, ring=.05), dict(pins=7, share=96, ring=.4)),
    "3 us, 114 planes": ("3 us, 114 planes", dict(SLOW, ring=.45, owed=1.0), dict(SLOW, requests=85, share=32)),
    "heat limit": ("heat limit", dict(HEAT, owed=1.0), HEAT),            # owed: the stream leaves no pause in the layers, so all writes come before the first one
    "heat limit, pinned experts": ("heat limit, pinned experts", dict(HEAT, pins=70, ring=.2), dict(HEAT, pins=7, share=96, ring=.4)),
    "heat limit on average, pinned experts": ("heat limit, pinned experts", dict(cool=37.5, pins=70, ring=.05, part=1), None),
    "heat limit on average, 64 experts in HBM": (None, dict(cool=37.5, pins=64, ring=.05, part=1), None),
    "no writes": (None, dict(writes=""), dict(writes="")),
    "writes spread over the planes": ("writes spread over the planes", dict(writes="spread", aside=8, run=4), dict(writes="spread", aside=8, run=2, requests=105)),
    "writes at any moment, page by page": ("nobody plans the writes, one channel", dict(writes="any"), dict(writes="any", owed=.01, part=16)),
    "writes at any moment, 64 pages at once": (None, dict(writes="any64"), dict(writes="any64", owed=.01, part=16)),
    "a second read for 1 page in 100,000": (None, dict(retry=.00001), dict(retry=.00001)),
    "a second read for 1 page in 10,000": (None, dict(retry=.0001), dict(retry=.0001)),
    "a second read for 1 page in 1,000": (None, dict(retry=.001), dict(retry=.001)),
    "a second read for 1 page in 100": (None, dict(retry=.01), dict(retry=.01)),
    "the stage waits for late activations (proposed)": (None, dict(more=WAITS), dict(more=WAITS)),
    "the stage waits (proposed), 1 page in 100,000": (None, dict(retry=.00001, more=WAITS), dict(retry=.00001, more=WAITS)),
    "the stage waits (proposed), 1 page in 10,000": (None, dict(retry=.0001, more=WAITS), dict(retry=.0001, more=WAITS)),
    "the stage waits (proposed), 1 page in 1,000": (None, dict(retry=.001, more=WAITS), dict(retry=.001, more=WAITS)),
    "start of the experts as in the full channel": (None, dict(more=(("start", 2300), ("live_lead", 2))), dict(more=(("start", 2300), ("live_lead", 1)))),
    "units of keys and values from flash, the layer waits": (None, None, dict(paging="wait", ring=.4)),
    "units of keys and values from flash, chosen two layers ahead": (None, None, dict(paging="ahead", ring=.4)),
}
FILE = ROOT / "results/package_sim.json"
KEY = ("model", "ctx", "name", "seed", "steps", "layers_played")


def calculated(name, model, ctx):
    """The row of model/whole_step.py for the same case."""
    if not name:
        return None
    d = json.loads((ROOT / "results/whole_step.json").read_text())
    r = next((r for r in d if r["model"] == model and r["ctx"] == ctx and (r["case"] == name or name in ("writes spread over the planes",) and r["case"].startswith(name))), None)
    return r and {k: r[k] for k in ("tok_s_user", "tok_s", "tbs_used", "step_ms", "end_ms", "writes_ms", "gap_us", "requests", "pins")}


def save(d):
    FILE.write_text("{\n" + ",\n".join(f'"{k}": ' + ("[\n" + ",\n".join(" " + json.dumps(r) for r in v) + "\n]" if isinstance(v, list) else json.dumps(v)) for k, v in d.items()) + "\n}\n")


def keep(rows, part="rows", KEY=KEY):
    """Puts rows into the file, in place of older ones of the same case."""
    with open(FILE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = json.loads(FILE.read_text()) if FILE.exists() else {}
        old = {tuple(r.get(k) for k in KEY): r for r in d.get(part, [])}
        old.update({tuple(r.get(k) for k in KEY): r for r in rows})
        d[part] = list(old.values())
        save(d)
    FILE.with_suffix(".lock").unlink(missing_ok=True)


def one(name, model, **more):
    """A case of the table for one model, written to the file."""
    calc, *own = CASES[name]
    own = own[model == M4]
    if own is None:
        return
    c = replace(BEST[model], **{**own, **more, "more": own.get("more", ()) + more.get("more", ())})
    r = run(c)
    show(r)
    x = dict(name=name, **row(r))
    k = calculated(calc, model, c.ctx // 1000)
    if k:
        x["calculated"], x["difference_pct"] = k, round(100 * (x["tok_s_user"] / k["tok_s_user"] - 1), 1)
    keep([x])


# Layers of one kind, one after the other, with one thing changed at a time: what costs what (list `one_change` of the file)
ROWS9, NOSUM = dict(t_act=8), dict(sum_w=0, sum_r=0)                               # 8 ns and 18 ns of refresh in 162 are 9 ns, as model/step counts
CHANGES = {
    "as it is": {}, "a row takes 9 ns with the refresh in it": ROWS9, "rows open at once": dict(t_act=1), "32 rows in a tile": dict(rows=32), "sums cost HBM nothing": NOSUM,
    "9 ns, 32 rows, no sums": dict(ROWS9, rows=32, **NOSUM), "no pause of the port at a change to attention": dict(k_turn=0), "the stream waits up to 20 us for a down part": dict(patience=20000),
}
WHY = {                                                                             # model, settings, changes, ring sizes beside the one of the case
    "V41F base": (V41F, dict(only="reuse"), list(CHANGES), (.15, .5, .7)),
    "V41F 35 experts in HBM": (V41F, dict(only="reuse", pins=35, ring=.05), list(CHANGES), (.2, .33, .6)),
    "V41F 70 experts in HBM, heat limit on average": (V41F, dict(only="reuse", pins=70, ring=.05, cool=37.5), ["as it is", *list(CHANGES)[1:6]], ()),
    "V41F 3 us 114 planes": (V41F, dict(only="reuse", tr=3.0, planes=114, ring=.45), ["as it is", *list(CHANGES)[1:6]], (.33,)),
    "V41F two result ports": (V41F, dict(only="reuse", least=75.5), ["as it is", *list(CHANGES)[1:6]], (.5,)),
    "M4 base": (M4, dict(only="moe"), ["as it is", "a row takes 9 ns with the refresh in it", "sums cost HBM nothing", "no pause of the port at a change to attention", "the stream waits up to 20 us for a down part"], (.35, .7)),
    "M4 7 experts in HBM": (M4, dict(only="moe", pins=7, share=96, ring=.4, layers=9), ["as it is", "a row takes 9 ns with the refresh in it", "sums cost HBM nothing", "the stream waits up to 20 us for a down part"], (.3,)),
    "M4 7 experts in HBM, ring of half a layer": (M4, dict(only="moe", pins=7, share=96, ring=.5, layers=9), ["as it is", "the stream waits up to 20 us for a down part"], ()),
}


def why(name):
    m, base, changes, rings = WHY[name]
    c = replace(BEST[m], writes="", steps=1, **{"layers": 6, **base})
    for text, v in [(x, CHANGES[x]) for x in changes] + [(f"ring of {x} of a layer", dict(ring=x)) for x in rings]:
        r = run(replace(c, **{n: y for n, y in v.items() if hasattr(Case, n)}, more=tuple((n, y) for n, y in v.items() if not hasattr(Case, n))))
        lay = r["layer_us"][1:]
        x = dict(case=name, model=m, layer=c.only, change=text, settings={k: y for k, y in base.items() if k != "only"} | v, layer_us=round(statistics.mean(lay), 1), error_us=round(statistics.pstdev(lay) / len(lay) ** .5, 1),
                 gap_us=round(statistics.mean(r["gap_us"][1:]), 1), link_waits_us=[round(statistics.mean(y[j] for y in r["idle"][1:]), 1) for j in range(4)], through_ring=round(r["hbm_bytes"]["ring_in"] / r["link_bytes"], 3),
                 layers_us=[round(y) for y in r["layer_us"]])
        print(f"{name:40s} {text:46s} layer {x['layer_us']:7.1f} +- {x['error_us']:4.1f}  gap {x['gap_us']:6.1f}  waits {x['link_waits_us']}  ring {x['through_ring']:.3f}  {x['layers_us']}", flush=True)
        keep([x], "one_change", ("case", "change"))


def joined(rows, pause):
    """Pieces of the same channel, work and layer become one if the pause between them is short; `pause` in us for every kind of work."""
    out, last = [], {}
    for stack, channel, w, layer, x, y in sorted(rows, key=lambda r: r[4]):
        p = last.get((stack, channel, w, layer))
        if p and x - p[5] < pause[w]:
            p[5] = max(p[5], y)
        else:
            p = last[stack, channel, w, layer] = [stack, channel, w, layer, x, y]
            out.append(p)
    return sorted(out)


def picture(c):
    """The time line of a step: what the records of the chain, the links, the tiles and the rings do, from when to when."""
    r = run(replace(c, more=c.more + (("draw", 1),)))
    show(r)
    names = r["tags"]
    what = ["pages on the link", "tile A computes", "tile B computes", "weights into the ring", "flash is written"]
    head = dict(what=f"one step of {c.model}, {c.ctx // 1000}K, {c.requests} requests, simulated: python3 model/sim/package_sim.py trace model={c.model}", unit="us",
                layers_are="kind, start of the chain, activations in the stacks, end of the layer", records_are="layer, name, half of the package, from, to", names=names,
                channels_are="stack, channel, what, layer of the weights, from, to; pauses of less than 3 us are left out, 15 us for the ring", what_is=what, tok_s_user=round(r["user"], 1))
    rows = dict(layers=[[k, *(round(r[x][i], 1) for x in ("start", "go", "end"))] for i, k in enumerate(r["kinds"])], records=[[a, t, h, x, y] for a, t, h, x, y in r["spans"]],
                channels=joined([[u // 16, u % 16, w, a, x, y] for u, w, a, x, y in r["marks"]], (3, 3, 3, 15, 3)))
    text = ",\n".join(f'"{k}": {json.dumps(v)}' for k, v in head.items()) + ",\n" + ",\n".join(f'"{k}": [\n' + ",\n".join(json.dumps(x, separators=(",", ":")) for x in v) + "\n]" for k, v in rows.items())
    (ROOT / "results/package_sim_trace.json").write_text("{\n" + text + "\n}\n")
    print({k: len(v) for k, v in rows.items()}, "rows")


def difference():
    """The table of the notes: calculated, simulated."""
    d = json.loads(FILE.read_text())
    for r in sorted(d["rows"], key=lambda r: (r["model"], list(CASES).index(r["name"]), r["ctx"], r["steps"], r["seed"])):
        k = r.get("calculated") or {}
        kinds = {n.split("+")[-1] + ("*" if "+" in n else ""): (round(v["gap_us"]), round(v["layer_us"])) for n, v in r["kinds"].items()}
        print(f"{r['model'][:12]:12s} {r['ctx']:3d}K {r['name'][:46]:46s} seed {r['seed']} {r['steps']}x{r['layers_played']:<3d} {k.get('tok_s_user', 0):6.1f} {r['tok_s_user']:6.1f} {r.get('difference_pct', 0):+6.1f} %  package {k.get('tok_s', 0):6d} {r['tok_s']:6d}  "
              f"step {k.get('step_ms', 0):7.2f} {r['step_ms']:7.2f}  TB/s {k.get('tbs_used', 0):.2f} {r['tbs_used']:.2f}  waits {list(r['link_waits_us_per_layer'].values())}  {kinds}")


def layers():
    """The layers of the calculated step, only to put them beside the simulated ones: list `calculated_layers` of the file."""
    from model.step.package import Package
    from model.step.step import Step
    out = []
    for m in (M4, V41F):
        for name, calc, pins in (("base", "base", 0), ("pinned experts", "pinned experts", CASES["pinned experts"][1 + (m == M4)]["pins"])):
            b = Step(mf.load(m), 294912, 128, replace(Package(), pins=pins)).best()
            by = {}
            for x in b["layers"]:
                by.setdefault("+".join(x.kinds), []).append(x)
            out += [dict(model=m, ctx=294, name=name, kind=k, n=len(v), gap_us=round(statistics.mean(x[1] for x in v), 1), layer_us=round(statistics.mean(x[4] for x in v), 1)) for k, v in by.items()]
    d = json.loads(FILE.read_text())
    save({**d, "calculated_layers": out})
    for r in out:
        print(r)


NAMES = {M4: "MiniMax M4", V41F: "DeepSeek-V4.1-Flash"}
KINDS = {"moe": "experts", "window": "window of 1,024", "own2": "lists of their own", "own1": "lists of their own, first", "reuse": "lists used again", "again": "again, new lists"}
NOTES = ROOT / "docs/notes/notes_package_sim.md"


def notes():
    """Writes the tables of the notes from the result files, between the two marks with their names."""
    d, text = json.loads(FILE.read_text()), NOTES.read_text()
    order = lambda r: (r["model"] == V41F, list(CASES).index(r["name"]), r["ctx"], r["seed"], r["steps"], r["layers_played"])
    rows = sorted((r for r in d["rows"]), key=order)
    out = {"cases": ["| model | context | case | tok/s per user: calculated | simulated | difference | package | step, ms | TB/s per stack used | the link waits per layer, us: ring or activations / HBM / planes |", "|---|---|---|---|---|---|---|---|---|---|"],
           "steps": ["| model | context | seed | steps x layers played | every step, ms | tok/s per user | package | use of the flash |", "|---|---|---|---|---|---|---|---|"],
           "layers": ["| model | case | layer | how many | from its start to the activations, us: calculated / simulated | whole layer, us: calculated / simulated | shortest and longest layer |", "|---|---|---|---|---|---|---|"],
           "why": ["| case | what is changed | a layer, us | from its start to the activations | the link waits, us: ring or activations / HBM / planes | part of the weights that goes through the ring |", "|---|---|---|---|---|---|"],
           "care": ["| model | context | window | writes | pages due per step and channel | left undone without a pause | pause per step, ms | tok/s per user without any writes -> with them | package |", "|---|---|---|---|---|---|---|---|---|"]}
    least = {}                                          # the shortest run of a case stands in the first table, longer ones of the base case in the second
    for r in rows:
        k = r["model"], r["name"], r["ctx"]
        least[k] = min(least.get(k, 999), r["layers_played"])
    for r in rows:
        k, w = r.get("calculated"), list(r["link_waits_us_per_layer"].values())
        if r["seed"] == 1 and r["steps"] == 1 and r["layers_played"] == least[r["model"], r["name"], r["ctx"]]:
            out["cases"].append(f"| {NAMES[r['model']]} | {r['ctx']}K | {r['name']} | {k['tok_s_user'] if k else '-'} | {r['tok_s_user']:.1f} | {format(r['difference_pct'], '+.1f') + ' %' if k else '-'} | "
                                f"{r['tok_s']:,} | {r['step_ms']:.1f} | {r['tbs_used']:.2f} | {w[0]:.0f} / {w[1]:.0f} / {w[2] + w[3]:.0f} |")
        if r["name"] == "base":
            out["steps"].append(f"| {NAMES[r['model']]} | {r['ctx']}K | {r['seed']} | {r['steps']} x {r['layers_played']} | {', '.join(format(x, '.2f') for x in r['steps_ms'])} | {r['tok_s_user']:.1f} | {r['tok_s']:,} | {100 * r['of_read']:.0f} % |")
    base = {(r["model"], r["name"]): r for r in rows if r["ctx"] == 294 and r["seed"] == 1 and r["steps"] == 1 and r["layers_played"] == least[r["model"], r["name"], 294]}
    for k in d.get("calculated_layers", []):
        r, kind = base.get((k["model"], k["name"])), k["kind"].split("+")
        if r and k["kind"] in r["kinds"]:
            x, e = r["kinds"][k["kind"]], (r["end_ms"] * 1000 if k["kind"] == next(iter(r["kinds"])) else 0) / r["kinds"][k["kind"]]["n"]
            first = f" (with {len(kind) - 1} dense ones before it)" if len(kind) > 1 else ""
            out["layers"].append(f"| {NAMES[k['model']]} | {k['name']} | {KINDS[kind[-1]]}{first}{', the first one with the end of the step before' if e else ''} | {k['n']} | "
                                 f"{k['gap_us']:,.0f} / {x['gap_us']:,.0f} | {k['layer_us']:,.0f} / {x['layer_us']:,.0f} | {x['layer_us_min']:,.0f} to {x['layer_us_max']:,.0f} |")
    for r in sorted(d.get("one_change", []), key=lambda r: list(WHY).index(r["case"])):          # the changes stay in the order in which they ran
        w = r["link_waits_us"]
        out["why"].append(f"| {r['case'].replace('V41F', 'V4.1-Flash').replace('M4', 'M4')} | {r['change']} | {r['layer_us']:,.0f} ± {r['error_us']:.0f} | {r['gap_us']:.0f} | {w[0]:.0f} / {w[1]:.0f} / {w[2] + w[3]:.0f} | {r['through_ring']:.2f} |")
    for r in d.get("care", []):
        out["care"].append(f"| {NAMES[r['model']]} | {r['ctx']}K | {r['window']}: {r['window_ms']} ms | {r['way']} | {r['due_pages']:,} | {r['undone_pages']:,} | {r['pause_ms']:.2f} | "
                           f"{r['tok_s_user_without_writes']} -> {r['tok_s_user']} (-{r['loss_pct']} %) | {r['tok_s']:,} |")
    for name, lines in out.items():
        a, b = f"<!-- {name}: begin -->\n", f"<!-- {name}: end -->"
        if a in text:
            text = text[:text.index(a) + len(a)] + "\n".join(lines) + "\n" + text[text.index(b):]
    NOTES.write_text(text)


def values(words):
    v = {}
    for x in words:
        n, y = x.split("=")
        v[n] = (y not in ("0", "no") if isinstance(getattr(Case, n), bool) else type(getattr(Case, n))(y)) if hasattr(Case, n) else y if n in ("shares", "rings", "ways", "name") else float(y)
    return v


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, epilog="""table [name=CASE] [model=...] [seed=2] [...]: all cases, or one, into results/package_sim.json;  show: the table;  try model=... [...]: one run by hand;
        details: with the times of all records;  tune only=reuse shares=128,224 rings=.3,.5 ways=4/1/1/0,2/1/1/0: layers of one kind with several settings""")
    a.add_argument("cmd", choices=["table", "show", "try", "details", "tune", "why", "trace", "layers", "notes"])
    a.add_argument("values", nargs="*", help="name=value of a case")
    z = a.parse_args()
    v = values(z.values)
    name, model = v.pop("name", ""), v.get("model")
    if z.cmd == "table":
        v.pop("model", None)
        v["more"] = tuple((n, v.pop(n)) for n in list(v) if not hasattr(Case, n))
        for m in (V41F, M4) if model is None else (model,):
            for n in CASES if not name else (name.replace("_", " "),):
                one(n, m, **v)
    elif z.cmd == "show":
        difference()
    elif z.cmd == "tune":
        case = replace(BEST[model], **{n: y for n, y in v.items() if hasattr(Case, n)})
        more = lambda n, f: [f(x) for x in v.get(n + "s", str(getattr(case, n))).split(",")]
        ways = [tuple(map(int, w.split("/"))) for w in v["ways"].split(",")] if "ways" in v else WAYS
        for kind in case.only.split(","):
            tune(case, kind, more("share", int), more("ring", float), ways)
    elif z.cmd == "why":
        for n in WHY if not name else (name.replace("_", " "),):
            why(n)
    elif z.cmd == "layers":
        layers()
    elif z.cmd == "notes":
        notes()
    elif z.cmd == "trace":
        picture(replace(BEST[model or V41F], part=1, **{n: y for n, y in v.items() if hasattr(Case, n) and n != "model"}))
    else:
        r = run(replace(BEST[model or V41F], **{n: y for n, y in v.items() if hasattr(Case, n)}, more=tuple((n, y) for n, y in v.items() if not hasattr(Case, n))))
        show(r)
        if z.cmd == "details":
            details(r)
