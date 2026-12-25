"""Starts of a complete channel that need a bench with a short time limit of hbf_boot (BOOT_LIMIT, see run.py)."""
import cocotb

from host import BOOT_LIMIT, NB, NP, PL_LG, BLK_LG, SPARES, Host
from ref_top import OK


def rows(block, planes, pages):
    """Pages of one block on some planes, in the order in which a host writes them."""
    return [block << PL_LG + BLK_LG | n << PL_LG | p for n in pages for p in planes]


async def write(h, pages, want=None):
    await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3, want=want)])
    await h.check()


@cocotb.test(skip=BOOT_LIMIT > 1_000_000)
async def half_silent(dut):
    """A new device in which one plane of every pair does not answer. The start waits its whole time limit for each of those that could have
    a copy of the tables and an eighth of it for each of the others: with 128 planes 184 ms, BUCCAP.TO is 500 (2968). The others work.
    Known, for the second round: the partner of a silent plane without tables is given up with it, commands to it get 0x1."""
    dead = range(0, NP, 2)
    h = await Host(dut, cfg_tr=200, cfg_tprog=500, cfg_ters=900, cfg_mute=sum(1 << p for p in dead)).power_up(wait=False)
    t, limits = h.now(), 4 + (len(dead) - 4) / 8
    await h.until(dut.run, 1, 100 * BOOT_LIMIT, "the start does not end")
    t = h.now() - t
    lost = (await h.rd("BLOCKS") >> 16) / (NB + SPARES + 1)
    dut._log.info(f"run after {t / BOOT_LIMIT:.2f} time limits, {limits:.2f} of them for the silent planes; {lost} planes given up")
    assert 0 < t - limits * BOOT_LIMIT < 150_000, "the rest is a first start, 143,765 cycles here when all planes answer"
    assert await h.rd("STAT") >> 10 & 7 == 1, "a new device"
    await h.enable()
    beside, others = range(1, 8, 2), range(9, NP, 2)            # partners of planes with tables and of planes without
    assert lost in (len(dead), len(dead) + len(others)), "only the silent planes, or their partners too"
    good = rows(1, beside if lost > len(dead) else [*beside, *others], range(4))
    await write(h, good)
    await h.play(h.spread(good, style="any"))
    assert (await h.check())[OK]
    if lost > len(dead):
        await write(h, rows(1, others, range(2)), want=(1, 0))
