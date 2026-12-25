"""Single functions: bit-exact against ref.py, for every input where there are few enough of them."""
import os
from pathlib import Path

import cocotb
import numpy as np
import ref
from cocotb.triggers import ReadOnly, RisingEdge, Timer
from streams import reset, rng

WORK = Path(os.environ["WORK"])


async def start(dut):
    await reset(dut, go=0, cfg_exp=0, fix_a=0, fix_b=0, q_s=0, q_e=0, q_m=0)


async def pipe(dut, sets, outputs, latency):
    """One set of inputs per cycle, outputs `latency` edges later."""
    got = []
    for k in range(len(sets) + latency):
        if k < len(sets):
            for name, v in sets[k].items():
                getattr(dut, name).value = v
        await ReadOnly()
        if k >= latency:
            got.append(tuple(int(getattr(dut, o).value) for o in outputs))
        await RisingEdge(dut.clk)
    return got


@cocotb.test()
async def sums_to_floats(dut):
    r = rng(100)
    await start(dut)
    for exp in (0, -32, 31):
        a = np.concatenate([[0, 1, -1, 2, 3, (1 << 57) - 1, -(1 << 57), 255 << 30, 511 << 30, 513 << 30, 257 << 20],
                            (r.integers(-(1 << 57), 1 << 57, 1500) >> r.integers(0, 57, 1500))])
        half = (r.integers(128, 256, 500) * 2 + 1) << r.integers(0, 40, 500)          # exactly between two BF16 numbers
        a = np.concatenate([a, half, -half])
        b = np.concatenate([[0, 1, -1, (1 << 51) - 1, -(1 << 51)], r.integers(-(1 << 51), 1 << 51, 1500) >> r.integers(0, 51, 1500),
                            (r.integers(2048, 4096, 500) * 2 + 1) << r.integers(0, 30, 500)])
        b = np.resize(b, len(a))
        dut.cfg_exp.value = exp
        got = await pipe(dut, [dict(fix_a=int(x) & (1 << 58) - 1, fix_b=int(y) & (1 << 52) - 1) for x, y in zip(a, b)], ["fix_y", "fix_z"], 2)
        want = list(zip(ref.from_fixed(a, 20, 8, exp).tolist(), ref.from_fixed(b, 18, 12, exp).tolist()))
        bad = [i for i in range(len(a)) if got[i] != want[i]]
        assert not bad, f"{len(bad)} wrong, first {a[bad[0]]:x} {b[bad[0]]:x}: {got[bad[0]]} instead of {want[bad[0]]}"


def table(name):
    lines = (WORK / name).read_text().split()
    return np.array([int(v, 16) for v in lines], np.int64)


def compare(name, got, want):
    want = np.stack(want, -1).reshape(-1)
    assert len(got) == len(want), f"{name}: {len(got)} values instead of {len(want)}"
    bad = np.flatnonzero(got != want)
    assert not len(bad), f"{name}: {len(bad)} of {len(want)} values differ, first at {bad[0]}: {got[bad[0]]:x} instead of {want[bad[0]]:x}"


@cocotb.test()
async def every_input(dut):
    """SiLU: all of BF16. Sigmoid: all 20-bit floats of the router. Root: all bits that count at every place.
    E4M3 rounding: 10 bits, 32 exponents, both signs. Angles: all 2**16 phases."""
    await start(dut)
    dut.go.value = 1
    while not int(dut.done.value):
        await Timer(5000, "ns")
    compare("SiLU", table("silu.hex"), [ref.silu(np.arange(1 << 16))])
    compare("sigmoid", table("sigmoid.hex"), ref.sigmoid_parts(np.arange(1 << 20), 12))
    n = np.arange(38 << 15)
    a = ((1 << 15 | n & 32767).astype(np.int64) << (n >> 15)) >> 15
    compare("root", table("rsqrt.hex"), ref.rsqrt_int(a))
    n = np.arange(1 << 15)
    compare("E4M3", table("e4m3.hex"), [ref.to_e4m3(n >> 14, 512 | n & 511, (n >> 9 & 31) - 16 - 9)])
    cos, sin = ref.angles(1, np.arange(1 << 16) << 20)
    code = lambda v: np.where(v < 0, 8192 - v, v)
    got = table("angles.hex")
    minus0 = got == 8192                                     # zero may carry a sign, which changes nothing
    compare("angles", np.where(minus0, 0, got), [code(sin), code(cos)])


@cocotb.test()
async def fp4_blocks(dut):
    r = rng(101)
    await start(dut)
    n = 4000
    s = r.integers(0, 2, (n, 16))
    m = r.integers(1 << 15, 1 << 16, (n, 16)) & -(1 << r.integers(0, 13, (n, 16)))
    e = r.integers(-16, 15, (n, 1)) - r.integers(0, 6, (n, 16)) * r.integers(0, 2, (n, 1))
    m[r.random((n, 16)) < 0.05] = 0
    m[:3] = 0
    pack = lambda v, w: sum((int(x) & (1 << w) - 1) << (w * i) for i, x in enumerate(v))
    got = await pipe(dut, [dict(q_s=pack(s[i], 1), q_e=pack(e[i], 10), q_m=pack(m[i], 16)) for i in range(n)], ["q_y"], 6)
    want = ref.fp4_word(*ref.fp4_block(s, e, m))
    bad = [i for i in range(n) if got[i][0] != int(want[i])]
    assert not bad, f"{len(bad)} blocks differ, first {bad[0]}: {got[bad[0]][0]:018x} instead of {int(want[bad[0]]):018x}, e {e[bad[0]]}, m {m[bad[0]]}"
