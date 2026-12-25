"""The core-die model by itself: timing, contents, errors, and that misuse is noticed."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.utils import get_sim_time

import ref

P = dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)
PL_LG, BLK_LG, TDL = int(P.get("PL_LG", 4)), int(P.get("BLK_LG", 10)), int(P.get("TDL", 8))
SENSE, PROG, ERASE, DROP = range(4)
CELLS = (1 << 576) - 1
DEFAULT = dict(cfg_tr=100, cfg_tr_blk=0, cfg_tr_wl=0, cfg_tprog=200, cfg_ters=400, cfg_rber=0, cfg_shift_pm=0, cfg_pfail_pm=0,
               cfg_stall_pm=0, cfg_shift_max=3, cfg_bad_page=0xFFFFFF, cfg_use_mem=0, nc_valid=0, nc_op=0, nc_lvl=0, nc_plane=0, nc_row=0,
               nd_valid=0, nd_plane=0, nd_beat=0, nd_free=0, ni_valid=0, ni_plane=0, ni_beat=0, ni_data=0)


def page_of(plane, row):
    return row << PL_LG | plane


class Nand:
    """Drives at the falling edge, so what it reads there belongs to the cycle that is running."""

    def __init__(self, dut, **cfg):
        self.d = dut
        self.cfg = {**DEFAULT, **cfg}

    async def start(self):
        for k, v in self.cfg.items():
            getattr(self.d, k).value = v
        cocotb.start_soon(Clock(self.d.clk, 1, "ns").start())
        self.d.rst_n.value = 0
        await Timer(5, "ns")
        await FallingEdge(self.d.clk)
        self.d.rst_n.value = 1
        await self.tick(2)
        return self

    async def tick(self, n=1):
        for _ in range(n):
            await FallingEdge(self.d.clk)

    async def cmd(self, op, page, lvl=0):
        d, pl = self.d, page & (1 << PL_LG) - 1
        d.nc_op.value, d.nc_plane.value, d.nc_row.value, d.nc_lvl.value = op, pl, page >> PL_LG, lvl
        d.nc_valid.value = 1 << pl % 2
        await Timer(1, "ps")
        while not int(d.nc_ready.value) >> pl % 2 & 1:
            await self.tick()
        t = int(get_sim_time("ns"))
        await self.tick()
        d.nc_valid.value = 0
        return t

    async def until(self, sig, pl, level=1, limit=5000):
        for _ in range(limit):
            if int(getattr(self.d, sig).value) >> pl & 1 == level:
                return int(get_sim_time("ns"))
            await self.tick()
        raise AssertionError(f"{sig}[{pl}] never became {level}")

    async def read(self, pl, free=True):
        """The 64 words of 576 cells in the I/O latch of a plane."""
        d, out = self.d, []
        for k in range(32 + TDL):
            if k < 32:
                d.nd_valid.value, d.nd_plane.value, d.nd_beat.value = 1 << pl % 2, pl, k
                d.nd_free.value = int(free and k == 31)
            else:
                d.nd_valid.value = 0
            await Timer(1, "ps")
            v = int(d.nq_valid.value)
            assert v == ((1 << pl % 2) if k >= TDL else 0), f"answer not after exactly {TDL} cycles"
            if v:
                x = int((d.nq_data1 if pl % 2 else d.nq_data0).value)
                out += [x & CELLS, x >> 576]
            await self.tick()
        return out

    async def write(self, page, words):
        d, pl = self.d, page & (1 << PL_LG) - 1
        for k in random.sample(range(32), 32):
            d.ni_valid.value, d.ni_plane.value, d.ni_beat.value = 1 << pl % 2, pl, k
            d.ni_data.value = words[2*k] | words[2*k + 1] << 576
            await self.tick()
        d.ni_valid.value = 0

    async def sense(self, page, lvl=0):
        await self.cmd(SENSE, page, lvl)
        await self.until("np_data", page & (1 << PL_LG) - 1)
        return await self.read(page & (1 << PL_LG) - 1)


def old(page):
    return [ref.encode(ref.pattern(page, b)) for b in range(64)]


@cocotb.test(skip="MISUSE" in os.environ)
async def contents_and_code(dut):
    """Pages that were never written: the known pattern, encoded like the independent encoder does it."""
    n = await Nand(dut, cfg_stall_pm=300).start()
    for page in (0, page_of(1, 1), page_of((1 << PL_LG) - 1, (1 << 23 - PL_LG) - 1), page_of(6, 12345)):
        assert await n.sense(page) == old(page)


@cocotb.test(skip="MISUSE" in os.environ)
async def contents_from_a_file(dut):
    """+mem=: 64-byte words in the order of the addresses, as run.py has written them."""
    with open(os.environ["MEM_FILE"]) as f:
        words = [int(x, 16) for x in f.read().split()]
    n = await Nand(dut, cfg_use_mem=1).start()
    for page in (0, 1, page_of(2, 1), len(words) // 64 - 1):
        assert await n.sense(page) == [ref.encode(w) for w in words[64 * page:64 * page + 64]], page


@cocotb.test(skip="MISUSE" in os.environ)
async def timing(dut):
    n = await Nand(dut, cfg_tr=300, cfg_tr_blk=90, cfg_tr_wl=40).start()
    pl = 5
    # another plane, another block, same word line, same block, next block
    steps = [(0, 300), (3, 40), (8, 90), (1023, 90), (1022, 40), (1024, 300)]
    for row, tr in steps:
        t = await n.cmd(SENSE, page_of(pl, row))
        assert int(dut.np_idle.value) >> pl & 1 == 0
        assert await n.until("np_data", pl) - t == tr + 1, (row, tr)    # seen in the cycle after
        await n.read(pl)
    assert int(dut.opens.value) == 2 and int(dut.sense_ns.value) == sum(t for _, t in steps)
    # the next page is sensed while the I/O latch is still full, and moves up when that is freed
    await n.cmd(SENSE, page_of(pl, 0))
    await n.until("np_data", pl)
    await n.tick()
    assert int(dut.np_idle.value) >> pl & 1
    await n.cmd(SENSE, page_of(pl, 1))
    await n.tick(200)
    assert int(dut.np_idle.value) >> pl & 1 == 0                        # waits in the sense latch
    assert await n.read(pl) == old(page_of(pl, 0))
    assert await n.read(pl) == old(page_of(pl, 1))
    await n.cmd(SENSE, page_of(pl, 2))
    await n.until("np_data", pl)
    await n.cmd(SENSE, page_of(pl, 3))
    await n.tick(200)
    await n.cmd(DROP, page_of(pl, 0))
    assert int(dut.np_data.value) >> pl & 1 == 0                        # low for a cycle between two pages
    await n.tick()
    assert int(dut.np_data.value) >> pl & 1
    assert await n.read(pl) == old(page_of(pl, 3))


@cocotb.test(skip="MISUSE" in os.environ)
async def program_and_erase(dut):
    rng = random.Random(3)
    n = await Nand(dut).start()
    pl, blk = 2, 7 << BLK_LG
    new = {o: [ref.encode(rng.getrandbits(512)) for _ in range(64)] for o in range(3)}
    t = await n.cmd(ERASE, page_of(pl, blk + 77))
    assert await n.until("np_idle", pl) - t == 401
    for o in range(3):
        await n.write(page_of(pl, blk + o), new[o])
        t = await n.cmd(PROG, page_of(pl, blk + o))
        assert await n.until("np_idle", pl) - t == 201
    assert int(dut.np_fail.value) == 0
    for o in (2, 0, 1):
        assert await n.sense(page_of(pl, blk + o)) == new[o]
    assert await n.sense(page_of(pl, blk + 3)) == [CELLS] * 64          # erased
    assert await n.sense(page_of(pl, blk - 1)) == old(page_of(pl, blk - 1))      # neighbours untouched
    assert await n.sense(page_of(pl, blk + (1 << BLK_LG))) == old(page_of(pl, blk + (1 << BLK_LG)))
    assert await n.sense(page_of(pl + 2, blk)) == old(page_of(pl + 2, blk))
    await n.cmd(ERASE, page_of(pl, blk))
    await n.until("np_idle", pl)
    assert await n.sense(page_of(pl, blk)) == [CELLS] * 64
    dut.cfg_pfail_pm.value = 1000
    await n.write(page_of(pl, blk), new[0])
    await n.cmd(PROG, page_of(pl, blk))
    await n.until("np_idle", pl)
    assert int(dut.np_fail.value) == 1 << pl
    dut.cfg_pfail_pm.value = 0
    got = await n.sense(page_of(pl, blk))
    assert all((a ^ b).bit_count() == 7 for a, b in zip(got, new[0]))
    await n.cmd(ERASE, page_of(pl, blk))
    await n.until("np_idle", pl)
    assert int(dut.np_fail.value) == 0


@cocotb.test(skip="MISUSE" in os.environ)
async def raw_errors(dut):
    """Rate, spread over the word, and new positions in every read."""
    rate = 2e-3
    n = await Nand(dut, cfg_rber=int(rate * 2**32)).start()
    reads, total, where, last = 24, 0, [0] * 8, None
    for _ in range(reads):
        page = page_of(3, 9)
        got = [a ^ b for a, b in zip(await n.sense(page), old(page))]
        assert got != last
        last = got
        total += sum(x.bit_count() for x in got)
        for i in range(8):
            where[i] += sum((x >> 72 * i & (1 << 72) - 1).bit_count() for x in got)
    want = reads * 64 * 576 * rate
    dut._log.info(f"{total} wrong cells, expected {want:.0f}; by position {where}")
    assert abs(total - want) < 5 * want ** 0.5
    assert all(abs(w - want / 8) < 5 * (want / 8) ** 0.5 for w in where)


@cocotb.test(skip="MISUSE" in os.environ)
async def moved_levels(dut):
    """Moved pages have words with seven wrong cells at every level but one; a bad page at all."""
    bad = page_of(4, 40)
    n = await Nand(dut, cfg_shift_pm=500, cfg_shift_max=3, cfg_bad_page=bad, cfg_tr=20).start()
    moved = 0
    for row in range(40, 60):
        page = page_of(4, row)
        clean = old(page)
        wrong = []
        for lvl in range(4):
            e = [(a ^ b).bit_count() for a, b in zip(await n.sense(page, lvl), clean)]
            assert set(e) <= {0, 7}
            wrong.append(any(e))
        if page == bad:
            assert all(wrong)
        else:
            assert wrong in ([False] * 4, [True, False, True, True], [True, True, False, True], [True, True, True, False]), wrong
            moved += wrong[0]
    assert 3 <= moved <= 17


@cocotb.test(skip="MISUSE" not in os.environ)
async def misuse(dut):
    """One wrong step; the model has to stop the simulation. Coming to the end is a failure of the model."""
    k = int(os.environ["MISUSE"])
    n = await Nand(dut).start()
    pg = page_of(3, 5)
    good = [ref.encode(0)] * 64
    if k == 0:                                      # sense while the array works
        await n.cmd(SENSE, pg)
        await n.tick(3)
        await n.cmd(SENSE, pg + (1 << PL_LG))
    elif k == 1:                                    # sense while a page waits in the sense latch
        await n.cmd(SENSE, pg)
        await n.until("np_data", 3)
        await n.cmd(SENSE, pg)
        await n.tick(150)
        await n.cmd(SENSE, pg)
    elif k == 2:                                    # program without erase
        await n.write(pg, good)
        await n.cmd(PROG, pg)
    elif k == 3:                                    # pages of a block out of order
        await n.cmd(ERASE, pg)
        await n.until("np_idle", 3)
        await n.write(page_of(3, 1), good)
        await n.cmd(PROG, page_of(3, 1))
    elif k == 4:                                    # program of half a page
        await n.cmd(ERASE, pg)
        await n.until("np_idle", 3)
        dut.ni_valid.value, dut.ni_plane.value, dut.ni_data.value = 2, 3, 0
        await n.tick()
        dut.ni_valid.value = 0
        await n.cmd(PROG, page_of(3, 0))
    elif k == 5:                                    # read of an empty latch
        dut.nd_valid.value, dut.nd_plane.value = 2, 3
        await n.tick(2)
    elif k == 6:                                    # command changed before it was taken
        dut.cfg_stall_pm.value = 1000
        await n.tick(3)
        dut.nc_valid.value, dut.nc_plane.value = 1, 2
        await n.tick(2)
        dut.nc_plane.value = 4
        await n.tick(3)
    elif k == 7:                                    # data to be programmed over a sensed page
        await n.cmd(SENSE, pg)
        await n.until("np_data", 3)
        dut.ni_valid.value, dut.ni_plane.value = 2, 3
        await n.tick(2)
    elif k == 8:                                    # latch dropped while it is read
        await n.cmd(SENSE, pg)
        await n.until("np_data", 3)
        dut.nd_valid.value, dut.nd_plane.value = 2, 3
        await n.cmd(DROP, pg)
    elif k == 9:                                    # command on the channel of other planes
        dut.nc_valid.value, dut.nc_plane.value = 1, 3
        await n.tick(2)
    await n.tick(5)
