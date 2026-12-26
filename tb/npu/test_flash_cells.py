"""From the flash cells to the words of the strip, the circuits of both dies in between: python tb/npu/run.py cells.

Real: the four read lanes, the end of the link and the adapter of the compute die (npu_flash_end); adapter, end of the link and read path of the base die with
its decoders (hbf_link_dev, hbf_rd_core). Models: the wires and PHYs (phy_model.sv), the flash cells (tb/hbf/nand_model.sv).
Not in it: block management, start-up, writes and flash registers of the base die (tb/two_die has them), the scrambler (off), a clock of its own for each die.
Every word is compared with the page that was asked for, and every test names the lowest speed that counts: a path that has become slower fails as well."""
from pathlib import Path

import cocotb
from test_flash_end import pages, start, up


async def read(dut, least, groups, first=0, **cfg):
    """Each of the four lanes reads `groups` pages from its page `first` on, at `least` GB/s or more."""
    await start(dut, **cfg)
    await up(dut)
    speed = await pages(dut, groups, first, limit=200_000)
    cocotb.log.info(f"{speed:.1f} GB/s, {int(dut.beats.value)} words, {int(dut.mismatches.value)} wrong")
    Path("said.json").write_text(f"{speed:.1f}")             # in the folder of the run, for run.py
    assert speed >= least, f"{speed:.1f} GB/s, at least {least} are expected"


@cocotb.test()
async def full_speed(dut):
    """A page takes 2 us in the cells, the value of the design: 219.4 GB/s on 26 December 2026, 192 are needed."""
    await read(dut, 210, 1000, cfg_tr=2000)


@cocotb.test()
async def slow_cells(dut):
    """3 us: the planes set the speed, 173.5 GB/s."""
    await read(dut, 165, 1000, cfg_tr=3000)


@cocotb.test()
async def moved_levels(dut):
    """20 of 1,000 pages can only be read at another level, up to the third: 113.8 to 123.3 GB/s. Which pages these are is a fixed function of the page number."""
    await read(dut, 100, 300, cfg_tr=2000, cfg_retry_pm=20)


@cocotb.test()
async def wrong_cells(dut):
    """75 of 100,000 cells wrong, ten times what the flash may have: the decoders hold the full speed."""
    await read(dut, 210, 1000, cfg_tr=2000, cfg_cecc_pm=75)


@cocotb.test()
async def damaged_packets(dut):
    """One packet of the link in 1,000 is damaged and sent again: 208.8 to 212.1 GB/s."""
    await read(dut, 190, 600, cfg_tr=2000, cfg_err=int(0.001 * 2**32))


@cocotb.test()
async def upper_addresses(dut):
    """Pages from the upper half of the channel: a dead top bit of the address shows only here."""
    await read(dut, 210, 300, first=1_100_000, cfg_tr=2000)
