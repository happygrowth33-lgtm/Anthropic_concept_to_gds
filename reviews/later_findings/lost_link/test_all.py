"""After the lanes stand still (test_lost.reads_under_way): does a reset of the whole flash end, and only that, bring them back?"""
import cocotb
from cocotb.triggers import RisingEdge
from test_flash_end import base, pages, reg, start, ticks, up
from test_lost import again, order


@cocotb.test()
async def reset_of_all(dut):
    await start(dut); await up(dut); await pages(dut, 10, 0)
    await order(dut, 1000, 40)
    await ticks(dut, 1500)
    await again(dut)
    b = int(dut.beats.value)
    await ticks(dut, 20_000)
    cocotb.log.info(f"RESULT standing still: {int(dut.beats.value) - b} words in 20,000 cycles")
    dut.rst_n.value = 0; cocotb.start_soon(base(dut, 0))
    await ticks(dut, 100)
    dut.rst_n.value = 1; cocotb.start_soon(base(dut, 7))
    await up(dut)
    b = int(dut.beats.value)
    await order(dut, 3000, 4)
    await ticks(dut, 20_000)
    n = int(dut.beats.value) - b
    cocotb.log.info(f"RESULT after a reset of the whole flash end: {n} of 1,024 words")
    assert n == 1024
