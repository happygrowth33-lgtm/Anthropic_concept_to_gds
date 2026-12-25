"""What nand_full.sv has more than tb/hbf/nand_model.sv: reset of the dies, loss of power, factory marks, back door."""
import os
import random

import cocotb
from cocotb.utils import get_sim_time

import ref
from test_nand import BLK_LG, CELLS, PL_LG, Nand

SENSE, PROG, ERASE, DROP, RESET = range(5)
NP = 1 << PL_LG
NEW = dict(cfg_new=0, cfg_fbad_pm=0, cfg_trst_up=0, cfg_trst=0, bk_valid=0, bk_op=0, bk_page=0, bk_beat=0, bk_data=0)
LOOK, POKE, MARK, DEAD, KILL, NEED, WIPE, FORGET = range(8)
KEPT = "MISUSE" not in os.environ
SCR = "SCR=1" in os.environ["HBF_PARAMS"].split(",")


def page_no(blk, page, plane):
    return (blk << BLK_LG | page) << PL_LG | plane


class Full(Nand):
    def __init__(self, dut, **cfg):
        super().__init__(dut, **{**NEW, **cfg})

    async def off(self, cycles=20):
        """Loss of power."""
        self.d.rst_n.value = 0
        for s in ("nc_valid", "nd_valid", "ni_valid"):
            getattr(self.d, s).value = 0
        await self.tick(cycles)
        self.d.rst_n.value = 1
        await self.tick(2)

    async def bk(self, op, page, data=0, beat=0):
        d = self.d
        d.bk_valid.value, d.bk_op.value, d.bk_page.value, d.bk_beat.value, d.bk_data.value = 1, op, page, beat, data
        await self.tick()
        d.bk_valid.value = 0
        return int(d.bk_q.value), int(d.bk_next.value)

    async def reset(self):
        d = self.d
        d.nc_valid.value, d.nc_op.value = 3, RESET
        await self.tick()
        d.nc_valid.value = 0

    async def program(self, page, words, wait=True):
        await self.write(page, words)
        t = await self.cmd(PROG, page)
        if wait:
            await self.tick(2)
            await self.until("np_idle", page % NP)
        return t

    async def erase(self, page, wait=True):
        t = await self.cmd(ERASE, page)
        if wait:
            await self.tick(2)
            await self.until("np_idle", page % NP)
        return t


def words(rng):
    return [ref.encode(rng.getrandbits(512)) for _ in range(64)]


def scr(pg, plane, beat):
    """The scrambler as its owner has written it down."""
    k, out = pg << 14 | plane << 6 | beat, 0
    for j in range(512):
        h = (j + 1) * 0xB5F55337 & 0xFFFFFFFF
        h ^= h >> 16
        m = (1 + h % 3) << 14
        for t in (2, 6, 10):
            if (h >> t) % 9 < 8:
                m ^= 1 << 16 + (h >> t) % 9
        m ^= 1 << 6 + (h >> 14) % 8
        for t in (17, 20):
            if (h >> t) % 7 < 6:
                m ^= 1 << (h >> t) % 7
        out |= ((h.bit_count() + (k & m).bit_count()) & 1) << j
    return out


def zeros(w):
    return 576 - w.bit_count()


@cocotb.test(skip=not KEPT or os.environ["KIND"] != "full")
async def ready(dut):
    """nr_ready: tRST after power-up and after RESET, on both channels; a RESET is allowed at any time."""
    n = await Full(dut, cfg_trst_up=300, cfg_trst=70, cfg_new=1).start()
    for early in (0, 100, 270):                 # a RESET during the power-up time does not make it shorter
        t0 = get_sim_time("ns")
        if early:
            await n.off()
            t0 = get_sim_time("ns")
            await n.tick(early)
            await n.reset()
        while int(dut.nr_ready.value) != 3:
            assert int(dut.nr_ready.value) == 0
            await n.tick()
        assert abs(get_sim_time("ns") - t0 - max(300, early + 70)) <= 3, (early, get_sim_time("ns") - t0)
    for again in (0, 30, 0):
        await n.reset()
        await n.tick(again)
        if again:
            await n.reset()
        t0 = get_sim_time("ns")
        await n.tick()
        while int(dut.nr_ready.value) != 3:
            await n.tick()
        assert abs(get_sim_time("ns") - t0 - 70) <= 3, get_sim_time("ns") - t0
    assert await n.sense(page_no(3, 2, 5)) == [CELLS] * 64


@cocotb.test(skip=not KEPT or os.environ["KIND"] != "full")
async def factory(dut):
    """As delivered: erased, but for the marks; how many there are; marks of the back door."""
    n = await Full(dut, cfg_new=1, cfg_fbad_pm=100).start()
    marked = 0
    for pl in range(NP):
        for b in range(0, 128, 5):
            w0, nx = await n.bk(LOOK, page_no(b, 0, pl))
            assert w0 in (0, (1 << 1152) - 1) and nx == 0xFFFF
            marked += w0 == 0
    total = NP * len(range(0, 128, 5))
    assert 0.05 * total < marked < 0.16 * total, (marked, total)
    dut._log.info(f"{marked} of {total} blocks with a mark, 100 per 1000 asked for")
    a = page_no(9, 0, 3)
    for mark in (1, 0):
        await n.bk(MARK, a, mark)
        w = await n.sense(a)
        assert w == ([0, 0] + [CELLS] * 62 if mark else [CELLS] * 64)
        assert await n.sense(a + (1 << PL_LG)) == [CELLS] * 64
    rng = random.Random(3)                      # a block that is good can be programmed without an erase
    w = words(rng)
    await n.program(a, w)
    assert await n.sense(a) == w


@cocotb.test(skip=not KEPT or os.environ["KIND"] != "full")
async def power_cut(dut):
    """Programs and erases cut short after any share of their time, by a loss of power or a RESET."""
    n = await Full(dut, cfg_new=1, cfg_tprog=400, cfg_ters=900, cfg_trst=20).start()
    rng = random.Random(5)
    seen = {"as erased": 0, "nearly right": 0, "noise": 0}
    for i in range(40):
        pl, b = rng.randrange(NP), 1 + i
        good, cut = words(rng), words(rng)
        await n.program(page_no(b, 0, pl), good)
        await n.program(page_no(b, 1, pl), cut, wait=False)
        f = rng.random()
        await n.tick(int(400 * f))
        if i % 2:
            await n.off()
        else:
            await n.reset()
            await n.tick(30)
        assert int(dut.np_idle.value) == (1 << NP) - 1 and int(dut.np_data.value) == 0 and int(dut.np_fail.value) == 0
        assert await n.sense(page_no(b, 0, pl)) == good, "a finished page was changed"
        w = await n.sense(page_no(b, 1, pl))
        # no cell can have become 0 that should not: only the errors of an unstable page, 1 in 500 cells
        wrong = sum((x & ~c & CELLS).bit_count() for x, c in zip(cut, w))
        assert wrong < 150
        left = sum((~x & c & CELLS).bit_count() for x, c in zip(cut, w)) / sum(zeros(x) for x in cut)
        g = min(max((f - 0.1) / 0.8, 0), 1)
        assert abs(1 - left - g) < 0.05, (f, left)
        seen["as erased" if left > 0.98 else "nearly right" if left < 0.02 else "noise"] += 1
        assert (await n.sense(page_no(b, 1, pl)) != w) or g in (0, 1), "an unfinished page always reads the same"
        await n.erase(page_no(b, 7, pl), wait=False)
        f = rng.random()
        await n.tick(int(900 * f))
        await n.off()
        w = await n.sense(page_no(b, 0, pl))
        left = sum(zeros(x) for x in w) / sum(zeros(x) for x in good)
        g = min(max((f - 0.1) / 0.8, 0), 1)
        assert abs(1 - left - g) < 0.05, (f, left)
        await n.erase(page_no(b, 0, pl))
        assert await n.sense(page_no(b, 0, pl)) == [CELLS] * 64
        await n.program(page_no(b, 0, pl), good)
        assert await n.sense(page_no(b, 0, pl)) == good
    dut._log.info(f"cut programs: {seen}")
    assert min(seen.values()) > 1


@cocotb.test(skip=not KEPT or os.environ["KIND"] != "full")
async def back_door(dut):
    """Look, write, blocks that fail, pages that are lost or need a level, erase."""
    n = await Full(dut, cfg_new=1).start()
    rng = random.Random(7)
    a, w = page_no(5, 2, 1), words(rng)
    for k in range(32):
        await n.bk(POKE, a, w[2*k] | w[2*k + 1] << 576, k)
    assert await n.sense(a) == w and await n.sense(page_no(5, 1, 1)) == [CELLS] * 64
    q, nx = await n.bk(LOOK, a, beat=7)
    assert q == (w[14] | w[15] << 576) and nx == 3
    await n.program(page_no(5, 3, 1), w)        # the next page in order
    for op, undo in ((KILL, 0), (NEED, 0)):
        await n.bk(op, a, 2 if op == NEED else 1)
        for lvl in range(4):
            x = await n.sense(a, lvl)
            wrong = [(p ^ q).bit_count() for p, q in zip(x, w)]
            if op == NEED and lvl == 2:
                assert not any(wrong)
            else:
                assert max(wrong) == 7 and (op == NEED or min(wrong) == 7), (op, lvl, wrong)
        await n.bk(op, a, undo)
        assert await n.sense(a) == w
    await n.bk(DEAD, page_no(6, 0, 1), 1)
    await n.erase(page_no(6, 0, 1))
    assert int(dut.np_fail.value) >> 1 & 1
    await n.bk(DEAD, page_no(6, 0, 1), 0)
    await n.erase(page_no(6, 0, 1))
    assert not int(dut.np_fail.value) >> 1 & 1
    await n.bk(WIPE, a)
    assert await n.sense(a) == [CELLS] * 64 and (await n.bk(LOOK, a))[1] == 0
    await n.bk(FORGET, a)
    assert (await n.bk(LOOK, a))[1] == 0xFFFF


@cocotb.test(skip=not KEPT or not SCR or os.environ["KIND"] != "full")
async def scrambled(dut):
    """The known pattern as the base die would have written it: scrambled, then encoded."""
    key = 0xd535335318170fbc993df0e808ca498da23bd28ebc3b9faed2287151619b8e92e9e7681a3da39d63f3008a09df64d0d45b2a493ebd04fdacac4a56a7c786f473
    assert scr(0, 0, 0) == key and scr(72, 209, 22) >> 480 == 0xbaaf8899
    n = await Full(dut).start()
    rng = random.Random(9)
    for _ in range(30):
        b, pg, pl = rng.randrange(80, 128), rng.randrange(1 << BLK_LG), rng.randrange(NP)
        a = page_no(b, pg, pl)
        assert await n.sense(a) == [ref.encode(ref.pattern(a, k) ^ scr(pg, pl, k)) for k in range(64)], (b, pg, pl)


@cocotb.test(skip=not KEPT or SCR or os.environ["KIND"] != "full")
async def half_used(dut):
    """cfg_new = 0 with factory marks: known pattern everywhere but in the marked pages."""
    n = await Full(dut, cfg_fbad_pm=200).start()
    marked = 0
    for b in range(80, 100):                    # blocks that the other tests have not touched
        a = page_no(b, 0, b % NP)
        w = await n.sense(a)
        old = [ref.encode(ref.pattern(a, k)) for k in range(64)]
        marked += w[0] == 0
        assert w == old or w == [0, 0] + old[2:]
    assert 0 < marked < 12


@cocotb.test(skip=KEPT)
async def misuse(dut):
    """One of six things the base die must never do; run.py checks that the simulation dies of it."""
    k, a = int(os.environ["MISUSE"]), page_no(4, 0, 2)
    n = await Full(dut, cfg_new=1, cfg_trst=50, cfg_tprog=100, cfg_ters=100).start()
    w = words(random.Random(1))
    if k == 0:
        await n.reset()
        await n.cmd(SENSE, a)
    elif k == 1:
        await n.bk(MARK, a, 1)
        await n.erase(a)
    elif k == 2:
        await n.bk(MARK, a, 1)
        await n.program(a + (1 << PL_LG), w)
    elif k == 3:
        await n.program(a, w)
        await n.erase(a, wait=False)
        await n.tick(40)
        await n.off()
        await n.program(a, w)
    elif k == 4:
        await n.program(a, w, wait=False)
        await n.tick(30)
        await n.off()
        await n.program(a, w)
    else:
        await n.cmd(SENSE, page_no(100, 0, 2))
    await n.tick(5)
