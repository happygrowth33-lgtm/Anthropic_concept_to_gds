"""Scores to probabilities, against the exact definition (tb/attn/ref.py)."""
import cocotb
import numpy as np
import ref
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

NT = 16


async def start(dut, c, k):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    dut.rst_n.value = dut.n_v.value = 0
    dut.cfg_c.value, dut.cfg_k.value = c, k
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1


def split(v, w, n):
    return [v >> w * i & (1 << w) - 1 for i in range(n)]


async def feed(dut, blocks, seen=None, gap=lambda: 0, spread=4):
    """blocks: (first of job, tokens that count, scores [4, 16]). Row i follows row i - 1 by one cycle;
    a token takes `spread` cycles. Outputs are sampled just before the next block completes, and in
    every cycle for the callback `seen(cycle, last score cycles, outputs)`."""
    cyc, ends, out = 0, [], []
    pipe = [None] * 4                               # what row i delivers in this cycle

    async def tick(new=None, keep=False):
        nonlocal cyc, pipe
        pipe = [new] + pipe[:3]
        dut.n_v.value = sum((x is not None) << i for i, x in enumerate(pipe))
        dut.n.value = sum((int(x[2][i]) & (1 << 45) - 1) << 45 * i for i, x in enumerate(pipe) if x is not None)
        dut.n_j0.value, dut.n_msk.value = (new[0], new[1]) if new else (0, 0)
        if seen or keep:
            await ReadOnly()
            v = split(int(dut.p.value), 7, 64), split(int(dut.d.value), 6, 4), split(int(dut.den.value), 29, 4)
            if seen:
                seen(cyc, ends, v)
            if keep:
                out.append(v)
        await RisingEdge(dut.clk)
        cyc += 1

    for j0, count, n in blocks:
        for t in range(NT):
            # the block before is read in the last cycle in which it must still be there
            await tick((int(j0), int(t >= count), n[:, t]), keep=t == NT - 1 and bool(ends))
            if t == NT - 1:
                ends.append(cyc - 1)
            for _ in range(spread - 1 + gap()):
                await tick()
        for _ in range(48 if spread == 4 and gap() else 0):
            await tick()
    for i in range(30):
        await tick(keep=i == 29)
    return out


def expect(blocks, c, k):
    """-> per block (p codes [4, 16], rise [4], den [4])"""
    heads, res = None, []
    for j0, count, n in blocks:
        if j0:
            heads = [None] * 4, [0] * 4
        m, den = heads
        s = ref.scale(n, c, k)
        pp, dd = np.zeros((4, NT), np.uint8), [0] * 4
        for r in range(4):
            old = m[r]
            for t in range(count):
                f = int(s[r, t]) >> 12
                m[r] = f if m[r] is None else max(m[r], f)
            dd[r] = 0 if old is None or m[r] is None else min(m[r] - old, 63)
            if count:
                pp[r, :count] = ref.prob(s[r, :count] - m[r] * 4096)
            den[r] = (den[r] >> dd[r]) + int(ref.E4M3[pp[r]].sum())
        res.append((pp, dd, list(den)))
    return res


def compare(out, want):
    assert len(out) == len(want)
    for i, ((p, d, den), (wp, wd, wden)) in enumerate(zip(out, want)):
        assert p == wp.ravel().tolist(), f"block {i}: p {p} expected {wp.ravel().tolist()}"
        assert d == wd, f"block {i}: d {d} expected {wd}"
        assert den == wden, f"block {i}: den {den} expected {wden}"


@cocotb.test()
async def every_fraction(dut):
    """All 4,096 fractions at every distance 0 .. 19 below the reference, and far below."""
    c, k = 1 << 15, 15                              # s = n
    await start(dut, c, k)
    dist = list(range(20)) + [31, 32, 33, 47, 63, 64, 65, 127, 255, 511, 1000]
    q = (-np.array(dist)[:, None] * 4096 + np.arange(4096)).ravel()
    q = np.concatenate([q, np.zeros(-len(q) % 60, np.int64)]).reshape(-1, 4, 15)
    rng = np.random.default_rng(20261224)
    blocks = []
    for g in q:
        top = int(rng.integers(-512 - (int(g.min()) >> 12), 512))       # reference; no score below -512
        n = np.concatenate([g + top * 4096, np.full((4, 1), top * 4096 + 4095)], 1)
        blocks.append((True, 16, n))
    out = await feed(dut, blocks)
    compare(out, expect(blocks, c, k))
    dut._log.info(f"{q.size} scores: p, d and den exact")


@cocotb.test()
async def scaling(dut):
    """Any score, any scale: rounding down and saturation at both ends."""
    rng = np.random.default_rng(1)
    total = 0
    for c, k in [(47274, 25), (65535, 0), (1, 0), (65535, 63), (0, 5), (40000, 24), (32768, 40), (12345, 20), (65535, 33)]:
        await start(dut, c, k)
        blocks = []
        for i in range(120):
            w = int(rng.integers(1, 45))
            n = rng.integers(-(1 << w), 1 << w, (4, 16))
            n[rng.random((4, 16)) < 0.1] = (1 << 44) - 1
            n[rng.random((4, 16)) < 0.1] = -(1 << 44)
            blocks.append((rng.random() < 0.3 or i == 0, int(rng.integers(0, 17)), n))
        compare(await feed(dut, blocks), expect(blocks, c, k))
        total += 64 * len(blocks)
    dut._log.info(f"{total} scores exact")


@cocotb.test()
async def references(dut):
    """The reference over many blocks: small steps, jumps beyond 63, stand-still, masked blocks, new jobs."""
    c, k = 1 << 15, 15
    await start(dut, c, k)
    rng = np.random.default_rng(2)
    blocks, m = [], np.zeros(4)
    for i in range(1500):
        j0 = i == 0 or rng.random() < 0.05
        if j0:
            m = rng.integers(-500, 0, 4).astype(float)
        m = np.minimum(m + rng.choice([0, 0, 1, 2, 7, 40, 62, 63, 64, 65, 200], 4), 500)
        n = ((m[:, None] - rng.exponential(3, (4, 16))) * 4096).astype(np.int64)
        blocks.append((j0, int(rng.choice([16, 16, 16, 0, rng.integers(17)])), n))
    out = await feed(dut, blocks)
    want = expect(blocks, c, k)
    compare(out, want)
    dut._log.info(f"{len(blocks)} blocks exact, rises up to {max(max(w[1]) for w in want)}, den up to {max(max(w[2]) for w in want)}")


@cocotb.test()
async def timing(dut):
    """The cycles promised in the head of attn_exp.sv: from when to when each output holds."""
    c, k = 47274, 25
    await start(dut, c, k)
    rng = np.random.default_rng(3)
    blocks = [(i % 5 == 0, 16, rng.integers(-(1 << 24), 1 << 24, (4, 16))) for i in range(40)]
    want = expect(blocks, c, k)
    n = 0

    def seen(cyc, ends, v):
        nonlocal n
        p, d, den = v
        for b in range(max(0, len(ends) - 2), len(ends)):
            for r in range(4):
                age = cyc - ends[b] - r             # cycles since the row's last score
                nxt = cyc - ends[b + 1] - r if b + 1 < len(ends) else -1
                if age >= 5 and nxt < 5:
                    assert d[r] == want[b][1][r], f"d of row {r}, block {b}, {age} cycles after its last score"
                    n += 1
                if age >= 22 and nxt < 7:
                    assert p[16 * r:16 * r + 16] == want[b][0][r].tolist(), f"p of row {r}, block {b}, age {age}"
                    n += 1
                if age >= 22 and nxt < 5:
                    assert den[r] == want[b][2][r], f"den of row {r}, block {b}, age {age}"
                    n += 1

    compare(await feed(dut, blocks, seen, gap=lambda: int(rng.integers(0, 2))), want)
    dut._log.info(f"{n} samples in time")
