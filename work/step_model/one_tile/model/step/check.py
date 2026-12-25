"""Tests of the whole-step model: python model/whole_step.py --check. Every test returns the number that counts, its limit, and what it looked at.

  bytes     an expert takes the bytes that package_model.py and the test bench count for it, and a step has the operations of package_model.py; planes hold what a
            second reader calculated from the published die
  channel   the time of the experts against model/channel.c with the same gaps and the same ring, with and without experts in HBM, for two expert tiles per channel
            and for one, also with six and with eight flash stacks; channel.c itself is held against every RTL run, all with two tiles
  roofline  with everything but the flash free, the flash never waits
  overlap   with HBM, vector tiles and ways free, and all work at once, the step meets package_model.py. What is left: the FP8 products do not fill the
            tiles (rectangles, whole rounds, outputs filled up to 32, 64 or 128), and package_model.py knows no such loss
  order     work in its real order is never faster than all work at once
  more      more of a resource never makes a step longer, half of it never shorter, but for 0.15 %: work that runs faster takes HBM's time in a shorter time,
            and the ring may get a little less of it
  gap       a longer gap never makes a step shorter; 64 part slots are never faster than 128
  packages  eight flash stacks of 8 dies are the same as four of 16 if nothing else changes; with a heat limit no stack is read faster than that, and the step is as
            long as its bytes take at this rate, but for the longer layers; with every expert in HBM the flash is not read; the speed of attention that
            package_model.py starts from is that of the tiles in the base
  writes    writing blocks again costs nothing if it fits into the pauses, else what does not fit, and never less than that; spread over the planes it costs no more
            than the planes that a layer leaves out, and no room for requests
Then errors are planted one by one; each must fail in at least one test.
"""
import contextlib
import copy
import io
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import package_model as pm

from . import chain, flash
from . import modelfile as mf
from . import step as whole
from .package import CHANNELS, Package
from .step import Experts, Step, spread

MAIN = {"minimax-m4": "m4", "deepseek-v4.1-flash": "v41f"}
SOME = (*MAIN, "kimi-k3", "gpt-oss-120b")                               # one of each kind: chosen lists, shared lists, linear attention, small experts
FREE = 1e6
RESOURCES = ("flash", "hbm", "tiles", "vector", "experts", "bridge", "ports", "latency")
# numbers of parts: what counts as more (a step may never get longer) and as less (never shorter)
PARTS = dict(tiles=((72, 80, 96, 128), (56, 32)), hbm=((10, 12), (6, 4)), flash=((5, 6, 8), (3,)), lanes=((768,), (192,)), clock=((1.1,), (0.9, 0.739)), slots=((256,), (64,)),
             fp4=((), (1,)), planes=((192,), (96, 64)), units=((128,), (32,)), waves=((8,), (2, 1)), row=((8,), (2,)), link=((256,), (96,)), bridge=((472,), (118,)))


def us(m, ctx, p, n=128):
    return Step(m, ctx, min(n, max(1, Step(m, ctx, n, p).most()[0])), p).best()["us"]


# --------------------------------------------------------------------- the tests
def test_bytes(names):
    worst = 0.0
    for name, short in MAIN.items():
        a, b = mf.expert_bytes(mf.load(name), mf.load(name)["moe"]["weight"]), CHANNELS * sum(pm.MODELS[short].size)
        ops, p = Step(mf.load(name), 294000, 128).operations(), pm.MODELS[short]
        worst = max(worst, abs(a / b - 1), abs(ops / (2 * 128 * p.qtok * p.layers * p.topk * p.expert_w) - 1))
    room = {planes: Step(mf.load("minimax-m4"), 294000, 128, Package(planes=planes)).most()[0] for planes in (114, 94, 72)}
    return worst + (room != {114: 85, 94: 17, 72: 0}), 1e-9, f"requests of MiniMax M4 with 294,000 tokens by planes: {room}"


def test_channel(names):
    """The same step twice in channel.c, the second one counts. What that program does not know is left out: sums in HBM, shared experts, the network, second passes."""
    worst, some = (0.0, ""), [dict(fp4=tiles, **x) for tiles in (2, 1) for x in (dict(), dict(slots=64), dict(hbm=5), dict(tr=3.0), dict(pins=24, ring=0.3), dict(pins=48, ring=0.3, hbm=5))]
    some += dict(flash=6, hbm=6, fp4=1, tiles=80), dict(flash=6, hbm=6, tiles=32), dict(flash=8, hbm=4, fp4=1, tiles=64), dict(flash=8, high=8, hbm=4, fp4=1, tiles=112)
    for name, short in MAIN.items():
        for ctx in (8000, 294000):
            for p in (Package(plan="", **x) for x in some):
                m, closed, gaps, share = mf.load(name), 0.0, [], []
                s = Step(m, ctx, 128, p)                                # whether so many requests have a place does not matter here
                r = s.best()
                for i, x in enumerate(r["layers"]):
                    e = copy.copy(s.keep(Experts, x.kinds[-1], s.q))
                    e.sums = e.network = e.results = e.beside = e.data = 0.0
                    e.ways = [(0.0, 0.0, 256e3 * p.fp4 * s.channels)]
                    g = x.gap + r["end"] * (i == 0)
                    closed += float(e.time(g, x.ring)[0])
                    gaps.append(g), share.append(min(1.0, x.ring / g / s.wr))
                ring = max(x.ring for x in r["layers"]) / s.channels
                c = pm.channel(gaps * 2, m["moe"]["experts"] // p.groups, True, (s.rd / s.channels, s.wr / s.channels), ring + 1, link=s.stream / s.channels, tr=2.0, dt=r["layers"][0].read / 1000, warm=len(gaps),
                               m=pm.MODELS[short], share=share * 2, slots=p.slots, tiles=p.fp4, pins=p.pins)
                worst = max(worst, (abs(closed / (c["layer_us"] * len(gaps)) - 1), f"{name} {ctx}, {p.flash} + {p.hbm} stacks, {p.slots} slots, {p.tr} us, {p.pins} pinned, {p.fp4} expert tiles"))
    with contextlib.redirect_stdout(io.StringIO()) as text:
        rtl = pm.check()
    return worst[0], 0.015, f"worst {worst[1]}; {text.getvalue().splitlines()[-1]}" + (" TOO MUCH" if rtl > 0.03 else "")


def test_roofline(names):
    worst = 0.0, ""
    for name in names:
        m = mf.load(name)
        if m.get("moe"):
            r = Step(m, 32000, 32, Package(plan="", ring=0.0, control=0.0, faster=tuple((x, FREE) for x in RESOURCES if x != "flash"))).best()
            worst = max(worst, (1 - r["read"] / r["us"], name))
    return worst[0], 0.002, f"{len(names)} models, worst {worst[1]}"


def test_overlap(names):
    worst, text = 0.0, []
    for name, short in MAIN.items():
        for ctx in (114400, 294000):
            p = Package(plan="", overlap=True, faster=tuple((x, FREE) for x in ("hbm", "vector", "bridge", "ports")))
            s = Step(mf.load(name), ctx, 128, p)
            mine, other = s.n * s.accept / s.best()["us"] * 1e6, pm.package(short, f8=p.fp8 * p.tile_use, hbm=FREE, ctx=round(ctx / 1e3))["tok_s"]
            worst = max(worst, abs(mine / other - 1))
            text.append(f"{name} {ctx}: {mine:.0f} and {other}")
    return worst, 0.06, ", ".join(text)


def test_order(names):
    """Without the writes of the flash, which need pauses: work that overlaps leaves none."""
    worst = -1.0, ""
    for name in names:
        m = mf.load(name)
        for ctx in (8000, 114400):
            worst = max(worst, (us(m, ctx, Package(plan="", overlap=True)) / us(m, ctx, Package(plan="")) - 1, f"{name} {ctx}"))
    return worst[0], 0.001, f"{len(names)} models, closest {worst[1]}"


def test_more(names):
    """The number of flash stacks counts only with large experts. With small ones (gpt-oss-120b) eight stacks are 1.6 % slower than four, and rightly so: every
    stack that worked for a token sends back a sum of its own."""
    found = []
    for name in names:
        m = mf.load(name)
        for p in (Package(), Package(fp4=1, plan="")) if name in MAIN else (Package(),):
            n = min(128, max(1, Step(m, 32000, 128, p).most()[0]))
            base = us(m, 32000, p, n)
            tries = [((f"{r} x {x}", replace(p, faster=((r, x),))), x > 1) for r in RESOURCES for x in (0.5, 1.1, 4.0)]
            if name in SOME:
                tries += [((f"{k} {v}", replace(p, **{k: v})), more) for k, both in PARTS.items() if k != "flash" or name in MAIN
                          for more, vs in zip((True, False), both) for v in vs]
            for (what, q), more in tries:
                t = Step(m, 32000, n, q).best()["us"] / base - 1
                found.append((t if more else -t, f"{name}, {what}" + ", one expert tile" * (p.fp4 == 1)))
    found.sort(reverse=True)
    # 0.15 %: attention that runs faster takes the time of HBM in one piece, and the ring gets a little less of it. Worst case: 0.102 %, step-5-preview with
    # 10 % faster tiles. Only a slower schedule would win that back, and the model does not look for one. One expert tile: without the writes of the flash. They need
    # pauses of whole programs (75 us), and a layer that gets faster can leave a shorter one: with them 0.44 % at most
    return found[0][0], 0.0015, f"{len(found)} pairs, worst: " + "; ".join(f"{w} {100 * t:+.2f} %" for t, w in found[:4])


def test_gap(names):
    worst = -1.0, ""
    for name in MAIN:
        m = mf.load(name)
        runs = {slots: [Step(m, 294000, 128, Package(slots=slots)).held_up(g) for g in range(0, 1401, 100)] for slots in (64, 128)}
        for slots, t in runs.items():
            worst = max([worst] + [(a / b - 1, f"{name}, {slots} slots") for a, b in zip(t, t[1:])])
        worst = max([worst] + [(b / a - 1, f"{name}, 64 against 128 slots") for a, b in zip(runs[64], runs[128])])
    return worst[0], 1e-9, f"worst {worst[1]}"


def test_writes(names):
    """With 128, 64 and 16 pages at a time: the step grows by no more than the writes take, and by no less than what does not fit into the pauses."""
    worst = 0.0, ""
    for name in names:
        m = mf.load(name)
        for units in (128, 64, 16):
            p = Package(units=units)
            s, free = Step(m, 114400, 128, p), Step(m, 114400, 128, replace(p, plan=""))
            if not s.streams:
                continue
            a, b, (pages, blocks) = s.best(), free.best(), s.flash_work()
            held = max(pages * p.program / units, blocks * p.erase / p.erases)
            idle = b["us"] - b["read"]                                  # all the time in which the flash does not read
            least, most = b["us"] + max(0.0, held - idle), b["us"] + held
            worst = max(worst, (least / a["us"] - 1, f"{name}, {units} at a time"), (a["us"] / most - 1, f"{name}, {units} at a time"))
    for name in MAIN:                                                   # at 3 us the flash is slower with every plane less
        p = Package(tr=3.0)
        free, (s, r, aside) = Step(mf.load(name), 294000, 128, replace(p, plan="")), spread(mf.load(name), 294000, 128, p)
        longer, what = r["us"] / free.best()["us"], f"{name}, spread, {aside} planes left out"
        worst = max(worst, (1 / longer - 1, what), (longer * (p.planes - aside) / p.planes - 1, what), (float(s.most() != free.most()), what))
    return worst[0], 0.001, f"worst {worst[1]}"


def test_packages(names):
    worst = 0.0, ""
    for name in MAIN:
        m, p = mf.load(name), Package()
        free = Step(m, 294000, 128, p).best()
        worst = max(worst, (abs(us(m, 294000, replace(p, flash=8, high=8)) / free["us"] - 1), f"{name}, eight stacks"))
        for cool in (0.3, 0.6, 1.2, 2.0, 3.0):
            s = Step(m, 294000, 128, replace(p, cool=cool))
            r = s.best()
            least = max(free["us"], r["read"] * s.stream / (cool * 1e6 * p.flash))
            most = least + sum(max(0.0, x.us - least / len(r["layers"])) for x in r["layers"])
            worst = max(worst, (least / r["us"] - 1, f"{name}, {cool} TB/s, too fast"), (r["us"] / most - 1, f"{name}, {cool} TB/s, too slow"))
    m, p = mf.load("deepseek-v4.1-flash"), Package()
    full = Step(m, 294000, 128, replace(p, hbm_stack=48.0, pins=m["moe"]["experts"] // p.groups)).best()
    worst = max(worst, (full["read"], "every expert in HBM"), (abs(round(p.fp8 * 0.85, 2) / pm.F8 - 1), "speed of attention"))
    return worst[0], 0.001, f"worst {worst[1]}"


TESTS = dict(bytes=test_bytes, channel=test_channel, roofline=test_roofline, overlap=test_overlap, order=test_order, more=test_more, gap=test_gap, packages=test_packages, writes=test_writes)


# -------------------------------------------------------------- planted errors
@contextlib.contextmanager
def patched(place, name, value):
    old = getattr(place, name)
    forget = lambda: [f() for f in (chain.split.cache_clear, chain.jobs.cache_clear, whole.crowd.cache_clear, whole.CHAINS.clear)]
    setattr(place, name, value), forget()
    try:
        yield
    finally:
        setattr(place, name, old), forget()


def no_rest(tiles):
    """Only rectangles that use every row of a half: with 80 tiles per die, five rows, few are left."""
    rows = tiles // 8
    return {a * b: 8 // a * (rows // b) for a in (1, 2, 4, 8) for b in (1, 2, 3, 4, 6, 8, 12, 16) if rows % b == 0}


def no_padding(m, fmt):
    e = m["moe"]
    return round((2 if e.get("gated", True) else 1) * e["input"] * e["width"] * 1.5 * mf.BYTES[fmt] / CHANNELS) * CHANNELS


def free_ring(self, gap, ring, work=0.0):
    """The ring is read without taking any of HBM's time."""
    t = self.step
    return np.maximum(work + self.read, gap + (self.fresh - np.minimum(ring, np.maximum(0.0, gap - work) * t.stream)) / t.stream), 0.0 * gap


def two_tiles(self, ring, more, rate):
    """One expert tile per channel, counted as if the ring had a tile of its own."""
    return np.maximum((self.fresh - ring) / self.step.stream, (ring + more) * self.slow)


PLANTED = {
    "only rectangles that leave no row of tiles idle": (chain, "places", no_rest, ("more",)),
    "pages of an expert are not filled up": (mf, "expert_bytes", no_padding, ("bytes",)),
    "reading the ring takes no time of HBM": (Experts, "time", free_ring, ("channel",)),
    "one expert tile does the work of two": (Experts, "single", two_tiles, ("channel",)),
    "writes of the flash cost no time": (flash, "held", lambda p, pages, blocks: 0.0, ("writes",)),
    "work of the attention tiles is left out where all work overlaps": (whole, "TILES", chain.VECTOR, ("overlap",))}


def main():
    names, bad = mf.names(), 0
    for name, test in TESTS.items():
        value, limit, text = test(names)
        fail = value > limit or "TOO MUCH" in text
        bad += fail
        print(f"{'FAIL' if fail else 'ok':4s} {name:9s} {100 * value:+8.3f} %, limit {100 * limit:.3f} %   {text}", flush=True)
    for what, (place, name, value, tests) in PLANTED.items():
        with patched(place, name, value):
            seen = [t for t in tests if (r := TESTS[t](SOME[:3])) and r[0] > r[1]]
        bad += not seen
        print(f"{'ok' if seen else 'FAIL':4s} planted: {what}: {'seen by ' + ', '.join(seen) if seen else 'NOT SEEN'}", flush=True)
    print("all tests hold" if not bad else f"{bad} tests failed")
    sys.exit(bad > 0)
