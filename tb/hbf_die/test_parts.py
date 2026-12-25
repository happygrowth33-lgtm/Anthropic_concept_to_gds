"""The keeper of the FDI and the multiplexer of the sideband alone, in cases that a whole channel hits once in a thousand resets or
never: tb_parts.sv, which checks itself.
"""
import cocotb
from cocotb.triggers import Timer


async def part(dut, i, least):
    dut.go.value = 0
    await Timer(10, "ns")
    dut.go.value = 1 << i
    for _ in range(4000):
        await Timer(2, "us")
        if int(dut.done.value) >> i & 1:
            break
    else:
        raise AssertionError("the bench does not come to its end")
    n, bad = int(dut.cases[i].value), int(dut.wrong[i].value)
    dut._log.info(f"{n} cases, {bad} times something wrong")
    assert n >= least and bad == 0, f"{n} cases, {bad} times something wrong, see the lines marked WRONG"


@cocotb.test()
async def test_parts_fdi_core(dut):
    """The adapter goes in every cycle of its start, below the bring-up controller of the open link core."""
    await part(dut, 0, 400)


@cocotb.test()
async def test_parts_fdi_slow(dut):
    """The same below a link layer that takes its time for every answer."""
    await part(dut, 1, 400)


@cocotb.test()
async def test_parts_sideband(dut):
    """Packets with one damaged bit, whichever it is: nothing false gets through, no credit is lost, and behind a packet without data everything works again."""
    await part(dut, 2, 700)
