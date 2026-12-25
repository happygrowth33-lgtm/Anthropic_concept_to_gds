"""swiglu_q4 against ref.py, bit for bit; ref.py against float64 is in accuracy.py."""
import os

import cocotb
import numpy as np
import ref
from streams import Sink, Source, play, reset, rng, save, words

P = dict(kv.split("=") for kv in os.environ["VEC_PARAMS"].split(",") if kv)
SB_W, Q_LG = int(P.get("SB_W", 21)), int(P.get("Q_LG", 5))


def beats(g, u):
    """16 gates and 16 ups per row in the order of the tile: lane p = [gate 4p..4p+3, up 4p..4p+3]."""
    n = len(g)
    return words(np.stack([g.reshape(n, 4, 4), u.reshape(n, 4, 4)], 2).reshape(n, 32), 58)


async def run(dut, g, u, seed, gap=0.0, stall=0.0, exp_i=0, exp_o=0, cut=0):
    r = rng(1, seed)
    n = len(g)
    side = r.integers(0, 1 << SB_W, n)
    await reset(dut, cfg_exp_i=exp_i, cfg_exp_o=exp_o, y_valid=0, x_ready=0)
    src = Source(dut, "y_valid", "y_ready", (dict(y_data=d, y_side=int(t)) for d, t in zip(beats(g, u), side)), gap)
    snk = Sink(dut, "x_valid", "x_ready", ["x_side", "x_data"], n, stall)
    await play(dut, [src], [snk], r, cut=cut)
    if cut:
        return None
    want = ref.fp4_word(*ref.swiglu(g, u, exp_i, exp_o))
    bad = [i for i in range(n) if snk.got[i] != (int(side[i]), int(want[i]))]
    assert not bad, f"{len(bad)} of {n} words differ, first {bad[0]}: got {snk.got[bad[0]][1]:018x}, expected {int(want[bad[0]]):018x}"
    return src, snk


def sums(r, n, lo, hi):
    """Sums with 20 fraction bits, magnitudes spread evenly over the powers of two lo..hi."""
    m = np.exp2(r.uniform(lo, hi, (n, 16))) * r.choice([-1, 1], (n, 16))
    return np.clip(np.rint(m * 2.0**20), -2.0**57, 2.0**57 - 1024).astype(np.int64)


@cocotb.test()
async def typical_values(dut):
    """Normal numbers of the size a trained model has, stalls on both sides."""
    r = rng(2)
    g, u = (np.rint(r.normal(0, s, (3000, 16)) * 2**20).astype(np.int64) for s in (2.0, 1.5))
    await run(dut, g, u, 1, gap=0.3, stall=0.3)


@cocotb.test()
async def every_size(dut):
    """Blocks of one size each, from the last bit of the sum to its first."""
    r = rng(3)
    n = 3000
    c, d = r.uniform(-20, 37, (n, 1)), r.uniform(-20, 37, (n, 1))
    g, u = sums(r, n, np.maximum(c - 3, -20), c), sums(r, n, np.maximum(d - 3, -20), d)
    g = np.where(r.random((n, 1)) < 0.6, np.rint(r.normal(0, 3, (n, 16)) * 2**20).astype(np.int64), g)
    await run(dut, g, u, 2, stall=0.1)


@cocotb.test()
async def corners(dut):
    """Zeros, the largest and smallest sums, single large values, blocks that hit a halfway case."""
    r = rng(4)
    big, small = (1 << 57) - 1, -(1 << 57)
    pool = np.array([0, 0, 1, -1, 2, big, small, big - 1, 1 << 20, -(1 << 20), 3 << 19, 1 << 27, -(1 << 27), (1 << 27) - 1, 1 << 40])
    g, u = pool[r.integers(0, len(pool), (1500, 16))], pool[r.integers(0, len(pool), (1500, 16))]
    g[:4], u[:4] = 0, 0
    g[4:8], u[4:8] = big, big
    # SiLU(x) = x for large x: small whole numbers as products reach the exact borders of the codes and scales
    k = 1000
    gg = np.full((k, 16), 64 << 20)
    uu = r.integers(-96, 97, (k, 16)) << r.integers(4, 21, (k, 1))
    await run(dut, np.concatenate([g, gg]), np.concatenate([u, uu]), 3, gap=0.1, stall=0.2)


@cocotb.test()
async def moved_binary_point(dut):
    r = rng(5)
    for k, (a, b) in enumerate([(-5, 3), (4, -6), (-32, 31), (31, -32)]):
        s = 20 - a
        g, u = (np.clip(np.rint(r.normal(0, 2, (300, 16)) * 2.0**s), -2.0**57, 2.0**56).astype(np.int64) for _ in range(2))
        await run(dut, g, u, 10 + k, exp_i=a, exp_o=b, stall=0.2)


@cocotb.test()
async def long_stop(dut):
    """The consumer stops for longer than the queue can hold, again and again."""
    r = rng(6)
    g, u = sums(r, 1500, -6, 4), sums(r, 1500, -6, 4)
    await run(dut, g, u, 20, stall=lambda now: 0.0 if now // 97 % 2 else 1.0)


@cocotb.test()
async def reset_in_traffic(dut):
    """Reset with the pipeline and the queues full; nothing of the old words may come out."""
    r = rng(8)
    for k in range(4):
        g, u = sums(r, 400, -6, 4), sums(r, 400, -6, 4)
        await run(dut, g, u, 40 + k, stall=(0, 0.5, 1.0, 0.9)[k], cut=(30, 61, 90, 47)[k])
        await run(dut, g[:60], u[:60], 50 + k, stall=0.1)


@cocotb.test()
async def full_rate(dut):
    """One block per cycle without a gap; the time through the unit."""
    r = rng(7)
    n = 2000
    g, u = sums(r, n, -4, 4), sums(r, n, -4, 4)
    src, snk = await run(dut, g, u, 30)
    span = snk.last - snk.first + 1
    assert (src.last - src.first + 1 == n and span == n) or Q_LG < 5, f"{n} words took {src.last - src.first + 1} cycles in, {span} out"
    res = dict(words=n, cycles_in=src.last - src.first + 1, cycles_out=span, latency=snk.first - src.first)
    save("swiglu", res)
    dut._log.info(f"SWIGLU {res}")
