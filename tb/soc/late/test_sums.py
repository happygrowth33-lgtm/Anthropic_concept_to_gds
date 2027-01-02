"""Late flash channels with real tiles and small experts: every sum of every token bit for bit, every part and every lot by the written rules.

The reference is tb/engine/net.py (matrix by matrix, no groups, no order, no lots) and rules.py; both know nothing of late channels. The inputs of a layer are made from the
sums which the circuit has delivered for the layer before, so a wrong or a missing number cannot stay hidden.
  DIGEST = file: for every run a check sum over all outputs of the engine in every cycle, one of all events and one of all sums, to compare two circuits
  RUN0, RUNS  first seed and number of the random runs      BOUND  settings of the new circuit that are drawn from, "0" for the old one
  FAULT  number of a planted fault (mutate.py); after the first failure the other tests are not run any more
"""
import os
from copy import deepcopy
from hashlib import md5
from pathlib import Path

import cocotb
import numpy as np
import rules
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from m4 import pack_x
from net import Net, Shape
from streams import rng
from test_dispatch import pack, spaces

E = os.environ.get
WORK = Path(E("WORK"))
P = {k: int(v) for k, v in (a.split("=") for a in E("ENG_PARAMS").split(",") if a)}
NCH, ROWS, PART_LG, HA_W, MEM_LG, XA_W = (P.get(k, v) for k, v in (("NCH", 2), ("ROWS", 4), ("PART_LG", 5), ("HA_W", 13), ("MEM_LG", 20), ("XA_W", 9)))
BOUNDS = [int(b) for b in E("BOUND", "0,1,1,1,2,3").split(",")]
FAULT = int(E("FAULT", 0))
clock, loaded, stored, broken = None, None, {}, False       # stored: network, inputs and right sums of runs that differ only in what is late


class Stuck(AssertionError):
    pass


async def step(dut, **values):
    await FallingEdge(dut.clk)
    for k, v in values.items():
        getattr(dut, k).value = int(v)


async def reset(dut, **values):
    """Settings and a falling edge of rst_n between two edges of the clock: the bench opens its files at that edge, and no clock edge sees the circuits before their first reset."""
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    for k, v in values.items():
        getattr(dut, k).value = int(v)
    await Timer(200, "ps")
    dut.rst_n.value = 0


def digest(dut, title, cycles):
    """DIGEST = file: one line per run with the check sums of everything the bench has written down, so two circuits can be compared event by event and cycle by cycle."""
    if E("DIGEST"):
        with open(E("DIGEST"), "a") as f:
            f.write(f"{title}: {cycles} cycles, outputs {int(dut.seal.value):016x}, events {md5((WORK / 'events.txt').read_bytes()).hexdigest()}, sums {md5((WORK / 'sums.txt').read_bytes()).hexdigest()}\n")


def write_layer(codes, scales, picks, gates):
    x = np.stack([pack_x(c, s) for c, s in zip(codes, scales)]).reshape(-1, 4)
    (WORK / "x.hex").write_text("\n".join(f"{sum(int(w) << 72 * j for j, w in enumerate(line)):072x}" for line in x) + "\n")
    (WORK / "c.hex").write_text("\n".join(f"{int(g) << 16 | int(e):08x}" for g, e in zip(gates.ravel(), picks.ravel())) + "\n")


class Sums:
    """New lines of sums.txt -> {token: FP32 codes}. Every eighth of a group must come once, in order, with its end marked."""

    def __init__(self, shape):
        self.at, self.s = 0, shape

    def read(self):
        with open(WORK / "sums.txt") as f:
            f.seek(self.at)
            lines = f.read().splitlines()
            self.at = f.tell()
        out, at, gd, nch = {}, {}, self.s.grps[1], self.s.nch
        for ln in lines:
            c, t, i, last, h = ln.split()
            c, t, i = int(c), int(t), int(i)
            assert i == at.get((c, t), 0) and int(last) == (i == 4 * gd - 1), f"channel {c}, token {t}: part {i} after {at.get((c, t), 0) - 1}, end {last}"
            at[c, t] = i + 1
            n = 32 * (i // 4 * nch + c) + 8 * (i % 4)
            out.setdefault(t, np.zeros(self.s.hid, np.uint32))[n:n + 8] = np.frombuffer(bytes.fromhex(h), ">u4")[::-1]
        assert all(v == 4 * gd for v in at.values()) and len(at) == nch * len(out), "sums are missing"
        return out


def late_file(events, nf, shape):
    """events: (kind, channel, what, ns), what: parts since the reset (kind 1) or {page of the lane, lane} (kind 2)."""
    ev = sorted(events, key=lambda x: (x[0], x[1], x[2]))
    (WORK / "late.hex").write_text("".join(f"{k << 60 | c << 56 | w << 32 | n:016x}\n" for k, c, w, n in ev) + f"{0:016x}\n")


def first_page(shape, nf, part):
    """First page on a lane of a part, counted from the reset."""
    kind, e = {i: k for k, i in rules.order(nf).items()}[part % (2 * nf)]
    return (part // (2 * nf) * nf + e) * sum(shape.pages) + (shape.pages[0] if kind else 0)


def image(shape, nf, ch, part, k, lane):
    """Number of a page in the image of the bench: page k of a part on a lane of a channel."""
    return (ch << MEM_LG - (NCH - 1).bit_length() - 6) + (first_page(shape, nf, part) + k << 2 | lane)


async def run(dut, r, shape, layers=3, tokens=24, k=4, experts=12, nf=8, nr=0, first=2, bias=None, wide=False, live=(1, 3), back=(1, 1), lead=1, bound=1, ring=2.0,
              att=500, rest=0, tr=1000, retry=0, stall=0, hrate=205, hlat=100, hstop=0, wstop=0, late=(), copy=0, bad=None, quiet=False, same=None, rate=192):
    global clock, loaded, broken
    assert not (broken and FAULT), "an earlier test has found the fault"
    broken = True                                           # until the end of this run
    if same in stored:
        net, r.bit_generator.state = deepcopy(stored[same][0]), stored[same][1]
    else:
        net = Net(r, shape, layers, experts, nf, nr, first, tokens, k, bias, wide)
        if same:
            stored[same] = (deepcopy(net), r.bit_generator.state, {})
    fresh = not same or loaded != same                      # the memories of the bench keep their contents through a reset
    if fresh:
        net.write_flash(WORK / "flash.hex", MEM_LG)
        for c in range(NCH):
            net.write_hbm(WORK / f"hbm{c}.hex", c, 1 << HA_W)
    late_file(late, nf, shape)
    words = sum(shape.beats)
    assert ring * words <= 1 << HA_W
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    sp = spaces(*shape.lines, live, back, lead)
    await reset(dut, load=0, start=0, cfg_nf=nf, cfg_nr=nr, cfg_first=first, cfg_ktop=k - 1, cfg_s32=shape.per == 32,
               cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7), cfg_pad=pack(shape.pad, 6), cfg_pages=pack(shape.pages, 16),
               cfg_exp_i=net.exp_i & 63, cfg_exp_o=net.exp_o & 63, cfg_exp_d=net.exp_d & 63, cfg_ring=int(ring * words), cfg_rwords=words, cfg_rdown=shape.beats[0],
               cfg_tr=tr, cfg_lat=100, cfg_rate=rate, cfg_retry_pm=retry, cfg_stall_pm=stall, cfg_hrate=hrate, cfg_hlat=hlat, cfg_hstop=hstop, cfg_wstop=wstop, cfg_rest=rest,
               cfg_seed=int(r.integers(1, 1 << 31)) | 1, cfg_layers=layers, cfg_tokens=tokens, cfg_lines=shape.lines[0], cfg_att=att, cfg_due=0, cfg_part=0, cfg_bound=bound, cfg_fault=int(E("FAULT", 0)), cfg_copy=copy, cfg_span=max(1, nf * layers * sum(shape.pages) - 8), cfg_bad=image(shape, nf, *bad) if bad else 0xffffff, **sp)
    await Timer(5, "ns")
    if fresh:
        await step(dut, load=1)
        await step(dut, load=0)
    loaded = same
    await step(dut, rst_n=1)
    cut = lambda v, w, cnt: [v >> w * i & (1 << w) - 1 for i in range(cnt)]
    book = rules.Layers(WORK / "events.txt", NCH, ROWS, nf, nr, shape.grps, shape.units, cut(sp["cfg_sa"], 10, 4), cut(sp["cfg_qa"], 10, 8), first)
    sums, n = Sums(shape), dict(lots=0, live=0, groups=0, us=[])
    longest = max([x[3] for x in late if x[3] != 0xffffffff], default=0)
    for layer in range(layers):
        if same and layer in stored[same][2]:               # all layers before it were right, so its inputs are the same again
            codes, scales, picks, gates, want = stored[same][2][layer]
        else:
            codes, scales, picks, gates = net.inputs(layer)
            want = net.sums(layer, codes, scales, picks, gates)
            if same:
                stored[same][2][layer] = codes, scales, picks, gates, want
        write_layer(codes, scales, picks, gates)
        t0 = int(dut.cycles.value)
        await step(dut, cfg_due=NCH * len(want), start=1)
        await step(dut, start=0)
        still, last = 0, None
        await Timer(10, "ns")
        while not int(dut.ready.value):
            await Timer(500, "ns")
            now = [int(getattr(dut, x).value) for x in ("n_hbf", "n_hw", "n_hr", "n_live", "n_back", "n_sum")]
            still = still + 1 if now == last else 0
            last = now
            if still * 500 > 20000 + att + 5 * tr + 2 * longest:
                raise Stuck(f"stuck in layer {layer}: {now}, {int(dut.n_done.value)} of {NCH * len(want)} sums")
        await Timer(5, "ns")
        got = sums.read()
        seen = book.check(picks)
        n["lots"] += seen["lots"]
        n["groups"] += seen["groups"] * NCH
        n["live"] += sum(seen["groups_live"])
        n["us"].append(round((seen["end"] - t0) / 1000, 2))
        assert got.keys() == want.keys(), f"layer {layer}: sums for {len(got)} tokens instead of {len(want)}"
        if bad and bad[1] // (2 * nf) == layer:              # tokens of the expert with the lost page: their sums come and are wrong, nobody may use them
            e = {i: x for x, i in rules.order(nf).items()}[bad[1] % (2 * nf)][1]
            hurt = [t for t in want if (picks[t] == first + e).any()]
            n["hurt"] = [len(hurt), sum(bool((got[t] != want[t]).any()) for t in hurt)]
            got.update({t: want[t] for t in hurt})
        wrong = {t: int((got[t] != want[t]).sum()) for t in want if (got[t] != want[t]).any()}
        if wrong:
            t = next(iter(wrong))
            j = int(np.flatnonzero(got[t] != want[t])[0])
            raise AssertionError(f"layer {layer}: {sum(wrong.values())} of {len(want) * shape.hid} sums wrong, tokens {list(wrong)[:8]}; token {t}, output {j}: {got[t][j]:08x} instead of {want[t][j]:08x}")
        n["sums"] = n.get("sums", 0) + len(want) * shape.hid
        net.step({**got})
    assert int(dut.viol.value) == 0, "a flash reader broke a rule"
    copies = [[int(getattr(dut, x).value) >> 32 * i & 0xffffffff for i in range(NCH)] for x in ("n_copy", "x_copy")]
    assert sum(copies[1]) == 0, f"copies: {copies[1]} of {copies[0]} words are wrong or were not asked for"
    assert not copy or min(copies[0]) > 0, f"copies: {copies[0]} words have come"
    n["copies"] = sum(copies[0])
    n["cycles"] = int(dut.cycles.value)
    digest(dut, f"{shape.hid}/{shape.inter}/{shape.per} {nf}+{nr} of {experts}, {tokens} x {k}, bound {bound}, late {len(late)}", n["cycles"])
    n["late"] = sum(ln[0] in "HW" for ln in (WORK / "events.txt").read_text().splitlines())
    if not quiet:
        dut._log.info(f"SUMS {layers} layers, {tokens} tokens x {k}, {nf}+{nr} of {experts} experts {shape.hid}/{shape.inter} (scale per {shape.per}), bound {bound}: {n['sums']} sums right, {n['lots']} lots, "
                      f"{n['late']} of {len(late)} times late, {n['copies']} words copied, {n['live'] / max(1, n['groups']):.0%} of the groups straight from flash, layers {n['us']} us")
    broken = False
    return n


def wishes(experts, everyone=(), nobody=(), zipf=0.0):
    b = -zipf * np.log(np.arange(1, experts + 1.0))
    b[list(everyone)], b[list(nobody)] = 50, -50
    return b


def at_random(r, shape, nf, layers, events, longest):
    """Several channels late, several times, in both ways."""
    out, pages = [], set()
    for _ in range(events):
        c, part, ns = int(r.integers(NCH)), int(r.integers(2 * nf * layers)), int(np.exp(r.uniform(np.log(50), np.log(longest))))
        if r.random() < 0.6:
            out.append((1, c, part, ns))
        else:
            kind = {i: k for k, i in rules.order(nf).items()}[part % (2 * nf)][0]
            pg = first_page(shape, nf, part) + int(r.integers(shape.pages[kind]))
            if (c, pg) not in pages:
                pages.add((c, pg))
                out.append((2, c, pg << 2 | int(r.integers(4)), ns))
    return out


# format, choices and the product's register values of the two models, on small experts
FORMATS = {"M4": (Shape(NCH, 512, 512, 16), dict(k=4, live=(3, 4), back=(1, 2), lead=2)), "V4.1-Flash": (Shape(NCH, 512, 512, 32), dict(k=6, live=(2, 3), back=(2, 3), lead=2))}


@cocotb.test()
async def one_late(dut):
    """One channel late at the first part, in the middle, at the last part of a layer and across its end; the same layers undisturbed first. So few tokens that an expert has one or two
    lots, and a slower link: then a layer takes as long as its weights need from the flash, and a late channel is felt."""
    nf = 8
    for model, (shape, regs) in FORMATS.items():
        for bound in sorted(set(BOUNDS)):
            quiet = 0
            for c, part, ns in [(0, 0, 0), (NCH - 1, 3 * nf + 1, 5000), (0, 2 * nf, 3000), (NCH // 2, 4 * nf - 1, 5000), (0, 3 * nf, 20000)]:
                n = await run(dut, rng(700), shape, tokens=48 // regs["k"], nf=nf, att=1500, ring=3.0, rate=110, bound=bound, quiet=True, late=[(1, c, part, ns)] if ns else [], same=model, **regs)
                total = sum(n["us"])
                quiet = quiet or total
                dut._log.info(f"LATE {model}, bound {bound}, channel {c} at part {part} for {ns / 1000:g} us: layers {n['us']} us, {total - quiet:+.2f} us, {n['sums']} sums right, {n['live'] / n['groups']:.0%} straight from flash")
                # A hold of 8 us or less costs at most itself. A longer one just before the choices come may cost more (nothing is held back in the pause): it is printed, not judged.
                assert not bound or ns > 8000 or total <= quiet + ns / 1000 + 2, f"{total - quiet:.2f} us longer for {ns / 1000:g} us"


@cocotb.test()
async def nobody_and_few(dut):
    """Layers that nobody wants on this stack at all, parts that nobody wants, one expert in a layer (parts of many layers in the ring, so their numbers modulo 4 repeat)."""
    for bound in sorted(set(BOUNDS)):
        r = rng(701)
        await run(dut, r, Shape(NCH, 256, 256), tokens=12, nf=6, experts=16, first=4, bias=wishes(16, (), tuple(range(4, 10))), bound=bound, late=[(1, 0, 3, 4000), (1, NCH - 1, 13, 4000)], ring=3.0)
        await run(dut, r, Shape(NCH, 256, 256), tokens=12, nf=8, experts=12, first=0, bias=wishes(12, (3,), (0, 1, 4, 7)), bound=bound, late=[(1, 0, 17, 4000), (1, NCH - 1, 31, 4000)], ring=3.0)
        await run(dut, r, Shape(NCH, 256, 256), tokens=12, nf=1, layers=7, experts=6, first=0, k=3, bias=wishes(6, (0,)), bound=bound, late=[(1, 0, 2, 4000), (1, NCH - 1, 7, 4000), (1, 0, 9, 9000)], ring=8.0, att=3000)


@cocotb.test()
async def with_residents(dut):
    """Experts that stay in HBM beside a late channel."""
    for bound in sorted(set(BOUNDS)):
        r = rng(702)
        for nr in (1, 3):
            await run(dut, r, Shape(NCH, 512, 512), tokens=16, experts=13, nf=8, nr=nr, bias=wishes(13, (9,), (4,)), att=3000, bound=bound, ring=2.5, late=at_random(r, Shape(NCH, 512, 512), 8, 3, 8, 8000))


@cocotb.test()
async def with_copies(dut):
    """Copies from flash to HBM among the weights of a channel, some of them behind a part that is held back."""
    for bound in sorted(set(BOUNDS)):
        r, s = rng(706), Shape(NCH, 512, 512)
        for copy in (1, 6):
            await run(dut, r, s, tokens=12, att=3000, ring=3.0, back=(1, 2), bound=bound, copy=copy, late=at_random(r, s, 8, 3, 8, 8000))


@cocotb.test()
async def cut_and_again(dut):
    """A reset while channels wait for a late one; the next run starts as if nothing had been."""
    global broken
    for bound in sorted(set(BOUNDS) - {0}) or [0]:
        r = rng(703)
        for us in (4, 9, 14):
            job = cocotb.start_soon(run(dut, r, Shape(NCH, 256, 256), quiet=True, bound=bound, late=[(1, 0, 6, 50000)]))
            await Timer(us, "us")
            job.cancel()
            broken = False
            await step(dut, rst_n=0)
            await run(dut, r, Shape(NCH, 256, 256), layers=2, bound=bound, quiet=True, late=[(1, NCH - 1, 9, 2000)])


@cocotb.test()
async def same_cycle(dut):
    """The news that a part has come everywhere reaches channel 0 in the very cycle in which its own next part ends. The first run says how far apart the channels are, the others
    move the late one by single cycles, so one of them must hit it; a lost news holds the channel for good or lets it store too much."""
    shape = Shape(NCH, 256, 256)
    for bound in sorted(set(BOUNDS) - {0}) or [0]:
        delay, seen = 400, []
        for i in range(12):
            await run(dut, rng(708), shape, layers=1, tokens=8, experts=12, att=4500, ring=6.0, bound=bound, quiet=True, same="same_cycle", late=[(1, NCH - 1, 1, delay)])
            ends = [[int(x[1]) for x in (ln.split() for ln in (WORK / "events.txt").read_text().splitlines()) if x[0] == "E" and int(x[2]) == c] for c in (0, NCH - 1)]
            lag = [min((a - b for a in ends[0] if a >= b), default=0) for b in ends[1][3:12]]      # from a part of the last channel to the next one of the first
            seen.append((delay, min(lag)))
            # the news needs 2 * NCH + 3 cycles at most: bring the shortest way to 1, 2, 3 ... of them
            delay = delay + min(lag) - 1 if i == 0 else delay - 1
        dut._log.info(f"SAME CYCLE bound {bound}: (delay, cycles from the end of a part in the late channel to the next end in channel 0): {seen}")


@cocotb.test()
async def random_late(dut):
    """Everything at random: shapes, choices, spaces, ring, speeds, stops of HBM, and several channels late at any time."""
    n, first = int(E("RUNS", 6)), int(E("RUN0", 0))
    tot = dict(cycles=0, lots=0, sums=0, late=0, copies=0)
    for seed in range(first, first + n):
        r = rng(704, seed)
        per, k = int(r.choice([16, 32])), int(r.integers(1, 9))
        u = 128 if per == 16 else 256
        hid, inter = (int(r.choice([m * u for m in range(1, 9) if m * u % (32 * NCH) == 0 and m * u <= 512])) for _ in range(2))
        shape = Shape(NCH, hid, inter, per)
        nf, nr, layers = int(r.integers(1, 13)), int(r.integers(0, 4)), int(r.integers(2, 5))
        experts = max(nf + nr + int(r.integers(0, 5)), k + 3)
        first_e = int(r.integers(0, experts - nf - nr + 1))
        every = r.choice(experts, int(r.integers(0, min(k, 3))), replace=False)
        none = [e for e in range(experts) if e not in every and r.random() < 0.2]
        if experts - len(none) < k:
            none = []
        live, back = [(int(r.integers(1, 3)), int(r.integers(1, 5))) for _ in range(2)]
        while (live[0] + back[0]) * shape.lines[0] + (live[1] + back[1]) * shape.lines[1] > 1 << XA_W - 2:
            live, back = [(1, max(1, q - 1)) for _, q in (live, back)]
        ring = float(r.choice([2, 2, 2.5, 3, 4]))
        while ring * sum(shape.beats) > 1 << HA_W:
            ring /= 1.5
        args = dict(layers=layers, tokens=int(r.choice([int(r.integers(1, 9)), int(r.integers(1, 33))])), k=k, experts=experts, nf=nf, nr=nr, first=first_e, bias=wishes(experts, list(every), none, float(r.choice([0, 1.0]))),
                    wide=bool(r.random() < 0.3), live=live, back=back, lead=int(r.integers(0, 4)), bound=int(r.choice(BOUNDS)), ring=max(2.0, ring), att=int(r.choice([0, 300, 5000, 30000])),
                    rest=int(r.choice([0, 0, 30, 200])), tr=int(r.choice([100, 1000, 2000])), retry=int(r.choice([0, 0, 50])), stall=int(r.choice([0, 0, 100])), hrate=int(r.choice([205, 205, 512, 100])),
                    hlat=int(r.choice([4, 100, 200])), hstop=int(r.choice([0, 0, 5])), wstop=int(r.choice([0, 0, 4])), copy=int(r.choice([0, 0, 2, 8])), late=at_random(r, shape, nf, layers, int(r.integers(1, 13)), 10000))
        (WORK / "run.txt").write_text(f"seed {seed}: {hid}/{inter} per {per}, {args}\n")    # an assertion ends the simulation at once
        try:
            res = await run(dut, r, shape, quiet=True, **args)
        except AssertionError:
            dut._log.error(f"seed {seed}: {hid}/{inter} per {per}, {args}")
            raise
        for a in tot:
            tot[a] += res[a]
        dut._log.info(f"RANDOM seed {seed}: bound {args['bound']}, {nf}+{nr} experts, {res['lots']} lots, {res['sums']} sums right, {res['late']} times late, {res['copies']} words copied, {res['cycles']} cycles")
    dut._log.info(f"RANDOM {n} runs, {tot}")


@cocotb.test()
async def lost_page(dut):
    """A page that no read level brings back: it is reported, the stream goes on, only the sums of its expert are wrong. With a late channel at the same time."""
    for bound in sorted({*BOUNDS} | ({1, 2, 3} if max(BOUNDS) else {0})):
        r, s = rng(707), Shape(NCH, 512, 512)
        for bad, late in (((0, 19, 3, 2), [(1, NCH - 1, 18, 4000)]), ((NCH - 1, 24, 0, 1), [(1, NCH - 1, 22, 6000)]), ((0, 30, 1, 0), [(1, 0, 31, 9000)])):
            n = await run(dut, r, s, tokens=12, bias=wishes(12, (2 + dict((i, x) for x, i in rules.order(8).items())[bad[1] % 16][1],)), bound=bound, bad=bad, late=late, ring=3.0, att=3000, back=(1, 2))
            assert int(dut.lost.value) == 1, f"{int(dut.lost.value)} pages reported"
            dut._log.info(f"LOST bound {bound}: page {bad[2:]} of part {bad[1]} on channel {bad[0]} reported once, {n['hurt'][1]} of {n['hurt'][0]} tokens of its expert are wrong, all others right")


@cocotb.test()
async def stops_for_good(dut):
    """The link of one channel dies: nothing goes on, nothing false comes out, the layer never ends; a reset brings the engine back."""
    global broken
    for bound in sorted(set(BOUNDS)):
        r = rng(705)
        try:
            await run(dut, r, Shape(NCH, 256, 256), bound=bound, late=[(1, 0, 20, 0xffffffff)])
        except Stuck as e:
            parts = [int(dut.c_part.value) >> 32 * i & 0xffffffff for i in range(NCH)]
            broken = False
            dut._log.info(f"STOPPED bound {bound}: {e}; parts passed {parts}, lost pages told: {int(dut.lost.value)}")
        else:
            raise AssertionError("a layer ended without its weights")
        await run(dut, r, Shape(NCH, 256, 256), layers=2, bound=bound, quiet=True)
