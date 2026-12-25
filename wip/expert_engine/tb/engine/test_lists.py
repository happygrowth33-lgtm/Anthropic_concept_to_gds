"""eng_lists: the chains hold exactly the choices that fell on this stack, whatever comes in at the same time."""
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.triggers import Timer
from streams import Source, play, reset, rng

FILE = Path(os.environ["WORK"]) / "lists.txt"
seen = 0


def layer(r, tokens, k, experts, skew):
    """(tokens, k) different experts per token; skew > 0 makes the low numbers popular."""
    w = 1.0 / np.arange(1, experts + 1) ** skew
    return np.array([r.choice(experts, k, replace=False, p=w / w.sum()) for _ in range(tokens)])


async def run(dut, seed, tokens, k, first, n, experts=384, layers=3, skew=0.0, gap=0.0, pause=0, picks=None):
    global seen
    r = rng(500, seed)
    picks = picks or [layer(r, tokens, k, experts, skew) for _ in range(layers)]
    gates = [r.integers(0, 1 << 16, p.shape) for p in picks]
    await reset(dut, cfg_first=first, cfg_n=n, cfg_ktop=k - 1, cfg_pause=pause, cfg_tokens=tokens, c_valid=0)
    items = [dict(c_token=t, c_slot=s, c_expert=int(p[t, s]), c_gate=int(g[t, s]), c_last=int((t, s) == (tokens - 1, k - 1)))
             for p, g in zip(picks, gates) for t in range(tokens) for s in range(k)]
    src = Source(dut, "c_valid", "c_ready", items, gap)
    await play(dut, [src], [], r, quiet=200000)
    for _ in range(4000):
        if int(dut.layers.value) == len(picks):
            break
        await Timer(100, "ns")
    lines = [ln.split() for ln in FILE.read_text().split("\n")[seen:-1]]
    seen += len(lines)
    got = dict(x={}, e={}, m={})
    for kind, *v in lines:
        v = list(map(int, v))
        if kind == "e":
            got["e"].setdefault((v[0], v[1]), []).append(tuple(v[2:]))
        else:
            got[kind][v[0], v[1]] = v[2]
    for L, (p, g) in enumerate(zip(picks, gates)):
        here = (p >= first) & (p < first + n)
        for e in range(n):
            want = [(t << 3 | s, 1, int(g[t, s])) for t, s in zip(*np.nonzero(p == first + e))][::-1]
            assert got["x"][L, e] == len(want), f"layer {L}, expert {e}: length {got['x'][L, e]} instead of {len(want)}"
            assert got["e"].get((L, e), []) == want, f"layer {L}, expert {e}: {got['e'].get((L, e))} instead of {want}"
        assert [got["m"][L, t] for t in range(tokens)] == here.sum(1).tolist(), f"layer {L}: choices per token"
    assert len(got["x"]) == n * len(picks) and len(got["m"]) == tokens * len(picks)
    dut._log.info(f"LISTS {len(picks)} layers of {tokens} tokens x {k}: {sum(map(len, got['e'].values()))} entries in {n} chains, longest {max(got['x'].values())}, choices sent in {src.last - src.first + 1} cycles for {src.sent}")
    return src


@cocotb.test()
async def one_per_cycle(dut):
    """The first layer goes in without a pause, the third has to wait for a bank."""
    src = await run(dut, 1, 200, 4, 96, 96)
    assert src.sent == 2400


@cocotb.test()
async def same_expert_again(dut):
    """Every token wants expert 0, some want few others: the head of a chain is read and changed in consecutive cycles."""
    r = rng(501)
    picks = [np.stack([np.zeros(60, int), r.integers(1, 3, 60), r.integers(3, 5, 60)], 1)[:, r.permutation(3)] for _ in range(3)]
    picks.append(np.array([[5, 6, 7], [7, 6, 5], [5, 6, 7], [7, 6, 5]] * 15))      # the last slot of one token meets the first of the next
    await run(dut, 2, 60, 3, 0, 8, experts=8, picks=picks)


@cocotb.test()
async def skew_and_pauses(dut):
    await run(dut, 3, 96, 6, 0, 16, experts=64, skew=1.0, gap=0.4, pause=40, layers=5)


@cocotb.test()
async def last_stack(dut):
    """Experts 288 to 383, six choices, reader slower than the router."""
    await run(dut, 4, 128, 6, 288, 96, pause=200, layers=4)


@cocotb.test()
async def nobody_and_all(dut):
    """A layer without a single choice for this stack between two in which every choice is for it."""
    a, b = [rng(502).permuted(np.tile(np.arange(12), (32, 1)), axis=1)[:, :4] for _ in range(2)]
    await run(dut, 5, 32, 4, 0, 12, picks=[a, a + 100, b])


@cocotb.test()
async def full_size(dut):
    """1,024 tokens, the size of a MiniMax M4 layer with 128 requests."""
    await run(dut, 6, 1024, 4, 192, 96, layers=2)
