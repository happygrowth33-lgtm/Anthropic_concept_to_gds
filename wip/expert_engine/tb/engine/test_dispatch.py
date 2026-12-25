"""The dispatcher against models of the channels: every token meets every expert it chose, once, with the right words."""
import json
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from streams import rng

WORK = Path(os.environ["WORK"])
P = {k: int(v) for k, v in (a.split("=") for a in os.environ["ENG_PARAMS"].split(",") if a)}
NCH, ROWS, PART_LG = P.get("NCH", 2), P.get("ROWS", 4), P.get("PART_LG", 4)
clock = None


def pack(v, w):
    return sum(int(x) << (w * i) for i, x in enumerate(v))


def draw(r, tokens, k, experts, skew=0.0, everyone=(), nobody=()):
    """(tokens, k) different experts per token; `everyone` is chosen by all tokens, `nobody` by none."""
    w = 1.0 / np.arange(1, experts + 1) ** skew
    w[list(nobody) + list(everyone)] = 0
    w = r.permuted(w) if not everyone and not nobody else w
    out = np.array([np.r_[list(everyone), r.choice(experts, k - len(everyone), replace=False, p=w / w.sum())] for _ in range(tokens)], int)
    return r.permuted(out, axis=1)


def spaces(g, i, live, back, lead=1):
    """Split of the activation RAM: (gate+up, down) spaces of the two makers, in lines of 4 words."""
    s, q = live[0] + back[0], live[1] + back[1]
    assert s <= 4 and q <= 8
    ones = lambda n, at: ((1 << n) - 1) << at
    return dict(cfg_sa=pack([n * g if n < s else 0 for n in range(4)], 10), cfg_qa=pack([s * g + n * i if n < q else 0 for n in range(8)], 10),
                cfg_smask=pack([ones(live[0], 0), ones(back[0], live[0])], 4), cfg_qmask=pack([ones(live[1], 0), ones(back[1], live[1])], 8), cfg_lead=lead)


async def run(dut, r, picks, nf, nr=0, first=0, h=2, i=2, live=(1, 3), back=(1, 1), lead=1, tl=(8,) * 4, tb=(6,) * 4, ring=2.0, rest=20, srest=20, att=200, quiet=False):
    """h, i: inputs of gate+up and of down / 64; tl, tb: cycles for 64 inputs of a group on the link and from HBM, per channel; ring in experts."""
    global clock
    layers, (tokens, k) = len(picks), picks[0].shape
    mem = np.zeros((layers, 1024, 8), np.uint32)
    mem[:, :tokens, :k] = r.integers(0, 1 << 16, (layers, tokens, k)).astype(np.uint32) << 16 | np.stack(picks).astype(np.uint32)
    mem[:, :tokens, k:] = 0xffff
    (WORK / "picks.hex").write_text("\n".join(f"{v:08x}" for v in mem.ravel()) + "\n")
    g = (i * 64 // (16 * NCH), h * 64 // (32 * NCH))
    cfg = dict(cfg_nf=nf, cfg_nr=nr, cfg_first=first, cfg_k=k, cfg_pitch=7, cfg_down=4, cfg_rwords=50, cfg_rdown=30, cfg_rbase=4096, cfg_lines=pack([h, i], 8),
               cfg_g=pack(g, 5), cfg_tl=pack([round(3 * t) for t in tl], 16), cfg_tb=pack([round(3 * t) for t in tb], 16), cfg_ring=int(ring * (g[0] * h + g[1] * i)), cfg_rest=rest, cfg_srest=srest,
               cfg_layers=layers, cfg_tokens=tokens, cfg_att=att, cfg_seed=int(r.integers(1, 1 << 31)), go=0, load=0, **spaces(h, i, live, back, lead))
    if clock is None or clock.done():
        clock = cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for step in (dict(cfg, rst_n=0), dict(load=1), dict(rst_n=1), dict(go=1)):      # away from the clock edge: a run can be repeated alone
        for _ in range(5):
            await FallingEdge(dut.clk)
        for a, b in step.items():
            getattr(dut, a).value = int(b)
    slow = 1 + 2 * (rest + srest) / 256 / (1 - max(rest, srest) / 256)
    patience = 3000 + int(20 * max(max(tl) * max(h, i), max(tb) * max(h, i)) * slow * max(g)) + 2 * att
    while not int(dut.done.value):
        await Timer(500, "ns")
        assert int(dut.errs.value) == 0, f"{int(dut.errs.value)} errors, see above"
        assert int(dut.idle_for.value) < patience, f"nothing moves for {patience} cycles in layer {int(dut.layers.value)}, {int(dut.sums.value)} sums are done"
    here = np.stack(picks)
    here = (here >= first) & (here < first + nf + nr)
    assert int(dut.sums.value) == here.any(2).sum(), "sums"
    n = {x: int(getattr(dut, x).value) for x in ("cycles", "stop", "store", "live", "jobs", "words", "n_up", "n_cm", "m_dn", "m_up", "m_wait")}
    lots = [np.bincount((p[(p >= first) & (p < first + nf + nr)] - first).ravel(), minlength=nf + nr) for p in picks]
    assert n["jobs"] == sum(-(-c[nf:] // ROWS).sum() for c in map(np.array, lots)) * sum(g) * NCH, "groups of resident experts"
    if not quiet:
        dut._log.info(f"DISPATCH {layers} layers, {tokens} tokens x {k}, {nf}+{nr} experts, longest list {max(map(max, lots))}: {n['cycles']} cycles, {n['live']} groups live, "
                      f"{n['store']} by way of the ring, {n['jobs']} resident, stream stopped {n['stop'] / NCH / n['cycles']:.1%}, network {n['words'] / 4 / n['cycles']:.1%} busy")
    return n


@cocotb.test()
async def plain(dut):
    r = rng(510)
    await run(dut, r, [draw(r, 24, 4, 8) for _ in range(4)], 8)


@cocotb.test()
async def quick_channels(dut):
    """Nobody rests: messages come as close to each other as they can."""
    r = rng(511)
    await run(dut, r, [draw(r, 48, 4, 8) for _ in range(4)], 8, rest=0, srest=0, tl=(1,) * 4, tb=(1,) * 4, att=10)


@cocotb.test()
async def skew(dut):
    """All tokens want expert 5, nobody wants 0, 3 and 11."""
    r = rng(512)
    await run(dut, r, [draw(r, 96, 4, 12, everyone=(5,), nobody=(0, 3, 11)) for _ in range(3)], 12)


@cocotb.test()
async def ends_are_empty(dut):
    """First and last expert without tokens, and a layer in which this stack has nothing to do at all."""
    r = rng(513)
    a = [draw(r, 32, 2, 8, nobody=(0, 1, 6, 7)) + 40 for _ in range(4)]
    a[1] = a[1] + 100
    await run(dut, r, a, 8, first=40)


@cocotb.test()
async def residents(dut):
    """The last three of eleven experts stay in HBM, one of them is wanted by everybody."""
    r = rng(514)
    await run(dut, r, [draw(r, 40, 4, 11, everyone=(9,), nobody=(2,)) for _ in range(4)], 8, nr=3)


@cocotb.test()
async def one_expert(dut):
    """Smallest layer: one expert in the stream, one resident."""
    r = rng(515)
    await run(dut, r, [draw(r, 20, 1, 4) for _ in range(5)], 1, nr=1, first=1)


@cocotb.test()
async def uneven_channels(dut):
    """One channel is four times slower than the other, HBM slower than the link."""
    r = rng(516)
    await run(dut, r, [draw(r, 48, 4, 10, skew=1.0) for _ in range(3)], 8, nr=2, tl=(16, 4, 7, 9), tb=(4, 20, 9, 6))


@cocotb.test()
async def random_runs(dut):
    """Ring of two experts, few spaces, everything random. A lock-up shows as "nothing moves"."""
    n, first_run = int(os.environ.get("RUNS", 60)), int(os.environ.get("RUN0", 0))
    tot = dict(cycles=0, live=0, store=0, jobs=0)
    for seed in range(first_run, first_run + n):
        r = rng(520, seed)
        nf, nr, k = int(r.integers(1, 14)), int(r.integers(0, 4)), int(r.integers(1, 9))
        experts = max(nf + nr + int(r.integers(0, 6)), k + 4)
        first = int(r.integers(0, experts - nf - nr + 1))
        tokens = int(r.integers(1, 25)) * int(r.choice([1, 2, 4]))
        every = tuple(int(x) for x in r.choice(experts, int(r.integers(0, min(k, 3))), replace=False))
        none = tuple(int(x) for x in range(experts) if x not in every and r.random() < 0.2)
        if experts - len(every) - len(none) < k:
            none = ()
        live, back = [(int(r.integers(1, 3)), int(r.integers(1, 5))) for _ in range(2)]
        h, i = [int(x) * (NCH // 2) for x in r.integers(1, 5, 2)]
        args = dict(nf=nf, nr=nr, first=first, h=h, i=i, live=live, back=back, lead=int(r.integers(0, 4)), tl=r.integers(1, 30, 4), tb=r.integers(1, 30, 4), ring=float(r.choice([2, 2, 2, 4])),
                    rest=int(r.choice([0, 20, 128, 200])), srest=int(r.choice([0, 20, 200])), att=int(r.choice([0, 100, 3000])))
        (WORK / "run.txt").write_text(f"seed {seed}: {tokens} tokens x {k}, {args}\n")       # an assertion ends the simulation at once
        try:
            res = await run(dut, r, [draw(r, tokens, k, experts, float(r.choice([0, 1.0])), every, none) for _ in range(int(r.integers(1, 6)))], quiet=True, **args)
        except AssertionError:
            dut._log.error(f"seed {seed}: {tokens} tokens x {k}, everyone wants {every}, {args}")
            raise
        for a in tot:
            tot[a] += res[a]
    dut._log.info(f"RANDOM {n} runs, {tot}")


# inputs / 64 of gate+up and of down, choices, tokens of a layer, spaces live and background, lead, cycles for 64 inputs at the rate of the link
PRODUCT = {"m4": (112, 80, 4, 1024, (1, 3), (1, 1), 1, 6), "v41f": (80, 36, 6, 768, (2, 3), (2, 3), 2, 17 / 3)}


@cocotb.test(skip=NCH != 16)
async def product(dut):
    """Load of the chain with all 16 channels, shapes and rates of the product, a quarter of the experts and of the choices of a layer."""
    path = Path(os.environ["RESULTS"], "engine_net.json")
    out = []
    for model, (h, i, k, tokens, live, back, lead, tl) in PRODUCT.items():
        layer = 24 * tl * (h * (i * 64 // (16 * NCH)) + i * (h * 64 // (32 * NCH)))         # cycles of 24 experts on the link
        for route, everyone in (("even", ()), ("one expert wanted by all", (7,))):
            r = rng(530, len(route))
            n = await run(dut, r, [draw(r, tokens // 4, k, 96, everyone=everyone) for _ in range(2)], 24, h=h, i=i, live=live, back=back, lead=lead, tl=(tl,) * 4, tb=(5,) * 4,
                          ring=12, rest=0, srest=0, att=round(0.235 * layer))
            out.append(dict(model=model, route=route, channels=NCH, rows=ROWS, experts=24, layers=2, cycles=n["cycles"], cycles_on_the_link=round(2 * layer),
                            words_out=n["words"], words_back=n["n_up"], commands=n["n_cm"], lanes_out_busy=round(n["words"] / 4 / n["cycles"], 4),
                            lanes_back_busy=round(n["n_up"] / 4 / n["cycles"], 4), command_lane_busy=round(n["n_cm"] / n["cycles"], 4),
                            lanes_out_busiest_1024_cycles=round(n["m_dn"] / 4096, 3), lanes_back_busiest_1024_cycles=round(n["m_up"] / 4096, 3),
                            longest_wait_for_a_place=n["m_wait"]))
            path.write_text("[" + ",\n ".join(map(json.dumps, out)) + "]\n")
