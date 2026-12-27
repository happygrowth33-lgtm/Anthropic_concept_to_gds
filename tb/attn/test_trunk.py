"""The two-port tile has eight columns and one remote result bus.

Check the externally visible latency, polarity and bit order independently
of the implementation. Exercise invalid data as well as valid results.
"""
import random

import cocotb
from cocotb.triggers import Timer


async def drive(dut, vectors):
    assert len(dut.ck_c) == len(dut.rn_c) == 8
    assert len(dut.g_y_o) == 52 and len(dut.g_v_o) == 1
    dut.clk.value = 1
    previous_word, previous_valid, release = None, 0, 0
    for tick, (rst_n, valid, word) in enumerate(vectors):
        dut.rst_n.value = rst_n
        dut.g_v_i.value = valid
        dut.g_y_i.value = word
        await Timer(1, "ns")
        for level in (0, 1):
            dut.clk.value = level
            await Timer(1, "ns")
            assert int(dut.ck_h.value) == level, (tick, level)
            assert int(dut.ck_c.value) == level * 0xff, (tick, level)
            assert int(dut.zero.value) == 0, tick
            if not rst_n:
                release = 0
                assert int(dut.g_v_o.value) == 0, tick
            elif level:
                release += 1
            # Reset asserts immediately and releases on the second rising edge.
            assert int(dut.rn_h.value) == int(release >= 2), (tick, level)
            assert int(dut.rn_c.value) == (0xff if release >= 2 else 0), (tick, level)
        assert int(dut.g_v_o.value) == (previous_valid & rst_n), tick
        if previous_word is not None:
            actual = int(dut.g_y_o.value)
            assert actual == previous_word, (tick, hex(previous_word), hex(actual))
        previous_word, previous_valid = word, valid & rst_n


@cocotb.test()
async def reset_with_traffic(dut):
    pattern = [0, 0, 1, 0, 1, 1, 1, 1, 0, 1, 1, 1]
    await drive(dut, [(reset, 1, i) for i, reset in enumerate(pattern * 4)])


@cocotb.test()
async def walking_ones_and_zeros(dut):
    vectors = [(0, 0, 0)] * 3
    for fill in (0, (1 << 52) - 1):
        for bit in range(52):
            vectors.extend([(1, 1, fill ^ (1 << bit)), (1, 0, fill)])
    await drive(dut, vectors + [(1, 0, 0)])


@cocotb.test()
async def back_to_back_results(dut):
    rng = random.Random(733)
    await drive(dut, [(0, 0, 0)] * 3 + [
        (int(i % 509 != 0), rng.getrandbits(1), rng.getrandbits(52))
        for i in range(8192)
    ] + [(1, 0, 0)])
