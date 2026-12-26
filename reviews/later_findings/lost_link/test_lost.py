"""The link of a channel is lost while the read lanes of the compute die wait for pages; software follows the notes (reset adapter and link at both ends).
Do the lanes work again? Then the same with a reset of the whole flash end."""
import cocotb
from cocotb.triggers import RisingEdge, Timer
from test_flash_end import CTL, STAT, base, pages, reg, start, ticks, up


async def order(dut, first, groups):
    dut.cmd_page.value, dut.cmd_groups.value, dut.cmd_valid.value = first, groups, 1
    for _ in range(3000):
        await RisingEdge(dut.clk)
        if int(dut.cmd_ready.value): break
    else: raise AssertionError("no place for an order")
    dut.cmd_valid.value = 0


async def again(dut):
    """As in base_die_goes_away: the base die has lost its link, both ends are reset and brought up."""
    await base(dut, 1)
    await ticks(dut, 2000)
    s = await reg(dut, STAT)
    assert s >> 17 & 3, f"nobody noticed: {s:x}"
    await reg(dut, CTL, 0x100)
    cocotb.start_soon(base(dut, 7))
    await ticks(dut, 100)
    await reg(dut, CTL, 0x103)
    await ticks(dut, 100)
    await up(dut)


@cocotb.test()
async def nothing_under_way(dut):
    """Control: the link is lost while the lanes are idle."""
    await start(dut); await up(dut); await pages(dut, 10, 0)
    await again(dut)
    await pages(dut, 20, 3000)


@cocotb.test()
async def reads_under_way(dut):
    await start(dut); await up(dut); await pages(dut, 10, 0)
    b0 = int(dut.beats.value)
    await order(dut, 1000, 40)
    await ticks(dut, 1500)
    b1 = int(dut.beats.value)
    await again(dut)
    b2 = int(dut.beats.value)
    await ticks(dut, 100_000)
    b3 = int(dut.beats.value)
    cocotb.log.info(f"RESULT words asked for {256 * 40}; {b1 - b0} came before the link was lost, {b2 - b0} when it was up again, {b3 - b0} after 100,000 cycles more; link up {int(dut.d_up.value)}, status {await reg(dut, STAT):x}")
    await order(dut, 3000, 4)
    await ticks(dut, 50_000)
    b4 = int(dut.beats.value)
    cocotb.log.info(f"RESULT a new order for {256 * 4} words: {b4 - b3} came in 50,000 cycles")
    assert b4 - b0 == 256 * 44, "the lanes stand still"
