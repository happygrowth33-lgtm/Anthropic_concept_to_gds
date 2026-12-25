"""router_top4 and expert_lists against ref.py: which experts, in which order, with which gate; and the token lists."""
import os

import cocotb
import numpy as np
import ref
from cocotb.triggers import RisingEdge
from streams import Sink, Source, play, reset, rng, save, words

P = dict(kv.split("=") for kv in os.environ["VEC_PARAMS"].split(",") if kv)
EXPERTS, TOK_W, ROWS = int(P.get("EXPERTS", 384)), int(P.get("TOK_W", 10)), int(P.get("ROWS", 32))


def fixed(x):
    """float64 to a sum of the FP8 tile."""
    return np.rint(np.clip(x, -2.0**33, 2.0**33 - 1) * 2.0**18).astype(np.int64)


async def run(dut, batches, bias, seed, first=0, last=EXPERTS - 1, bf16=0, exp=0, gap=0.0, stall=0.0, swept=False, cut=0):
    """batches: arrays (tokens, experts), sums with 18 fraction bits or BF16 codes. bias: whole numbers, 22 fraction bits.

    swept: first let the lists clear their table, as they do once after reset.
    """
    r = rng(300, seed)
    batches = [p for x in batches for p in np.array_split(x, -(-len(x) // (1 << TOK_W)))]       # what the lists can hold
    await reset(dut, cfg_exp_i=exp, cfg_bf16=bf16, cfg_first=first, cfg_last=last, bw_en=0, l_valid=0, t_ready=0)
    for a, w in enumerate(words(bias.reshape(-1, 8), 24)):
        dut.bw_en.value, dut.bw_addr.value, dut.bw_data.value = 1, a, w
        await RisingEdge(dut.clk)
    dut.bw_en.value = 0
    for _ in range(4 << len(f"{EXPERTS - 1:b}") if swept else 0):
        await RisingEdge(dut.clk)

    choices, lists = [], []
    for x in batches:
        pick, gate = ref.route(ref.from_bf16(x) if bf16 else ref.from_fixed(x, 18, 12, exp), bias)
        n = pick.size
        choices += [(i // 4, i % 4, int(e), int(g), int(i == n - 1)) for i, (e, g) in enumerate(zip(pick.flat, gate.flat))]
        lists += ref.expert_lists(pick, gate, first, last, ROWS)

    def beats():
        for x in batches:
            w = words(x.reshape(-1, 8), 52)
            for i, v in enumerate(w):
                yield dict(l_data=v, l_last=int(i >= len(w) - EXPERTS // 8))
    src = Source(dut, "l_valid", "l_ready", beats(), gap)
    mid = Sink(dut, "c_valid", None, ["c_token", "c_slot", "c_expert", "c_gate", "c_last"], len(choices))
    snk = Sink(dut, "t_valid", "t_ready", ["t_expert", "t_none", "t_row", "t_token", "t_gate", "t_last", "t_more", "t_end"], len(lists), stall)
    await play(dut, [src], [mid, snk], r, quiet=5000 + (2 << (TOK_W + 1 if TOK_W < 6 else 5)), cut=cut)
    if cut:
        return None
    for name, got, want in (("choices (token, slot, expert, gate, last)", mid.got, choices),
                            ("list beats (expert, none, row, token, gate, last, more, end)", snk.got, lists)):
        same = [all(b is None or a == b for a, b in zip(g, w)) for g, w in zip(got, want)]
        assert all(same), f"{same.count(False)} of {len(want)} {name} differ, first {same.index(False)}: got {got[same.index(False)]}, expected {want[same.index(False)]}"
    return src, mid, snk


def biases(r, spread):
    return np.clip(np.rint(r.normal(0, spread, EXPERTS) * 2.0**22), -(1 << 23), (1 << 23) - 1).astype(np.int64)


@cocotb.test()
async def random_tokens(dut):
    """Logits as a router sees them, several batches in a row, all of the experts or the share of one stack."""
    r = rng(301)
    top = min(1 << TOK_W, 40)
    for k, (spread, shift, share) in enumerate(((3.0, -2.0, (0, EXPERTS - 1)), (1.0, 0.0, (EXPERTS // 4, EXPERTS // 2 - 1)), (20.0, -40.0, (EXPERTS - 8, EXPERTS - 1)))):
        x = [fixed(r.normal(shift, spread, (int(n), EXPERTS))) for n in r.integers(1, top + 1, 4)]
        await run(dut, x, biases(r, 0.05), k, *share, gap=(0, 0.2, 0)[k], stall=(0, 0.3, 0.7)[k])


@cocotb.test()
async def ties(dut):
    """Few different sums: the lower number has to win, inside a beat, between beats and between tokens."""
    r = rng(302)
    x = np.rint(r.normal(0, 1, (12, EXPERTS))).astype(np.int64) << 18
    x[0] = 0
    x[1] = x[1, ::-1]
    x[2] = np.arange(EXPERTS) << 12                          # rising: every beat replaces the four
    x[3] = -np.arange(EXPERTS) << 12
    x[4] = np.arange(EXPERTS) // 8 % 2 << 18
    b = r.integers(-2, 3, EXPERTS) << 20
    await run(dut, [x], np.zeros(EXPERTS, np.int64), 10)
    await run(dut, [x], b, 11, stall=0.3)


@cocotb.test()
async def corners(dut):
    """Everything far below zero (the sigmoid is tiny), one large among tiny ones, largest sums, largest biases, zero."""
    r = rng(303)
    n = 16
    x = r.uniform(-200, -80, (n, EXPERTS))                   # gates between numbers near 2**-126
    x[1] = -90 - np.abs(r.normal(0, 0.01, EXPERTS))
    x[2] = -2.0**33
    x[3, :] = -100.0
    x[3, 17] = 50.0
    x[4] = 2.0**33
    x[5] = r.choice([-2.0**33, 2.0**33, 0.0, 2.0**-18, -2.0**-18], EXPERTS)
    for t in range(6, n):                                    # quotients of 2**-120 .. 2**-130: the end of BF16
        x[t] = -170.0
        x[t, r.choice(EXPERTS, 4, replace=False)] = np.concatenate([[0.0], r.uniform(-90.2, -84, 3)])
    big = r.choice([-(1 << 23), (1 << 23) - 1, 0], EXPERTS)
    await run(dut, [fixed(x)], np.zeros(EXPERTS, np.int64), 20)
    await run(dut, [fixed(x)], big, 21)
    await run(dut, [fixed(r.normal(0, 3, (6, EXPERTS)))], big, 22)


@cocotb.test()
async def other_inputs(dut):
    """BF16 logits, all exponents, and a moved binary point."""
    r = rng(304)
    code = r.integers(0, 1 << 16, (10, EXPERTS))
    code = np.where(code >> 7 & 255 == 255, code & 0xBFFF, code)
    code[5:] = ref.from_float(r.normal(-1, 2, (5, EXPERTS)))
    await run(dut, [code], biases(r, 0.1), 30, bf16=1)
    for k, exp in enumerate((-12, 7, 31, -32)):
        await run(dut, [fixed(r.normal(0, 2.0**np.clip(-exp, -18, 30), (3, EXPERTS)))], biases(r, 0.1), 31 + k, exp=exp)


@cocotb.test()
async def crowds(dut):
    """Experts that every token wants (many passes), others that nobody wants; the reader stops for long times."""
    r = rng(305)
    n = min(1 << TOK_W, 3 * ROWS + 1)
    for k in range(3):
        b = np.zeros(EXPERTS, np.int64)
        b[r.choice(EXPERTS, 3, replace=False)] = 1 << 22     # three experts for all tokens
        b[EXPERTS // 2:] = -(1 << 22)                        # half of them for none
        sizes = [n, 1, n - 1, ROWS, ROWS + 1][:3 + k]
        x = [fixed(r.normal(0, 2, (s, EXPERTS))) for s in sizes]
        await run(dut, x, b, 40 + k, 0, EXPERTS - 1, stall=(0.1, lambda now: 1.0 if now // 2500 % 2 else 0.0, 0.8)[k])


@cocotb.test()
async def reset_in_traffic(dut):
    """Reset with half a batch in the lists and another one on its way out."""
    r = rng(307)
    n = min(1 << TOK_W, 16)
    sweep = 2 << len(f"{EXPERTS - 1:b}")
    for k in range(3):
        x = [fixed(r.normal(-1, 2, (n, EXPERTS))) for _ in range(3)]
        await run(dut, x, biases(r, 0.1), 60 + k, stall=(0, 0.5, 0.9)[k], cut=sweep + n * max(EXPERTS // 8, 45) * (3 + 2 * k) // 4)
        await run(dut, x[:1], biases(r, 0.1), 70 + k)


@cocotb.test()
async def rates(dut):
    """Cycles per token, and how long the lists take after the last logit."""
    r = rng(306)
    n = min(1 << TOK_W, 1024)
    x = fixed(r.normal(-2, 3, (n, EXPERTS)))
    first, last = 0, EXPERTS // 4 - 1
    src, mid, snk = await run(dut, [x, x[:8]], biases(r, 0.05), 50, first, last, swept=True)
    ends = [i for i, b in enumerate(snk.got) if b[-1]]
    src2, mid2, snk2 = await run(dut, [x], biases(r, 0.05), 51, first, last, swept=True)
    res = dict(tokens=n, experts=EXPERTS, beats_per_token=EXPERTS // 8, cycles=src2.last - src2.first + 1, cycles_per_token=round((src2.last - src2.first + 1) / n, 3),
               last_logit_to_last_choice=mid2.last - src2.last, last_logit_to_first_list_beat=snk2.first - src2.last,
               experts_on_stack=last - first + 1, list_beats=len(snk2.got), list_cycles=snk2.last - snk2.first + 1)
    dut._log.info(f"ROUTER {res}")
    assert len(ends) == 2 and res["cycles_per_token"] <= max(EXPERTS // 8, 45) + 1
    save("router", res)
