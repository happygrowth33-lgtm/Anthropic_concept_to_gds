"""FP4 tile against exact integer arithmetic, bit for bit."""
import os

import cocotb
import m4
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
ROWS = P.get("ROWS", 8)


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    dut.seg_valid.value = dut.x_we.value = dut.w_valid.value = dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1


async def handshake(dut, valid, ready):
    valid.value = 1
    while True:
        await ReadOnly()
        ok = int(ready.value)
        await RisingEdge(dut.clk)
        if ok:
            break
    valid.value = 0


async def collect(dut, out):
    while True:
        await ReadOnly()
        if int(dut.y_valid.value):
            v = int(dut.y_data.value)
            out[int(dut.y_tag.value), int(dut.y_grp.value), int(dut.y_row.value)] = \
                [m4.signed((v >> (58 * k)) & ((1 << 58) - 1), 58) for k in range(32)]
        await RisingEdge(dut.clk)


async def run(dut, jobs, seed, gap=0.0, corner=False, per=16):
    """jobs: (outputs, inputs, tokens). Every job is one segment with its own activations. per: numbers per scale."""
    rng = np.random.default_rng([20261224, seed])
    dut.cfg_s32.value = int(per == 32)
    await start(dut)
    out, want, segs, beats, base = {}, {}, [], [], 0
    cocotb.start_soon(collect(dut, out))
    for tag, (o, i, tok) in enumerate(jobs):
        w, x = m4.random_codes(rng, (o, i)), m4.random_codes(rng, (tok, i))
        sw, sx = m4.scales_for(rng, o, i, per), np.repeat(m4.scales_for(rng, tok, i, per), per // 16, 1)
        if corner:                                   # every term as large as the format allows
            w, x = w | 7, np.full_like(x, 7)
            w[0], w[1] = 7, 15
            sw, sx = np.full_like(sw, 0x7E), np.full_like(sx, 0x7E)
        y = m4.matmul(w, sw, x, sx)
        for g in range(o // 32):
            for t in range(tok):
                want[tag, g, t] = [int(v) for v in y[t, g * 32:g * 32 + 32]]
        dut.x_we.value = 1
        for t in range(tok):
            for a, word in enumerate(m4.pack_x(x[t], sx[t])):
                dut.x_row.value, dut.x_addr.value, dut.x_data.value = t, base + a, int(word)
                await RisingEdge(dut.clk)
        dut.x_we.value = 0
        segs.append((tag, 0, o // 32, i // (8 * per), tok, base))
        beats.append(m4.pack_groups(w, sw))
        base += i // 16

    async def feed_segments():
        for tag, first, groups, units, tok, x0 in segs:
            dut.seg_tag.value, dut.seg_first.value, dut.seg_groups.value = tag, first, groups
            dut.seg_units.value, dut.seg_tok.value, dut.seg_x.value = units, tok, x0
            await handshake(dut, dut.seg_valid, dut.seg_ready)

    cocotb.start_soon(feed_segments())
    n = 0
    previous_tokens = 0
    for b, (_, _, groups, _, tokens, _) in zip(beats, segs):
        group_beats, remainder = divmod(b.shape[1], groups)
        assert not remainder
        for k in range(b.shape[1]):
            if k % group_beats == 0:
                # Each result takes two clocks on the return bus. Short groups
                # must also leave room for the last group of a longer segment.
                for _ in range(2 * max(previous_tokens, tokens) - group_beats):
                    await RisingEdge(dut.clk)
                previous_tokens = tokens
            while rng.random() < gap:
                await RisingEdge(dut.clk)
            dut.w_data.value = int.from_bytes(b[:, k].tobytes(), "little")
            await handshake(dut, dut.w_valid, dut.w_ready)
            n += 1
    await Timer(2 * ROWS + 40, "ns")
    assert out.keys() == want.keys(), f"{len(out)} results, expected {len(want)}"
    bad = sum(out[k] != want[k] for k in want)
    assert bad == 0, f"{bad} of {len(want)} result rows differ"
    dut._log.info(f"FP4 {jobs}: {len(want) * 32} results exact, {n} beats per lane")


@cocotb.test()
async def small_jobs(dut):
    await run(dut, [(64, 256, ROWS), (32, 512, 1), (96, 128, min(3, ROWS)), (32, 1024, ROWS)], 1)


@cocotb.test()
async def with_gaps(dut):
    await run(dut, [(64, 256, ROWS), (32, 384, 2), (64, 128, ROWS // 2)], 2, gap=0.4)


@cocotb.test()
async def shortest_groups(dut):
    """Groups follow each other as fast as results can leave: twice as many beats as tokens."""
    await run(dut, [(128, 16 * 2 * t, t) for t in (4, 8, 16, 32) if t <= ROWS], 8)


@cocotb.test()
async def largest_terms(dut):
    """7,168 inputs, all terms at the limit of the format: the accumulator must not wrap."""
    await run(dut, [(32, 7168, min(2, ROWS))], 3, corner=True)


@cocotb.test()
async def m4_group_sizes(dut):
    """One group of the up/gate projection and two of the down projection."""
    await run(dut, [(32, 7168, ROWS), (64, 5120, ROWS)], 4)


@cocotb.test()
async def mxfp4_scales(dut):
    """Every power of two that fits is recoded without loss, and the packing holds 4.25 bits per weight."""
    top = 140
    code = np.arange(top - 17, top + 1)
    assert [int(v) for v in m4.scale_int(m4.mxfp4_scale(code, top))] == [1 << k for k in range(18)]
    assert m4.pack_groups(np.zeros((32, 5120), int), np.zeros((32, 160), int)).size * 8 == 32 * 5120 * 4.25
    await run(dut, [(64, 256, ROWS), (32, 1024, 1), (96, 512, min(3, ROWS))], 5, per=32)


@cocotb.test()
async def mxfp4_with_gaps(dut):
    await run(dut, [(32, 768, ROWS), (64, 256, 2)], 6, gap=0.4, per=32)


@cocotb.test()
async def v41f_group_sizes(dut):
    """One group of the up/gate projection and two of the down projection of DeepSeek-V4.1-Flash."""
    await run(dut, [(32, 5120, ROWS), (64, 2304, ROWS)], 7, per=32)
