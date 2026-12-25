"""Transmitter against the reference: which bit of which byte leaves when, on which pin."""
import random

import numpy as np

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

import ucie_ref as ref
from record import SHIFT

VLD = 0x0F0F0F0F


async def reset(dut):
    for s in (dut.go, dut.data, dut.pat, dut.seed, dut.set_map, dut.map):
        s.value = 0
    dut.rst_n.value = 1
    await Timer(1, "ps")
    dut.rst_n.value = 0                         # an edge, so that registers without a clock are reset as well
    cocotb.start_soon(Clock(dut.clk, 1000, unit="ps").start())
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1


async def new_link(dut, table):
    """Repair map and start of the sequence."""
    dut.map.value = sum(x << 8 * i for i, x in enumerate(table))
    dut.set_map.value = 1
    dut.seed.value = 1
    await RisingEdge(dut.clk)
    dut.set_map.value = 0
    dut.seed.value = 0
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)


def pins(dut):
    return ref.to_bits(int(dut.tx_data.value) | int(dut.tx_red.value) << 2048, 68 * 32).reshape(68, 32), int(dut.tx_vld.value)


@cocotb.test()
async def flits_and_silence(dut):
    """Random flits with random pauses, a new repair map every 60 flits, among them all kinds of maps."""
    rng, np_rng = random.Random(1 + SHIFT), np.random.default_rng(1 + SHIFT)
    await reset(dut)
    maps = [[], [0], [31], [32], [63], [0, 31], [32, 63], [5, 6], [40, 41, 0, 1], [30, 31, 62, 63]]
    maps += [sorted(x for h in range(2) for x in rng.sample(range(32 * h, 32 * h + 32), rng.randint(0, 2))) for _ in range(20)]
    n = 60
    scr = ref.scramble_table(n)
    for bad in maps:
        carry, table = ref.repaired_pins(bad)
        await new_link(dut, table)
        flits = np_rng.integers(0, 256, (n, 256), dtype=np.uint8)
        flits[rng.randrange(n)] = 0
        flits[rng.randrange(n)] = 255
        want = ref.flits_to_lanes(flits, scr)
        value = [int.from_bytes(f.tobytes(), "little") for f in flits]
        expect, k = [], 0
        while k < n or expect:
            go = k < n and rng.random() < 0.7
            dut.go.value = go
            dut.data.value = value[k] if go else rng.getrandbits(2048)      # without go nothing may leak out
            await RisingEdge(dut.clk)
            if expect:                          # what went in one edge before is on the pins now
                e = expect.pop(0)
                got, vld = pins(dut)
                assert vld == (VLD if e is not None else 0)
                for pin in range(68):
                    lane = carry.get(pin)
                    w = want[lane, e] if e is not None and lane is not None else np.zeros(32, np.uint8)
                    assert (got[pin] == w).all(), f"map {bad}, flit {e}, pin {pin}: {got[pin]} instead of {w}"
            if k < n:
                expect.append(k if go else None)
            k += go
        dut.go.value = 0


@cocotb.test()
async def pattern(dut):
    """Bursts of 8 words of the bare sequence from its start, then 16 words of silence."""
    await reset(dut)
    await new_link(dut, [0xFF] * 4)
    scr = ref.scramble_table(ref.BURST)
    dut.pat.value = 1
    seen = []
    for _ in range(6 * ref.PERIOD):
        await RisingEdge(dut.clk)
        seen.append(pins(dut))
    first = next(i for i, (_, v) in enumerate(seen) if v)
    for i, (got, vld) in enumerate(seen[first:first + 5 * ref.PERIOD]):
        w = i % ref.PERIOD
        assert vld == (VLD if w < ref.BURST else 0), f"word {i}"
        for lane in range(64):
            assert (got[lane] == (scr[lane % 8][w] if w < ref.BURST else 0)).all(), f"word {i}, lane {lane}"
        assert not got[64:].any()
    # a flit after the pattern starts the sequence again
    dut.pat.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await new_link(dut, [0xFF] * 4)
    dut.go.value = 1
    dut.data.value = 0
    await RisingEdge(dut.clk)
    dut.go.value = 0
    await RisingEdge(dut.clk)
    got, vld = pins(dut)
    assert vld == VLD and all((got[l] == scr[l % 8][0]).all() for l in range(64))


@cocotb.test()
async def long_sequence(dut):
    """4000 flits of zeros show the bare sequence: the word-wide steps never leave it."""
    await reset(dut)
    await new_link(dut, [0xFF] * 4)
    n = 4000
    scr = ref.scramble_table(n)
    want = [ref.to_int(np.concatenate([scr[l % 8][k] for l in range(64)])) for k in range(n)]
    dut.go.value = 1
    dut.data.value = 0
    await RisingEdge(dut.clk)
    for k in range(n):
        await RisingEdge(dut.clk)
        assert int(dut.tx_data.value) == want[k], f"flit {k}"
