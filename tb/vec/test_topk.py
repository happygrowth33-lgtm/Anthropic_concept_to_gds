"""block_topk against ref.py: which blocks, in which order, with which score code and length."""
import os

import cocotb
import numpy as np
import ref
from streams import Sink, Source, play, reset, rng, save, words

P = dict(kv.split("=") for kv in os.environ["VEC_PARAMS"].split(",") if kv)
K, BN_W, TAG_W, Q_LG = (int(P.get(k, v)) for k, v in (("K", 128), ("BN_W", 16), ("TAG_W", 8), ("Q_LG", 5)))
HEADS, WIN = 16, 4


class Query:
    """scores: (16 heads, blocks, 4 windows). A multiple of 8 blocks is sent; what lies behind the query's block is noise."""

    def __init__(self, scores, own, length=16, local=1, tag=0):
        self.scores = scores[:, :(own | 7) + 1]
        self.own, self.length, self.local, self.tag = own, length, local, tag % (1 << TAG_W)

    def beats(self, port):
        s = self.scores[8*port:8*port+8]
        return s.reshape(8, -1, 8, WIN).transpose(1, 0, 2, 3).reshape(-1, 8 * WIN)

    def expected(self, exp):
        best = ref.topk(self.scores, self.own, self.length, self.local, K, exp=exp)
        return [(self.tag, *b, int(i == len(best) - 1)) for i, b in enumerate(best)]


def beats(queries, port):
    for q in queries:
        for w in words(q.beats(port), 58):
            yield {f"s{port}_data": w}


async def run(dut, queries, seed, gap=(0.0, 0.0), stall=0.0, qgap=0.0, exp=0, cut=0):
    r = rng(200, seed)
    await reset(dut, cfg_exp_i=exp, q_valid=0, s0_valid=0, s1_valid=0, b_ready=0)
    want = [b for q in queries for b in q.expected(exp)]
    qs = Source(dut, "q_valid", "q_ready", (dict(q_tag=q.tag, q_block=q.own, q_len=q.length, q_local=q.local) for q in queries), qgap)
    ports = [Source(dut, f"s{p}_valid", f"s{p}_ready", beats(queries, p), gap[p]) for p in range(2)]
    snk = Sink(dut, "b_valid", "b_ready", ["b_tag", "b_score", "b_block", "b_len", "b_last"], len(want), stall)
    await play(dut, [qs, *ports], [snk], r, cut=cut)
    if cut:
        return None
    bad = [i for i in range(len(want)) if snk.got[i] != want[i]]
    assert not bad, f"{len(bad)} of {len(want)} blocks differ, first {bad[0]}: got (tag, score, block, tokens, last) {snk.got[bad[0]]}, expected {want[bad[0]]}"
    return ports, snk


def random_query(r, blocks, spread, tag):
    """spread: scores are multiples of 2**-6 up to about this many; small numbers give many ties."""
    blocks = min(blocks, 1 << BN_W)
    n = -(-blocks // 8) * 8
    s = np.rint(r.normal(0, spread, (HEADS, n, WIN))).astype(np.int64) << 14
    return Query(s, blocks - 1, int(r.integers(1, 17)), int(r.integers(0, min(K, 40))), tag)


@cocotb.test()
async def random_queries(dut):
    r = rng(201)
    for k in range(4):
        sizes = np.concatenate([r.integers(1, 40, 6), r.integers(1, 3 * K, 6), [K - 1, K, K + 1, 8, 1, 9]])
        r.shuffle(sizes)
        await run(dut, [random_query(r, int(n), (3, 50, 1e6, 1e11)[int(r.integers(4))], i) for i, n in enumerate(sizes)], k,
                  gap=((0, 0), (0.3, 0.0), (0.0, 0.3), (0.2, 0.2))[k], stall=(0, 0.3, 0, 0.6)[k], qgap=(0, 0.2, 0.9, 0)[k])


@cocotb.test()
async def hard_orders(dut):
    """Rising scores (every key goes to the top), falling, all equal, one head or one window decides."""
    r = rng(202)
    n = 3 * K
    ramp = np.arange(n, dtype=np.int64) << 20
    flat = np.zeros((HEADS, n, WIN), np.int64)
    qs = [Query(flat + ramp[None, :, None], n - 1), Query(flat - ramp[None, :, None], n - 1, 3), Query(flat, n - 1, 5, 3), Query(flat - (1 << 57), n - 3, 7, 0)]
    for h in range(HEADS):
        s = flat - (1 << 40)
        s[h, np.arange(n), r.integers(0, WIN, n)] = r.integers(-(1 << 30), 1 << 30, n)
        qs.append(Query(s, n - 1 - h, 16, 0, h))
    await run(dut, qs, 10, stall=0.2)


@cocotb.test()
async def corner_values(dut):
    """Largest and smallest sums, halfway cases of FP16, subnormal results, moved binary point."""
    r = rng(203)
    for k, exp in enumerate((0, -20, 17, -32, 31)):
        n = 2 * K
        pool = np.concatenate([[0, 1, -1, (1 << 57) - 1, -(1 << 57)], (r.integers(1024, 2048, 60) * 2 + 1) << r.integers(0, 40, 60)])
        pool = np.concatenate([pool, -pool, pool + 1, pool - 1])
        one = np.full((HEADS, n, WIN), -(1 << 57), np.int64)
        one[r.integers(0, HEADS, n), np.arange(n), r.integers(0, WIN, n)] = np.clip(pool[r.integers(0, len(pool), n)], -(1 << 57), (1 << 57) - 1)
        await run(dut, [Query(one, n - 1, 9, 2, k), Query(one[:, ::-1], n - 1, 9, 0, k + 1)], 20 + k, exp=exp)


@cocotb.test()
async def blocked_output(dut):
    """The consumer stops for hundreds of cycles while the next lists are built."""
    r = rng(204)
    qs = [random_query(r, int(n), 1e5, i) for i, n in enumerate(r.integers(K, 5 * K, 12))]
    await run(dut, qs, 30, stall=lambda now: 1.0 if now // (3 * K) % 2 else 0.0)
    qs = [random_query(r, int(n), 1e5, i) for i, n in enumerate(r.integers(1, K, 30))]
    await run(dut, qs, 31, stall=lambda now: 1.0 if now // 170 % 2 else 0.0)


@cocotb.test()
async def reset_in_traffic(dut):
    """Reset while one list leaves and the next one builds up."""
    r = rng(207)
    for k in range(4):
        qs = [random_query(r, int(n), 1e5, i) for i, n in enumerate(r.integers(K // 2, 3 * K, 6))]
        await run(dut, qs, 60 + k, stall=(0, 0.5, 0.9, 0)[k], cut=(2 * K, 3 * K, 4 * K, 5 * K // 2)[k])
        await run(dut, qs[:2], 70 + k)


@cocotb.test()
async def rates(dut):
    """Cycles per query token at full speed: 114K tokens of context (7,168 blocks), and short ones."""
    r = rng(205)
    res = {}
    for blocks, n in ((7168, 3), (1024, 8), (K, 20), (16, 40)):
        qs = [random_query(r, blocks, 1e6, i) for i in range(n)]
        ports, snk = await run(dut, qs, 40)
        cycles, beats = ports[0].last - ports[0].first + 1, ports[0].sent
        res[f"{blocks}_blocks"] = dict(queries=n, beats_per_port=beats, cycles=cycles, cycles_per_query=round(cycles / n, 2), blocks_per_cycle=round(beats / cycles, 4),
                                       last_score_to_last_block=snk.last - ports[1].last)
        dut._log.info(f"TOPK {blocks} blocks: {res[f'{blocks}_blocks']}")
    assert res["7168_blocks"]["blocks_per_cycle"] > 0.99 or Q_LG < 5       # a shorter queue costs speed, not results
    save("topk", res)


@cocotb.test(skip=not os.environ.get("LONG"))
async def full_context(dut):
    """One query over 65,536 blocks (1M tokens)."""
    r = rng(206)
    ports, snk = await run(dut, [random_query(r, 1 << 16, 1e6, 1)], 50)
    res = dict(blocks=ports[0].sent, cycles=ports[0].last - ports[0].first + 1, last_score_to_first_block=snk.first - ports[1].last, last_score_to_last_block=snk.last - ports[1].last)
    dut._log.info(f"TOPK {res}")
    save("topk_full", res)
