"""Rounding, store and sums over the experts of a token, against IEEE arithmetic."""
import cocotb
import numpy as np
import ref
import ref_engine as eng
from streams import Sink, Source, play, reset, rng, words

I = np.int64


def fp32(r, n, kind):
    """n FP32 codes without subnormals, infinities and NaN."""
    e = {"any": r.integers(1, 255, n), "near": r.integers(118, 140, n), "low": r.integers(1, 30, n), "high": r.integers(230, 255, n)}[kind]
    f = r.integers(0, 1 << 23, n) & r.choice([0x7FFFFF, 0x7F0000, 0x7FFF00, 0, 0x000001, 0x7FFFFE], n)
    f = np.where(r.random(n) < 0.1, 0x7FFFFF, f)
    return np.where(r.random(n) < 0.03, 0, r.integers(0, 2, n) << 31 | e << 23 | f).astype(np.uint32)


@cocotb.test()
async def adder(dut):
    """Pairs that are far apart, close, almost cancel, underflow, overflow, and ties."""
    r, n = rng(530), 8 * 24000
    kinds = [fp32(r, n // 4, k) for k in ("any", "near", "low", "high")]
    a = np.concatenate(kinds)
    b = np.concatenate([r.permuted(k) for k in kinds])
    close = r.random(n) < 0.4                               # the same number, some units away, often with the other sign
    b = np.where(close, a ^ np.uint32(1 << 31), b)
    b = np.where(close & (a != 0) & (a & 0x7F800000 < 0x7F000000), b + r.integers(-3, 4, n).astype(np.uint32) * r.choice([0, 1, 1 << 23], n).astype(np.uint32), b)
    b = np.where((b >> 23 & 255 == 0) | (b >> 23 & 255 == 255), 0, b).astype(np.uint32)
    tie = (r.random(n) < 0.2) & (a >> 23 & 255 > 60)        # ties: half a unit of the larger one, and one more or less
    b = np.where(tie, (a & 0xFF800000) - (np.uint32(24) << 23) + r.integers(0, 2, n).astype(np.uint32) - (r.random(n) < 0.2), b).astype(np.uint32)
    b = np.where(r.random(n) < 0.1, a ^ (r.integers(0, 2, n).astype(np.uint32) << 31), b).astype(np.uint32)
    swap = r.random(n) < 0.5
    a, b = np.where(swap, b, a).astype(np.uint32), np.where(swap, a, b).astype(np.uint32)
    want = (eng.add(a.view(np.float32), b.view(np.float32)) + np.float32(0)).view(np.uint32)
    await reset(dut, cfg_exp_d=0, cfg_gd=1, cfg_rest=0, lt_valid=0, i_valid=0, rd_valid=0, o_ready=1, f_valid=0)
    src = Source(dut, "f_valid", "f_ready", [dict(f_a=x, f_b=y) for x, y in zip(words(a.reshape(-1, 8).astype(I), 32), words(b.reshape(-1, 8).astype(I), 32))])
    out = Sink(dut, "fy_valid", None, ["f_y"], n // 8)
    await play(dut, [src], [out], r)
    got = np.array([[y >> 32 * k & 0xFFFFFFFF for k in range(8)] for (y,) in out.got], np.uint32).ravel()
    bad = np.flatnonzero(got != want)
    assert not len(bad), f"{len(bad)} wrong, first {a[bad[0]]:08x} + {b[bad[0]]:08x} = {got[bad[0]]:08x}, expected {want[bad[0]]:08x}"
    e = want >> 23 & 255
    dut._log.info(f"OUT {n} sums right: {np.mean(want == 0):.1%} zero, {np.mean(want & 0x7FFFFFFF == 0x7F7FFFFF):.1%} at the upper end, {np.mean((e > 0) & (e < 30)):.1%} small")


def sums(r, shape):
    """58-bit sums of all sizes, with ties of the rounding and the ends of the range."""
    n = r.integers(1, 58, shape)
    v = r.integers(0, 1 << 57, shape) >> (57 - n)
    cut = np.maximum(n - 8, 1)
    tie = r.random(shape) < 0.2
    v = np.where(tie & (n > 9), (v >> cut << cut) + (I(1) << (cut - 1)) + r.integers(-1, 2, shape), v)
    v = np.where(r.random(shape) < 0.02, r.choice([0, 1, (1 << 57) - 1], shape), v)
    v = np.minimum(v, (1 << 57) - 1)
    return np.where(r.random(shape) < 0.5, -v, v)


async def run(dut, seed, gd, lots, tokens, k, exp, gap=0.0, stall=0.0, rest=0, small=False):
    """`lots` lots of `tokens` rows go into the store, then every token takes k rows from anywhere."""
    r = rng(531, seed)
    rows = lots * tokens
    v = r.integers(-(1 << 40), 1 << 40, (rows, gd, 32)) if small else sums(r, (rows, gd, 32))
    n = rows // k
    pick = r.permutation(rows)[:n * k].reshape(n, k)
    gate = np.where(r.random((n, k)) < 0.6, ref.from_float(r.random((n, k))), r.integers(0, 2, (n, k)) << 15 | r.integers(0, 255, (n, k)) << 7 | r.integers(0, 128, (n, k)))
    if k > 1:                                               # some tokens: the second term takes the first one away
        v[pick[::5, 1]] = v[pick[::5, 0]]
        gate[::5, 1] = gate[::5, 0] ^ 0x8000
    first = r.permutation(lots) * tokens + int(r.integers(0, (1 << 14) - rows))         # lots lie anywhere in the store
    at = (first[:, None] + np.arange(tokens)).ravel()
    data = words(v.reshape(-1, 32), 58)
    await reset(dut, cfg_exp_d=exp & 63, cfg_gd=gd, cfg_rest=rest, lt_valid=0, i_valid=0, rd_valid=0, o_ready=0, f_valid=0)

    # rows of up to eight lots mixed, each group of a lot in the order of its rows
    ev = Sink(dut, "ev_any", None, ["ev_down"], 0)
    cycles = 0
    for q0 in range(0, lots, 8):
        now = range(q0, min(q0 + 8, lots))
        todo, order = {(q, g): 0 for q in now for g in range(gd)}, []
        while todo:
            q, g = list(todo)[int(r.integers(len(todo)))]
            row, m = todo.pop((q, g)), int(r.integers(1, tokens + 1))
            order += [(q, g, x) for x in range(row, min(row + m, tokens))]
            if row + m < tokens:
                todo[q, g] = row + m
        await play(dut, [Source(dut, "lt_valid", "lt_ready", [dict(lt_q=q % 8, lt_tok=tokens, lt_row=int(first[q])) for q in now])], [], r, settle=2)
        ev.want += len(now)
        cycles += await play(dut, [Source(dut, "i_valid", "i_ready", [dict(i_q=q % 8, i_grp=g, i_row=x, i_data=data[(q * tokens + x) * gd + g]) for q, g, x in order], gap)], [ev], r)
        assert sorted(int(np.log2(m)) for (m,) in ev.got[q0:]) == [q % 8 for q in now], "a lot is reported complete once"

    src = Source(dut, "rd_valid", "rd_ready", [dict(rd_token=t, rd_last=int(i == k - 1), rd_gate=int(gate[t, i]), rd_row=int(at[pick[t, i]])) for t in range(n) for i in range(k)], gap)
    out = Sink(dut, "o_valid", "o_ready", ["o_token", "o_index", "o_last", "o_data"], n * gd * 4, stall)
    adds = await play(dut, [src], [out], r)
    codes = ref.from_fixed(v, 20, 8, exp)                   # (rows, gd, 32) BF16
    for i, (token, index, last, data) in enumerate(out.got):
        t, j = divmod(i, gd * 4)
        assert (token, index, last) == (t, j, int(j == gd * 4 - 1)), f"order: {(token, index, last)} instead of token {t}, index {j}"
        want = eng.reduce(gate[t], codes[pick[t]].reshape(k, -1)[:, 8*j:8*j+8])
        got = np.array([data >> 32 * x & 0xFFFFFFFF for x in range(8)], np.uint32)
        assert (got == want).all(), f"token {t}, index {j}: {[hex(x) for x in got]} instead of {[hex(x) for x in want]}"
    return rows * gd, cycles, n * gd * k * 4, adds


@cocotb.test()
async def sums_of_experts(dut):
    """One to eight terms, all sizes of numbers, pauses everywhere."""
    for seed, (gd, k, exp) in enumerate([(2, 1, 0), (3, 4, -15), (14, 4, 5), (10, 6, -31), (1, 8, 31), (16, 2, 2), (4, 3, 0)]):
        await run(dut, seed, gd, 12, 4, k, exp, gap=0.2 * (seed % 3), stall=0.4 * (seed % 3), rest=60 * (seed % 4))
    dut._log.info("OUT sums of 1 to 8 experts right")


@cocotb.test()
async def rate(dut):
    """A row of 32 results every four cycles, eight sums per term and cycle."""
    rows, a, steps, b = await run(dut, 9, 8, 8, 8, 4, 0, small=True)
    dut._log.info(f"OUT {rows} rows in {a} cycles, {steps} steps of the sums in {b} cycles")
    assert a < 4.1 * rows + 200 and b < 1.1 * steps + 200
