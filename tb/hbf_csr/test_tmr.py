"""hbf_csr_tmr: registers of the timers to what is counted, against exact arithmetic. Table of 5.9.2.15 (l. 3266 to 3281):
value [31:8] and unit [7:0] = 0 ns, 1 us, 2 ms, 3 s, 4 min, 5 h. The limit counts steps of 1,024 cycles."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

NS = [1, 10**3, 10**6, 10**9, 60 * 10**9, 3600 * 10**9]


@cocotb.test()
async def every_unit(dut):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    r = random.Random(cocotb.RANDOM_SEED)
    dut.rst_n.value = 0
    dut.tmr0.value, dut.tmr1.value, dut.grade.value = 0, 0, 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    values = [0, 1, 2, 3, 4, 5, 999, 1000, 65535, 65536, (1 << 24) - 1]
    longest = finite = 0
    for turn in range(3000):
        unit = r.randrange(6)
        v = r.choice(values + [r.getrandbits(r.randrange(1, 25))] * 8)
        g = r.randrange(3)
        v1, u1 = r.choice(values + [r.getrandbits(r.randrange(1, 25))] * 8), r.randrange(6)
        dut.tmr0.value, dut.tmr1.value, dut.grade.value = v << 8 | unit, v1 << 8 | u1, g
        await ClockCycles(dut.clk, 400)
        step = 1024 << g                                                # ns
        got = int(dut.limit.value)
        assert got == min(-(-v * NS[unit] // step), 2**32 - 1), (v, unit, g, got)      # 0 only for 0: no limit
        want = min(v1 * NS[u1] / (1 << g), 65535)
        w = int(dut.wait_cyc.value)
        assert want <= w < want + 1, (v1, u1, g, w, want)
        longest += got == 2**32 - 1
        finite += 0 < got < 2**32 - 1
    assert longest > 100 and finite > 1000
