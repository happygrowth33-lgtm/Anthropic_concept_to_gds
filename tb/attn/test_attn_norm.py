"""Drain and division against exact quotients, rounded to the nearest BF16 number, ties to even."""
import os
from fractions import Fraction

import cocotb
import numpy as np
import ref
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

ROWS = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p).get("ROWS", 8))
R_W = (ROWS - 1).bit_length()
MASK = (1 << 47) - 1


def numbers(rng, kind):
    """acc [rows, 192] and den [rows] of one job."""
    acc, den = np.zeros((ROWS, 192), object), [0] * ROWS
    for r in range(ROWS):
        if kind == "real":                          # a weighted mean of values up to 448
            d = int(rng.integers(1 << 9, 1 << 28))
            a = [int(d * 512 * x) for x in rng.normal(0, 1, 192)]
        elif kind == "tie":                         # quotient exactly between two BF16 numbers
            d = int(rng.integers(1, 1 << 20))
            a = [int(d * (2 * rng.integers(128, 256) + 1)) << int(rng.integers(0, 17)) for _ in range(192)]
        elif kind == "near":                        # one unit beside such a tie, or beside an exact quotient
            d = int(rng.integers(1, 1 << 20))
            a = [(int(d * rng.integers(256, 512)) << int(rng.integers(0, 17))) + int(rng.integers(-1, 2)) for _ in range(192)]
        elif kind == "ends":                        # the smallest and the largest numbers
            d = int(rng.choice([1, 2, 3, 512, (1 << 28) - 1, 1 << 28, (1 << 29) - 1]))
            a = [int(rng.choice([0, 1, 2, 3, (1 << 46) - 1, 7 << 43, (1 << 45) + 1])) for _ in range(192)]
        else:                                       # any length of numerator and denominator
            d = int(rng.integers(1, 1 << int(rng.integers(1, 30))))
            a = [int(rng.integers(0, 1 << int(rng.integers(1, 47)))) for _ in range(192)]
        if kind != "real":
            a = [-x if rng.random() < 0.5 else x for x in a]
        acc[r], den[r] = a, 0 if rng.random() < 0.02 else d
    return acc, den


@cocotb.test()
async def quotients(dut):
    rng = np.random.default_rng(20261224)
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    dut.rst_n.value = dut.a_we.value = dut.j_valid.value = dut.o_ready.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    want, got, freed = [], [], []
    stall = 0.0

    async def collect():
        while True:
            dut.o_ready.value = r = int(rng.random() >= stall)
            await ReadOnly()
            if r and int(dut.o_valid.value):
                got.append(int(dut.o_bus.value))
            if int(dut.done.value):
                freed.append(int(dut.done.value))
            await RisingEdge(dut.clk)

    cocotb.start_soon(collect())
    busy, worst, n = [False, False], 0.0, 0
    kinds = ["real", "tie", "near", "ends", "any"]
    jobs = 60
    for i in range(jobs):
        bank, stall = i & 1, [0.0, 0.0, 0.3, 0.8][i // 2 % 4]
        kind = kinds[i % 5]
        acc, den = numbers(rng, kind)
        tok = ROWS if i % 3 else int(rng.integers(1, ROWS + 1))
        wait = 0
        while len(freed) < i - 1:                   # the bank is still in use
            await RisingEdge(dut.clk)
            wait += 1
            assert wait < 48 * ROWS * 50, "a job never ends"
        code = ref.bf16_div(acc[:tok], np.array(den[:tok], object)[:, None])
        for r in range(tok):
            for w in range(48):
                v = sum((acc[r][4 * w + j] & MASK) << 47 * j for j in range(4))
                # The denominator counts only in the first word of a row.
                v |= (den[r] if w == 0 else int(rng.integers(1 << 29))) << 188
                dut.a_we.value, dut.a_row.value, dut.a_bank.value, dut.a_word.value, dut.a_data.value = 1, r, bank, w, v
                await RisingEdge(dut.clk)
                last = r == tok - 1 and w == 47
                want.append(sum(int(code[r, 4 * w + j]) << 16 * j for j in range(4)) | w << 64 | r << 70 | (i & 255) << 70 + R_W | last << 78 + R_W)
            for x, y in zip(acc[r], code[r]):       # error in units of the last place, exactly
                if x and den[r]:
                    f = Fraction(x * 512, den[r] << 18)
                    e = (int(y) >> 7 & 255) - 127
                    g = Fraction(128 + (int(y) & 127), 128) * Fraction(2) ** e * (-1 if y >> 15 else 1)
                    low = e - (int(y) & 127 == 0 and abs(g) > abs(f))   # just below a power of two the unit halves
                    worst = max(worst, float(abs(g - f) / (Fraction(2) ** (low - 7))))
                    n += 1
        dut.a_we.value = 0
        dut.j_valid.value, dut.j_bank.value, dut.j_tok.value, dut.j_tag.value = 1, bank, tok, i & 255
        await RisingEdge(dut.clk)
        dut.j_valid.value = 0
    stall = 0.0
    for _ in range(3000):
        await RisingEdge(dut.clk)
    assert len(got) == len(want), f"{len(got)} words, expected {len(want)}"
    bad = [i for i in range(len(want)) if got[i] != want[i]]
    assert not bad, f"{len(bad)} words differ, first {hex(got[bad[0]])} expected {hex(want[bad[0]])}"
    assert freed == [1 + (i & 1) for i in range(jobs)]
    assert worst <= 0.5
    dut._log.info(f"{len(want) * 4} quotients exact; error of {n} non-zero ones at most {worst:.6f} units in the last place")
