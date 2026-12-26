"""The whole engine, layer after layer: every sum of every token against the definition, bit for bit.

The activations and choices of a layer are computed here from the sums that the circuit has delivered for the
layer before, so nothing can be prepared in advance.
"""
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from m4 import pack_x
from net import Net, Shape
from streams import rng
from test_dispatch import pack, spaces

WORK = Path(os.environ["WORK"])
P = {k: int(v) for k, v in (a.split("=") for a in os.environ["ENG_PARAMS"].split(",") if a)}
NCH, ROWS, PART_LG, HA_W, MEM_LG = (P.get(k, v) for k, v in (("NCH", 2), ("ROWS", 4), ("PART_LG", 5), ("HA_W", 13), ("MEM_LG", 20)))
clock, seen = None, 0


async def step(dut, **values):
    """Inputs change away from the clock edge."""
    await FallingEdge(dut.clk)
    for k, v in values.items():
        getattr(dut, k).value = int(v)


def write_layer(codes, scales, picks, gates):
    x = np.stack([pack_x(c, s) for c, s in zip(codes, scales)]).reshape(-1, 4)
    (WORK / "x.hex").write_text("\n".join(f"{sum(int(w) << 72 * j for j, w in enumerate(line)):072x}" for line in x) + "\n")
    (WORK / "c.hex").write_text("\n".join(f"{int(g) << 16 | int(e):08x}" for g, e in zip(gates.ravel(), picks.ravel())) + "\n")


def read_sums(shape):
    """New lines of the file -> {token: FP32 codes}. Every eighth of a group must come once, in order, the end marked."""
    global seen
    with open(WORK / "sums.txt") as f:
        f.seek(seen)
        lines = f.read().splitlines()
        seen = f.tell()
    out, at = {}, {}
    gd = shape.grps[1]
    for ln in lines:
        c, t, i, last, h = ln.split()
        c, t, i = int(c), int(t), int(i)
        assert i == at.get((c, t), 0) and int(last) == (i == 4 * gd - 1), f"channel {c}, token {t}: part {i} after {at.get((c, t), 0) - 1}, end {last}"
        at[c, t] = i + 1
        n = 32 * (i // 4 * shape.nch + c) + 8 * (i % 4)
        out.setdefault(t, np.zeros(shape.hid, np.uint32))[n:n + 8] = np.frombuffer(bytes.fromhex(h), ">u4")[::-1]
    assert all(v == 4 * gd for v in at.values()) and len(at) == shape.nch * len(out), "sums are missing"
    return out


async def run(dut, r, shape, layers=3, tokens=24, k=4, experts=12, nf=8, nr=0, first=2, bias=None, wide=False, live=(1, 3), back=(1, 1), lead=1, ring=2.0,
              att=500, rest=0, tr=1000, retry=0, stall=0, hrate=205, hlat=100, hstop=0, wstop=0, quiet=False):
    """ring: in experts. Everything else as in Net and tb_engine."""
    global clock, seen
    net = Net(r, shape, layers, experts, nf, nr, first, tokens, k, bias, wide)
    net.write_flash(WORK / "flash.hex", MEM_LG)
    for c in range(NCH):
        net.write_hbm(WORK / f"hbm{c}.hex", c, 1 << HA_W)
    words = sum(shape.beats)                                # 256-byte words of an expert on a channel
    assert ring * words <= 1 << HA_W
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    await step(dut, rst_n=0, load=0, start=0, cfg_nf=nf, cfg_nr=nr, cfg_first=first, cfg_ktop=k - 1, cfg_s32=shape.per == 32,
               cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7), cfg_pad=pack(shape.pad, 6), cfg_pages=pack(shape.pages, 16),
               cfg_exp_i=net.exp_i & 63, cfg_exp_o=net.exp_o & 63, cfg_exp_d=net.exp_d & 63, cfg_ring=int(ring * words), cfg_rwords=words, cfg_rdown=shape.beats[0],
               cfg_tr=tr, cfg_lat=100, cfg_rate=192, cfg_retry_pm=retry, cfg_stall_pm=stall, cfg_hrate=hrate, cfg_hlat=hlat, cfg_hstop=hstop, cfg_wstop=wstop, cfg_rest=rest,
               cfg_seed=int(r.integers(1, 1 << 31)) | 1, cfg_layers=layers, cfg_tokens=tokens, cfg_lines=shape.lines[0], cfg_att=att, cfg_due=0, cfg_part=0, cfg_ahead=int(os.environ.get("AHEAD", 0)),
               **spaces(*shape.lines, live, back, lead))
    await Timer(5, "ns")
    await step(dut, load=1)
    await step(dut, load=0)
    await step(dut, rst_n=1)
    n_in = seen = 0                                         # the bench has begun a new file
    for layer in range(layers):
        codes, scales, picks, gates = net.inputs(layer)
        write_layer(codes, scales, picks, gates)
        want = net.sums(layer, codes, scales, picks, gates)
        n_in += sum(-(-n // ROWS) for n in np.bincount(picks.ravel(), minlength=experts)[first:first + nf + nr])
        await step(dut, cfg_due=NCH * len(want), start=1)
        await step(dut, start=0)
        still, last = 0, None
        await Timer(10, "ns")
        while not int(dut.ready.value):
            await Timer(500, "ns")
            now = [int(getattr(dut, n).value) for n in ("n_hbf", "n_hw", "n_hr", "n_live", "n_back", "n_sum")]
            still = still + 1 if now == last else 0
            last = now
            assert still * 500 < 20000 + att + 5 * tr, f"stuck in layer {layer}: {now}, {int(dut.n_done.value)} of {NCH * len(want)} sums"
        got = read_sums(shape)
        assert got.keys() == want.keys(), f"layer {layer}: sums for {len(got)} tokens instead of {len(want)}"
        bad = {t: int((got[t] != want[t]).sum()) for t in want if (got[t] != want[t]).any()}
        if bad:
            t = next(iter(bad))
            j = int(np.flatnonzero(got[t] != want[t])[0])
            raise AssertionError(f"layer {layer}: {sum(bad.values())} of {len(want) * shape.hid} sums wrong, tokens {list(bad)[:8]}; token {t}, output {j}: {got[t][j]:08x} instead of {want[t][j]:08x}")
        net.step(got)
    assert int(dut.viol.value) == 0, "a flash reader broke a rule"
    total = layers * nf * sum(shape.pages) * 4 * 64 * NCH
    n = {x: int(getattr(dut, x).value) for x in ("cycles", "n_hbf", "n_hw", "n_hr", "n_live", "n_back")}
    assert n["n_hbf"] <= total or retry, "more words from flash than there are"
    # Every group of every lot goes through one tile or the other, once.
    assert (n["n_live"] + n["n_back"]) == n_in * words * NCH, f"{n['n_live']} + {n['n_back']} beats in the tiles instead of {n_in * words * NCH}"
    n["lots"] = n_in
    if not quiet:
        dut._log.info(f"ENGINE {layers} layers, {tokens} tokens x {k}, {nf}+{nr} of {experts} experts {shape.hid}/{shape.inter} (scale per {shape.per}): all sums right, {n['cycles']} cycles, "
                      f"{n['n_live'] / (n['n_live'] + n['n_back']):.0%} live, {n_in} lots")
    return n


def wishes(experts, everyone=(), nobody=(), zipf=0.0):
    """Bias of the choices: some experts for all tokens, some for none, the others with a slope."""
    b = -zipf * np.log(np.arange(1, experts + 1.0))
    b[list(everyone)], b[list(nobody)] = 50, -50
    return b


@cocotb.test()
async def plain(dut):
    """Four layers of small experts, everything at its usual speed."""
    r = rng(550)
    await run(dut, r, Shape(NCH, 256, 256), layers=4)


@cocotb.test()
async def m4_like(dut):
    """Hidden 1,024, expert 640, a scale per 16, 4 choices; expert 5 is wanted by all 48 tokens, three by none."""
    r = rng(551)
    await run(dut, r, Shape(NCH, 1024, 640), tokens=48, experts=14, nf=12, bias=wishes(14, (5,), (2, 6, 13)), att=8000)


@cocotb.test()
async def v41f_like(dut):
    """Hidden 1,024, expert 768, a scale per 32, 6 choices, two spaces for gate+up parts on both sides."""
    r = rng(552)
    await run(dut, r, Shape(NCH, 1024, 768, 32), tokens=32, k=6, experts=16, nf=12, bias=wishes(16, (3,), (4, 13)), live=(2, 2), back=(1, 2), att=8000)


@cocotb.test()
async def many_tokens(dut):
    """96 tokens, all of them want experts 4 and 9; first and last expert of the stack are wanted by none."""
    r = rng(553)
    await run(dut, r, Shape(NCH, 256, 384), tokens=96, k=6, experts=14, nf=10, bias=wishes(14, (4, 9), (2, 11)), layers=3)


@cocotb.test()
async def residents(dut):
    """Three of eleven experts stay in HBM, all tokens want one of them, nobody wants another."""
    r = rng(554)
    await run(dut, r, Shape(NCH, 1024, 640), tokens=40, experts=13, nf=8, nr=3, bias=wishes(13, (11,), (10, 4)), att=8000)


@cocotb.test()
async def any_numbers(dut):
    """Scales from the whole range of E4M3: sums, products and results reach the ends of their formats."""
    r = rng(555)
    await run(dut, r, Shape(NCH, 256, 256), wide=True, nr=1)
    await run(dut, r, Shape(NCH, 512, 256, 32), wide=True, nr=1)


@cocotb.test()
async def rough_ride(dut):
    """Flash pages read twice, stalls everywhere, the store and the reader of the sums rest half of the time, HBM stands still
    now and then and takes no writes half of the time."""
    r = rng(556)
    await run(dut, r, Shape(NCH, 512, 384), tokens=40, rest=128, retry=100, stall=100, hstop=5, wstop=4, nr=2, experts=14, bias=wishes(14, (5,), (3,)))


@cocotb.test()
async def long_pauses(dut):
    """The next activations come so late that the ring of two experts is full and the stream stands."""
    r = rng(557)
    await run(dut, r, Shape(NCH, 512, 256), tokens=30, att=60000, ring=2.0)


@cocotb.test()
async def cut_and_again(dut):
    """Reset in the middle of a layer; the next run starts as if nothing had been."""
    r = rng(558)
    for us in (3, 9, 20):
        job = cocotb.start_soon(run(dut, r, Shape(NCH, 256, 256), quiet=True, nr=1))
        await Timer(us, "us")
        job.cancel()
        await step(dut, rst_n=0)
        await run(dut, r, Shape(NCH, 256, 256), layers=2, nr=1, quiet=True)


@cocotb.test()
async def random_runs(dut):
    """Shapes, choices, spaces, ring and speeds at random."""
    n, first = int(os.environ.get("RUNS", 4)), int(os.environ.get("RUN0", 0))
    tot = dict(cycles=0, lots=0, n_live=0, n_back=0)
    for seed in range(first, first + n):
        r = rng(560, seed)
        per, k = int(r.choice([16, 32])), int(r.integers(1, 9))
        u = 128 if per == 16 else 256
        hid, inter = (int(r.choice([m * u for m in range(1, 9) if m * u % (32 * NCH) == 0 and m * u <= 512])) for _ in range(2))
        shape = Shape(NCH, hid, inter, per)
        nf, nr = int(r.integers(1, 13)), int(r.integers(0, 4))
        experts = max(nf + nr + int(r.integers(0, 5)), k + 3)
        first_e = int(r.integers(0, experts - nf - nr + 1))
        every = r.choice(experts, int(r.integers(0, min(k, 3))), replace=False)
        none = [e for e in range(experts) if e not in every and r.random() < 0.2]
        if experts - len(none) < k:
            none = []
        live, back = [(int(r.integers(1, 3)), int(r.integers(1, 5))) for _ in range(2)]
        while (live[0] + back[0]) * shape.lines[0] + (live[1] + back[1]) * shape.lines[1] > 1 << P.get("XA_W", 9) - 2:
            live, back = [(1, max(1, q - 1)) for _, q in (live, back)]
        args = dict(layers=int(r.integers(2, 4)), tokens=int(r.integers(1, 65)), k=k, experts=experts, nf=nf, nr=nr, first=first_e, bias=wishes(experts, list(every), none, float(r.choice([0, 1.0]))),
                    wide=bool(r.random() < 0.3), live=live, back=back, lead=int(r.integers(0, 4)), ring=float(r.choice([2, 2, 2.5, 3])), att=int(r.choice([0, 300, 5000, 30000])), rest=int(r.choice([0, 30, 200])), tr=int(r.choice([100, 1000, 2000])),
                    retry=int(r.choice([0, 0, 50])), stall=int(r.choice([0, 100])), hrate=int(r.choice([205, 205, 512, 100])), hlat=int(r.choice([4, 100, 200])), hstop=int(r.choice([0, 0, 5])), wstop=int(r.choice([0, 0, 4])))
        (WORK / "run.txt").write_text(f"seed {seed}: {hid}/{inter} per {per}, {args}\n")       # an assertion ends the simulation at once
        try:
            res = await run(dut, r, shape, quiet=True, **args)
        except AssertionError:
            dut._log.error(f"seed {seed}: {hid}/{inter} per {per}, {args}")
            raise
        for a in tot:
            tot[a] += res[a]
    dut._log.info(f"RANDOM {n} runs, {tot}")
