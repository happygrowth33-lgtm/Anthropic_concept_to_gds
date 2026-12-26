"""Second set of tests for NEW-RD-1, by the second checker: cases that test_hbf_top_move.py does not hold. Every one asks for what should happen."""
import os

import cocotb

from host import NB, PAGES, PL_LG, SPARES, Read
from ref_top import UECC
from test_hbf_top_move import GOOD, PLANE, begin, dies, look, lost_in, newest, out_of_buffers, page_of, write


@cocotb.test()
async def page0_without_keep(dut):
    """KEEP = 0 as after a reset. A read of page 0 needs level 3 at its old place; between two of its levels the host writes page 0 anew.
    The new copy can be read at level 0 and no other (+strict=1)."""
    h = await begin(dut, keep=0)
    wait = int(os.environ.get("WAIT", 600))
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    for b in range(NB + SPARES):
        await h.back(5, b, 0, PLANE, data=3 if b == x else 8)
    first = await look(h, "1. page 0 at its old place, nobody writes", 0)
    assert first == (GOOD, True), first
    await out_of_buffers(h, 8, 9)
    got = await look(h, f"2. page 0 is written {wait} cycles after the read", 0, wait, wpage=0)
    lost = await lost_in(h, 1)
    await out_of_buffers(h, 8, 9)
    again = await look(h, "3. the same read once more", 0)
    dut._log.info(f"old block {x}: {lost} lost pages counted for the block that holds it now; smart log lost {(await h.smart())['lost']}, "
                  f"error log {await h.errors()}")
    assert again == (GOOD, True), again
    assert got == (GOOD, True) and lost == 0, (got[0], lost)


@cocotb.test()
async def hot_block(dut):
    """The usual reason for a refresh: the block has been read more often than RDLIM. The same scene as level_kept.
    A false loss is not booked on the new block here: rtl/hbf/hbf_blk_eng.sv leaves it out while the block is marked `over`."""
    h = await begin(dut)
    n, wait = 5, int(os.environ.get("WAIT", 600))
    await h.wr("RDLIM", 4)
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    for k in range(3):                                          # more than 4 senses of the block
        await h.play([Read(1, 9, page_of(1, k, PLANE) << 12, 63) for k in range(6, 12)])
    entry = await h.access(0x10000 + 8 * (1 << PL_LG | PLANE) + 4), await h.access(0x10000 + 8 * (1 << PL_LG | PLANE))
    dut._log.info(f"entry of the block before the rewrite: {entry[0]:08x} {entry[1]:08x}")
    codes = []
    pages = [5, 7]
    for n in pages:
        await h.back(5, x, n, PLANE, data=3)
    since = len(h.dies)
    await h.play(writes=write(h, 1, range(5)))
    y = await newest(h, since)
    for n in pages:
        await h.back(5, y, n, PLANE, data=1)
    for n in pages:
        codes.append(await look(h, f"page {n} moves", n, wait))
        await h.play(writes=write(h, 1, [n + 1]))
    lost = await lost_in(h, 1)
    entry = await h.access(0x10000 + 8 * (1 << PL_LG | PLANE) + 4), await h.access(0x10000 + 8 * (1 << PL_LG | PLANE))
    dut._log.info(f"old block {x}, new block {y}: entry now {entry[0]:08x} {entry[1]:08x}, {lost} lost pages counted, answers {[c[0] for c in codes]}")
    await h.play(writes=write(h, 1, range(9, PAGES)))
    dut._log.info(f"rewrite finished: {await lost_in(h, 1)} lost pages counted; smart log lost {(await h.smart())['lost']}")
    for k in range(2):                                          # the next refresh of this block
        await h.play(writes=write(h, 1, range(PAGES)))
        dut._log.info(f"after rewrite {k + 1}: physical blocks out of use {await h.rd('BLOCKS') >> 16}, SPARE {await h.rd('SPARE')}")
    # status 5 with info 1 is right here: it says that the block has been read more often than RDLIM
    assert all(good and UECC not in {s for s, _ in c} for c, good in codes), f"two good pages were answered with {[c[0] for c in codes]}"
    assert lost == 0, f"{lost} losses booked"


@cocotb.test()
async def pages_go_back(dut):
    """The rewrite fails at page 6 of the new block. The host starts again with page 0: with its DONE the pages 1..5 are read from the old block
    again, all at once. A read of page 3, between two levels at that moment."""
    h = await begin(dut)
    n, wait = 3, int(os.environ.get("WAIT", 600))
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    since = len(h.dies)
    await h.play(writes=write(h, 1, range(6)))
    y = await newest(h, since)
    await h.back(3, y, 0, PLANE, data=1)                        # from now on every program in this block fails
    w = write(h, 1, [6])
    await h.play(writes=w)
    await h.flushed()
    h.log.step()
    dut._log.info(f"old block {x}, new block {y}; program of page 6: {w[0].status}/{w[0].info}")
    await h.back(3, y, 0, PLANE, data=0)
    await h.back(5, y, n, PLANE, data=3)                        # where it is now
    await h.back(5, x, n, PLANE, data=8)                        # where it will be: level 0 only
    first = await look(h, "1. nobody writes", n)
    await out_of_buffers(h, 8, 9)
    got = await look(h, f"2. page 0 is written {wait} cycles after the read of page {n}", n, wait, wpage=0)
    lost = await lost_in(h, 1)
    dut._log.info(f"{lost} lost pages counted for the block that holds page 0 now; smart log lost {(await h.smart())['lost']}")
    assert first == (GOOD, True), first
    assert got == (GOOD, True), got[0]
