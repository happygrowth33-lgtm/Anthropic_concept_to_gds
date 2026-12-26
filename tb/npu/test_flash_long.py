"""What second reads cost, over many pages: python tb/npu/run.py long. The circuits and the bench of test_flash_cells.py.

Which pages can only be read at another level is a fixed function of the page number (tb/hbf/nand_model.sv), so another seed does not change them, but another
range of pages does: among these 16,000 pages there are 13 from page 0 on, and 7 from page 1,100,000 of each lane on."""
from pathlib import Path

import cocotb
from test_flash_end import pages, start, up


async def one_in_1000(dut, first):
    await start(dut, cfg_tr=2000, cfg_retry_pm=1)
    await up(dut)
    speed = await pages(dut, 4000, first, limit=900_000)
    cocotb.log.info(f"{speed:.1f} GB/s, {int(dut.beats.value)} words, {int(dut.mismatches.value)} wrong")
    Path("said.json").write_text(f"{speed:.1f}")             # in the folder of the run, for run.py
    assert speed >= 170, f"{speed:.1f} GB/s, at least 170 are expected"


@cocotb.test()
async def first_pages(dut):
    """186.3 GB/s on 26 December 2026 with the compute die repeating the reads."""
    await one_in_1000(dut, 0)


@cocotb.test()
async def upper_pages(dut):
    """191.1 GB/s."""
    await one_in_1000(dut, 1_100_000)
