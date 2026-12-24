"""The routed MAC row must match the RTL cycle by cycle."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer


async def run(dut, cycles, **cfg):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for k, v in {**dict(int4=0, tok=8, gap_pm=0, corners=0), **cfg}.items():
        getattr(dut, k).value = v
    dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await Timer(cycles, "ns")
    got = {k: int(getattr(dut, k).value) for k in ("blocks", "results", "diffs")}
    dut._log.info(f"GATES {cfg} {got}")
    assert got["results"] > cycles / 64 * 0.6 and got["diffs"] == 0, got


@cocotb.test()
async def int8(dut):
    await run(dut, 6000, int4=0, gap_pm=40)


@cocotb.test()
async def int4(dut):
    await run(dut, 6000, int4=1, gap_pm=40)


@cocotb.test()
async def int8_corners(dut):
    await run(dut, 3000, int4=0, corners=1)


@cocotb.test()
async def int4_corners(dut):
    await run(dut, 3000, int4=1, corners=1)


@cocotb.test()
async def last_row(dut):
    await run(dut, 3000, int4=1, tok=1)
