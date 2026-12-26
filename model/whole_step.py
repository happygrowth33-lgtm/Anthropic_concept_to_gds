#!/usr/bin/env python3
"""Whole decode steps with all work in its real order: the model behind the speeds that the documents name (docs/step_model.md).

  python model/whole_step.py                       all cases for MiniMax M4 and DeepSeek-V4.1-Flash, the base case for every model file:
                                                   results/whole_step.json; speed over the time that attention holds up a layer: results/gap_curve.json;
                                                   table of docs/step_model.md
  python model/whole_step.py --check               the tests of model/step/check.py; ends with an error if one fails
  python model/whole_step.py NAME [key=value ...]  one model: a file of model/step/models or a path. ctx=32000 requests=64 skew=0.5 pins=best, and every
                                                   field of Package in model/step/package.py: tiles=96 tr=3 planes=96 flash=6 hbm=8 clock=0.739 ...

Every row of the file is one decode step. `case` names what differs from the base: 2 us to read a page, 128 planes per channel, 64 attention tiles per die, 128 part
slots, blocks written again in the pauses. ctx: thousands of tokens per request (114: 114,400). requests: 128, or the largest number that has a place.
  heat_tbs    TB/s that every flash stack is read with at most, so that it can go on for hours: "heat limit" with 85 C at the hottest place of the flash, "low end" and
              "high end" of what is likely; "105 C" if the maker of the flash confirms that data live at that temperature until they are written again every 5 hours
              (results/heat.json: calculated, nothing measured). provisional: an estimate stands in for that calculation
  planes_fit  whether so many published planes fit on a flash die; stack_gib: what they hold; die_use: area of the blocks on a compute die as a share of what the
              drawn die holds, above 1 they have no place. interposer_mm2: without gaps, reticles: the same in 858 mm2, offered: year from which such a size is on offer
  use         share of the step in which the flash could not have been read faster; tbs_used: TB/s of every flash stack over the whole step
  fp4_tflops  operations of the expert tiles for one flash stack per second, over the whole step, a product and its sum counted as two; ops_per_byte: the same per
              byte that this stack delivers. It grows with experts in HBM, whose operations need no read. fp4_tflops = ops_per_byte x tbs_used
  pins        experts of every layer that stay in HBM, per group of 16 flash channels (a stack of 16 dies). "pinned experts": as many of them, and a ring beside them,
              as give the most tokens. If HBM is full without them, a smaller ring makes room for more requests. ring: its size as a share of a layer
  gap_us      time between the last result of a layer of experts and the last activation for the next one, mean without the first layer; gaps: per layer
  of_read     the same as a share of the time in which the flash reads a layer
  writes_ms   time in which the flash writes blocks again before the first layer, because the other pauses are too short
  *_use       share of the step in which attention tiles, vector tiles, HBM and the link between the dies are busy
  limit       what makes the step faster most if there is 10 % more of it, and by how much; next: the second of that order, if there is one
  years       life of the blocks with experts if they are written again in place, and if the writes take turns through the whole flash;
              published: the same with blocks of 256 pages that stand 1 million reads
  beyond      only where a model needs more than the circuits of the expert engine can number: what, and how much there is. The speed is that of an engine with
              wider fields, not of the circuits in rtl/engine
  source      hash over the files that made the row
"""
import hashlib
import json
import math
import sys
from dataclasses import fields, replace
from pathlib import Path

import package_model as pm
from step import flash
from step import modelfile as mf
from step.package import Package, heat, offer, placement
from step.step import Experts, Step, best_pins, spread

ROOT = Path(__file__).resolve().parent.parent
MAIN = {"minimax-m4": "m4", "deepseek-v4.1-flash": "v41f"}       # with their names in package_model.py
CONTEXTS, LONG, REQUESTS = {8: 8000, 32: 32000, 114: 114400, 294: 294000}, 294000, 128
RESOURCES = {"flash": "flash", "heat": "heat of the flash", "hbm": "HBM", "tiles": "attention tiles", "vector": "vector tiles", "experts": "expert tiles", "bridge": "link between the dies",
             "ports": "writes into HBM ports", "latency": "waiting between records"}
PUBLISHED = dict(block=256, reads=1e6)      # blocks and reads allowed as published (2611.36929)
NEW_INPUT = 650 / 770                       # new input tokens per token of an answer: trace of 2612.09588, section 8.1

BASE = "base"
SLOW_DIE = dict(clock=0.720, bridge=118.0)  # slowest finished block of the compute die in the slow corner: fp8_row_core (results/layout.json, 720 MHz SS). Its links to the
                                            # other die fall back to 16 GT/s
SLOW_STACK = dict(link=96.0)                # a base die from the slow corner runs its links at 16 GT/s (UCIe specification), 109.7 GB/s with our flits (results/link_stack.json)
TODAY = "two result ports per attention tile"
CASES = {
    BASE: {},
    "3 us, 128 planes": dict(tr=3.0),
    "3 us, 114 planes": dict(tr=3.0, planes=114),
    "3 us, 96 planes": dict(tr=3.0, planes=96),
    "2 us, 64 planes": dict(planes=64),
    "slow parts": SLOW_DIE | SLOW_STACK,
    "slow compute die": SLOW_DIE,
    "slow flash stack": SLOW_STACK,
    "slow flash stack, own link": dict(link=109.7),
    TODAY: dict(least=75.5),                # the attention tile as its circuit is (Package.least)
    "all work overlaps": dict(overlap=True)}
PLANES, READ_US = (64, 96, 112, 114, 128), (2.0, 3.0, 4.0)
EIGHT = dict(flash=8, high=8, hbm=4, tiles=80)                  # eight flash stacks with 8 dies: as many channels and dies as the base. The HBM ports that are
                                            # saved leave room for more attention tiles
YEARS = 5
SHOWN = {                                   # rows of the table in docs/step_model.md: all with 294,000 tokens
    "all work overlaps": "The same work, all of it at once",
    BASE: "**Base case: work in its real order**",
    TODAY: "Attention tiles with the two result ports of today's circuit",
    "pinned experts": "Experts in spare HBM",
    "with new requests": "With new requests",
    "3 us, 114 planes": "3 µs to read a page, 114 planes that fit on a die",
    "slow parts": "Compute die and flash stacks from the slow corner",
    "heat limit": "For hours, flash at 85 °C",
    "heat limit, pinned experts": "For hours at 85 °C, experts in spare HBM",
    "105 C": "For hours at 105 °C",
    "eight stacks of 8 dies, 4 HBM4, heat limit": "For hours at 85 °C, eight stacks of 8 dies, 4 HBM4"}


# What the circuits of the expert engine can number: K_W, G_W and E_W in rtl/engine/eng_pkg.sv
ROOM = {"choices per token": 8, "experts per layer": 512, "experts per layer and flash stack": 128}


def beyond(m, p):
    """What a model needs more of than the circuits can number, in words."""
    if "moe" not in m:
        return ""
    e = m["moe"]["experts"]
    need = {"choices per token": m["moe"]["choices"], "experts per layer": e, "experts per layer and flash stack": math.ceil(e / p.flash)}
    return ", ".join(f"{need[k]} {k} instead of {ROOM[k]}" for k in ROOM if need[k] > ROOM[k])


def source(name):
    """Short hash over the files that make a row. Without results/heat.json: the heat limit stands in the row."""
    path = next(p for p in (mf.FOLDER / f"{name}.toml", mf.FOLDER / f"future/{name}.toml", Path(name)) if p.exists())
    step = ROOT / "model/step"
    parts = [step / x for x in ("chain.py", "chain.c", "flash.py", "modelfile.py", "package.py", "step.py", "hbm_share.json")]
    files = [Path(__file__), *parts, ROOT / "results/hbm_efficiency.json", ROOT / "flow/plan/npu_die.json", path]
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def limits(m, ctx, n, p, skew, us):
    """What 10 % more of each resource brings: names and gains in %, the largest first. More HBM has room for more pinned experts."""
    gain = {name: 100 * (us / Step(m, ctx, n, replace(p, faster=((r, 1.1),)), skew).best()["us"] - 1) for r, name in RESOURCES.items() if r != "heat" or p.cool}
    if p.pins:
        gain["room in HBM"] = 100 * (us / Step(m, ctx, n, best_pins(m, ctx, n, replace(p, faster=(("room", 1.1),)), skew), skew).best()["us"] - 1)
    return sorted(gain.items(), key=lambda x: -x[1])


def row(m, ctx, p=Package(), case=BASE, requests=REQUESTS, skew=0.0, accept=None, extra=0.0, us=None, brief=False):
    """One step. extra: further work in every step as a share of the requests. us: another step time than the model's, from the result of the step."""
    most, why = Step(m, ctx, requests, p, skew).most()
    n = min(requests, most)
    out = dict(model=m["file"], name=m["model"]["name"], ctx=int(ctx / 1e3), case=case, requests=n, most_requests=most, set_by=why, hbf=p.flash, flash_dies=p.high, hbm=p.hbm, planes=p.planes, tr_us=p.tr,
               stack_gib=round(p.flash_gb / p.flash * 1e9 / 2**30), planes_fit=p.planes_fit, hbm_stack_gb=p.hbm_stack, heat_tbs=p.cool or None, provisional=False, tiles_per_die=p.tiles, die_use=round(p.die_use, 2), clock_mhz=round(p.clock * 1e3),
               pins=p.pins, ring=p.ring, part_slots=p.slots, block_pages=p.block, reads_allowed=int(p.reads), source=source(m["file"]))
    if over := beyond(m, p):
        out |= dict(beyond=over)
    if mm2 := placement(p.flash, p.hbm, (p.dies,))[1]:
        size, since = offer(mm2)
        out |= dict(interposer_mm2=round(mm2), reticles=size, offered=since)
    if not n:
        return out | dict(tok_s=0, tok_s_user=0.0, tbs_used=0.0, use=0.0, step_ms=None, limit="does not fit: " + why)
    s = Step(m, ctx, math.ceil(n * (1 + extra)), p, skew)
    r = s.best()
    time = us(s, r) if us else r["us"]
    rate, read = (accept or s.accept) / time * 1e6, r["read"] * s.stream / 1e9            # tokens per second and request, GB of flash per step
    later = r["layers"][1:] or r["layers"]
    gap, reading = sum(x.gap for x in later) / len(later) if later else 0.0, sum(x.read for x in later)
    out |= dict(tok_s=round(n * rate), tok_s_user=round(rate, 1), accepted=accept or s.accept, tbs_used=round(read / p.flash / time * 1e3, 3), use=round(r["read"] / time, 3),
                step_ms=round(time / 1e3, 2), end_ms=round(r["end"] / 1e3, 2), writes_ms=round(r["held"] / 1e3, 2), gap_us=round(gap),
                of_read=round(gap * len(later) / reading, 3) if reading else None, hbm_share=r["share"],
                **{k: round(float(v) / time, 3) for k, v in zip(("tiles_use", "vector_use", "hbm_use", "bridge_use"), r["busy"])})
    if read:
        out |= dict(fp4_tflops=round(s.operations() / p.flash / time / 1e6, 2), ops_per_byte=round(s.operations() / read / 1e9, 2))
        years = flash.life(p, time)
        better = flash.life(replace(p, **PUBLISHED), time) / years
        turns = p.flash_gb / read
        out |= {k: round(v, 2) for k, v in dict(years=years, years_turns=years * turns, years_published=years * better, years_published_turns=years * better * turns).items()}
    if not brief:
        (first, gain), (second, less), *_ = limits(m, ctx, s.n, p, skew, r["us"])
        out |= dict(limit=first, gain_pct=round(gain, 1), next=second if less >= 0.05 else None, next_gain_pct=round(less, 1))
        named, gaps = {}, []
        for x in r["layers"]:
            key = " + ".join(f"{x.kinds.count(k)} {k}" if x.kinds.count(k) > 1 else k for k in dict.fromkeys(x.kinds)), round(x.gap), round(x.read)
            named[key] = named.get(key, 0) + 1
        for (layer, g, need), count in named.items():
            gaps.append(dict(layer=layer, count=count, gap_us=g, of_read=round(g / need, 3) if need else None))
        out["gaps"] = gaps
    return out


def unplanned(channels):
    """Step time if nobody plans the writes, for one channel or for all channels that wait for each other."""
    def us(s, r):
        free = Step(s.m, s.ctx, s.n, replace(s.p, plan=""), s.skew).best()["us"]
        return flash.unplanned(free, flash.busy(s.p, *s.flash_work()), channels)
    return us


def hours(m):
    """Packages that are read for hours, and for years: the lower of the rates that heat and wear allow."""
    base, eight = Package(), Package(**EIGHT)
    low = "eight stacks of 8 dies, 4 HBM4"
    lasting = [(base, heat(base.high, 105)[0], "105 C"), (eight, heat(eight.high, 105)[0], low)]
    for p, name in ((base, ""), (eight, low + ", ")):
        lasting += [(p, x, f"{name}heat limit{end}") for x, end in zip(heat(p.high), ("", ", low end", ", high end"))]
        for x in (p, replace(p, **PUBLISHED)):
            rate, what = min((heat(p.high)[0], "heat"), (flash.lasting(x, YEARS), "wear"))
            lasting.append((x, rate, f"{name}85 C and {YEARS} years, set by {what}: {x.block:,} pages per block, {x.reads / 1e6:g} million reads"))
    for p, rate, name in lasting:
        hot = replace(p, cool=round(rate, 3))
        yield row(m, LONG, hot, name)
        yield row(m, LONG, best_pins(m, LONG, REQUESTS, hot), name + ", pinned experts")


def cases(m):
    """All rows of one of the two main models."""
    base = Package()
    for ctx in CONTEXTS.values():
        for name, change in CASES.items():
            yield row(m, ctx, replace(base, **change), name)
        yield row(m, ctx, best_pins(m, ctx, REQUESTS, base), "pinned experts")
        yield row(m, ctx, base, "largest number of requests", requests=10**6)
    ctx, done = LONG, {(p.planes, p.tr) for p in (replace(base, **c) for c in CASES.values())}
    for tr in READ_US:
        for planes in PLANES:
            if (planes, tr) not in done:
                yield row(m, ctx, replace(base, tr=tr, planes=planes), f"{tr:g} us, {planes} planes")
    yield from hours(m)
    yield row(m, ctx, replace(base, **PUBLISHED), "blocks of 256 pages, 1 million reads")
    yield row(m, ctx, replace(base, reads=1e6), "blocks of 1,024 pages, 1 million reads")
    yield row(m, ctx, replace(base, units=128), "128 pages programmed at a time")
    s, r, aside = spread(m, ctx, REQUESTS, base)
    yield row(m, ctx, s.p, f"writes spread over the planes, {aside} of 128 left out")
    yield row(m, ctx, base, "nobody plans the writes, one channel", us=unplanned(1), brief=True)
    yield row(m, ctx, replace(base, **PUBLISHED), "nobody plans the writes, one channel, blocks of 256 pages, 1 million reads", us=unplanned(1), brief=True)
    cool = replace(base, cool=round(heat(base.high)[0], 3))
    yield row(m, ctx, cool, "nobody plans the writes, one channel, heat limit", us=unplanned(1), brief=True)
    yield row(m, ctx, best_pins(m, ctx, REQUESTS, cool), "nobody plans the writes, one channel, heat limit, pinned experts", us=unplanned(1), brief=True)
    yield row(m, ctx, replace(base, slots=64), "64 part slots")
    yield row(m, ctx, replace(base, own=10**9), "all fixed weights in both dies")
    for ports, least in ((4, 37.75), (8, 18.875)):                      # results of 128 rows need 151 cycles; a port has room for 128 of them as today
        yield row(m, ctx, replace(base, least=least), f"{ports} result ports per attention tile")
    today = replace(base, **CASES[TODAY])
    hot = replace(today, cool=round(heat(today.high)[0], 3))
    yield row(m, ctx, best_pins(m, ctx, REQUESTS, today), f"{TODAY}, pinned experts")
    yield row(m, ctx, hot, f"{TODAY}, heat limit")
    yield row(m, ctx, best_pins(m, ctx, REQUESTS, hot), f"{TODAY}, heat limit, pinned experts")
    for skew in (0.5, 1.0):
        yield row(m, ctx, base, f"crowded experts, Zipf {skew:g}", skew=skew)
    s = Step(m, ctx, REQUESTS, base)
    yield row(m, ctx, base, "with new requests", extra=s.accept / s.q * NEW_INPUT)
    for accept in {"minimax-m4": (4.23, 4.6)}.get(m["file"], ()):       # measured, 2612.11484, Fig. 27
        yield row(m, ctx, base, f"{accept:g} accepted tokens", accept=accept)


def curve(m):
    """Speed over the time that attention holds up every layer, with 64 and with 128 part slots in the ring."""
    for slots in (64, 128):
        s = Step(m, LONG, REQUESTS, Package(slots=slots))
        read = s.keep(Experts, s.streams[0], s.q).read
        for gap in range(0, 1401, 50):
            us = s.held_up(gap)
            yield dict(model=m["file"], part_slots=slots, gap_us=gap, of_read=round(gap / read, 3), tok_s_user=round(s.accept / us * 1e6, 1), tok_s=round(s.n * s.accept / us * 1e6))


# ------------------------------------------------------------------- the command
def show(rows, head=True):
    if head:
        print(f"{'model':21s} {'case':66s} {'ctx':>4s} {'req':>4s} {'tok/s':>7s} {'user':>6s} {'TB/s':>5s} {'use':>5s} {'gap us':>6s} {'of read':>7s}  held up most by")
    for r in rows:
        gap = f"{r['gap_us']:6d} {r['of_read'] or 0:7.2f}" if "gap_us" in r else " " * 14
        over = f"  (more than today's circuits can number: {r['beyond']})" if "beyond" in r else ""
        why = f"{r['limit']} {r['gain_pct']:+.1f} %" + f", {r['next']} {r['next_gain_pct']:+.1f} %" * bool(r["next"]) if "next" in r else r.get("limit", "")
        print(f"{r['model']:21s} {r['case'][:66]:66s} {r['ctx']:4d} {r['requests']:4d} {r['tok_s']:7d} {r['tok_s_user']:6.1f} {r['tbs_used']:5.2f} {r['use']:5.2f} {gap}  {why}{over}", flush=True)


def show_curve(points):
    print("\ntokens per second and user if attention holds up every layer for so many us")
    for i, (model, slots) in enumerate(dict.fromkeys((r["model"], r["part_slots"]) for r in points)):
        rows = [r for r in points if (r["model"], r["part_slots"]) == (model, slots) and r["gap_us"] % 100 == 0]
        if not i:
            print(f"{'':36s}" + "".join(f"{r['gap_us']:7d}" for r in rows))
        print(f"{model:21s} {slots:4d} part slots" + "".join(f"{r['tok_s_user']:7.1f}" for r in rows))


def fill(name, lines):
    """Writes a table into docs/step_model.md, between the two marks with its name."""
    file, start, end = ROOT / "docs/step_model.md", f"<!-- {name} -->\n", f"<!-- end of {name} -->\n"
    (head, rest) = file.read_text().split(start)
    file.write_text(head + start + "\n".join(lines) + "\n" + end + rest.split(end)[1])


def page(rows):
    """The table of whole steps in docs/step_model.md."""
    at = {(r["model"], r["case"]): r for r in rows if r["ctx"] == LONG // 1000}
    cells = lambda r: f"{r['tok_s_user']:.1f}" + f" ({r['requests']} requests)" * (r["requests"] < REQUESTS) + f" | {r['tok_s']:,} | {r['tbs_used']:.2f}"
    most = [pm.package(short, ctx=LONG // 1000) for short in MAIN.values()]
    lines = ["| " + " | ".join([f"{REQUESTS} requests of {LONG:,} tokens", *(f"{at[m, BASE]['name']}, tok/s per user | per package | TB/s per stack" for m in MAIN)]) + " |", "|---" * 7 + "|",
             "| Upper limit (`package_model.py`) | " + " | ".join(f"{r['tok_s_user']:.1f} | {r['tok_s']:,} | {r['stack_tbs']:.2f}" for r in most) + " |"]
    for case, text in SHOWN.items():
        rate = at[next(iter(MAIN)), case]["heat_tbs"]
        lines.append("| " + " | ".join([text + (f" ({rate:.2f} TB/s per stack at most)" if rate else ""), *(cells(at[m, case]) for m in MAIN)]) + " |")
    fill("steps", lines)


def one(name, settings):
    """A single step with settings from the command line."""
    m, kind = mf.load(name), {f.name: f.type for f in fields(Package)}
    given = dict(x.split("=", 1) for x in settings)
    ctx, n, skew, pins = int(given.pop("ctx", LONG)), int(given.pop("requests", REQUESTS)), float(given.pop("skew", 0)), given.pop("pins", "0")
    if wrong := set(given) - set(kind):
        raise SystemExit(f"unknown: {', '.join(wrong)}; there are ctx, requests, skew, {', '.join(kind)}")
    p = Package(**{k: type(getattr(Package(), k))(float(v)) if not isinstance(getattr(Package(), k), (str, bool)) else v if isinstance(getattr(Package(), k), str) else v == "1"
                   for k, v in given.items()})
    p = best_pins(m, ctx, n, p, skew) if pins == "best" else replace(p, pins=int(pins))
    r = row(m, ctx, p, " ".join(settings) or BASE, n, skew)
    for k, v in r.items():
        print(f"  {k:22s} {v}" if k != "gaps" else "  gaps" + "".join(f"\n    {g['count']:3d} x {g['layer']:40s} {g['gap_us']:6d} us, {g['of_read']} of the read time" for g in v))


def main():
    args = sys.argv[1:]
    if args == ["--check"]:
        from step import check
        return check.main()
    if args:
        return one(args[0], args[1:])
    rows, points = [], []
    for name in MAIN:
        for r in cases(mf.load(name)):
            rows.append(r)
            show([r], head=len(rows) == 1)
        points += curve(mf.load(name))
    for name in mf.names():
        if name not in MAIN:
            rows.append(row(mf.load(name), 32000))
            show(rows[-1:], head=False)
    show_curve(points)
    (ROOT / "results/whole_step.json").write_text("[" + ",\n ".join(json.dumps(r) for r in rows) + "]\n")
    (ROOT / "results/gap_curve.json").write_text("[" + ",\n ".join(json.dumps(r) for r in points) + "]\n")
    page(rows)


if __name__ == "__main__":
    main()
