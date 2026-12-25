"""Functional tests of the write path of the HBF base die against the rules in ref_wr.py."""
import os

import cocotb

from bench_wr import BLK_LG, LB_W, NBK, NP, NPG, NU, OID_W, PL_LG, Bench, page_of
from ref_wr import ADDR, DEAD, FIELD, HEAT, LIMIT, OK, OVER, PREV, PROG, SKIP, STOP, TIME

LONG = int(os.environ.get("LONG", 1))           # so many times more random traffic
SPARES = 4


def codes(c, cmds):
    """Answers of these commands, in the order of the list."""
    by = {x.num: x.answer for x in c.cmds}
    return [by[x[6]] for x in cmds]


def codes_at(c, cmds):
    """Cycles in which they were answered."""
    by = {x.num: x.t_b for x in c.cmds}
    return [by[x[6]] for x in cmds]


# ---------------------------------------------------------------------------- the straight way
@cocotb.test()
async def one_page(dut):
    """Page 0 of a block in one burst, then page 1."""
    b = await Bench(dut).start()
    await b.play(b.whole(page_of(0, 0, 0), port=0, id=5))
    await b.play(b.whole(page_of(0, 1, 0), port=1, id=6))
    c = await b.check()
    assert c.stat["good"] == 2


@cocotb.test()
async def singles(dut):
    """64 single writes per page, in any order over all ports; the pages of a block one behind the other."""
    b = await Bench(dut).start()
    cmds = []
    for pg in range(NPG if NPG < 9 else 4):
        cmds += b.cut(page_of(1, pg, 3), 64)
    await b.play(cmds)
    c = await b.check()
    assert set(codes(c, cmds)) == {OK}


@cocotb.test()
async def all_planes(dut):
    """As many pages at once as may wait, over all planes, ports and burst lengths."""
    b = await Bench(dut).start()
    cmds = []
    for i in range(max(NU, 2 * NP)):
        pl, k = i % NP, i // NP
        cmds += b.cut(page_of(k // 4 % NBK, k % 4, pl), b.rng.choice((1, 1, 2, 3, 8)), dly=60, ports=[(pl ^ pl >> 2) % 4])
    await b.play(cmds)
    c = await b.check()
    assert set(codes(c, cmds)) == {OK}


@cocotb.test()
async def at_once(dut):
    """Pages for all planes, or for all planes of one core-die channel, are complete when all of them may begin at the same
    moment: a plane is only taken when it is its turn to be loaded (the check asks for 200 cycles)."""
    b = await Bench(dut, cfg_tprog=3000, cfg_ters=300).start()
    await b.play([x for pl in range(NP) for x in b.whole(page_of(0, 0, pl), port=pl % 4, id=pl)])
    marks = []
    for k, planes in ((1, range(NP)), (2, range(0, NP, 2)), (2, range(1, NP, 2)), (3, range(NP))):
        await b.rest()
        await b.set(cfg_max_prog=1)
        await b.begin([x for pl in planes for x in b.whole(page_of(0, k, pl), port=pl // 2 % 4, id=pl)])
        await b.cycles(1500)
        marks.append((int(dut.now.value), len(planes)))
        await b.set(cfg_max_prog=NP)
        await b.end()
    c = await b.check()
    assert c.stat["good"] == b.n
    for t, n in marks:
        assert sum(r[0] == "P" and t < r[1] < t + 40 * NP for r in c.log.rows) == n - 1, "not all at once"


# ---------------------------------------------------------------------------- codes
@cocotb.test()
async def fields(dut):
    """0x3 and 0x1: what is wrong with a command in itself. Nothing of it may come near a page that waits."""
    b = await Bench(dut).start()
    pg = page_of(1, 0, 2)
    out = 1 << PL_LG + BLK_LG + LB_W
    first = [b.cmd(0, 1, pg, 0, 31)]
    bad = [b.cmd(p % 4, p, pg, 32, 3, user=u) for p, u in enumerate([1 << k for k in (0, 1, 3, 4, 5, 6, 7, 8)] + [3, 0x1FF])]
    bad += [b.cmd(1, 7, pg, 63, 1), b.cmd(2, 7, pg, 1, 63), b.cmd(3, 7, pg, 0, 64), b.cmd(0, 7, pg, 0, 255), b.cmd(0, 7, out, 5, 64, user=2)]
    bad += [b.cmd(k % 4, 8, pg, 32 + k, k % 3, low=1 << k) for k in range(6)]   # an address that is not on 64 bytes
    bad += [b.cmd(1, 8, pg, 32, 31, low=0x17), b.cmd(2, 8, page_of(1, 1, 2), 0, 63, low=0x3F), b.cmd(3, 8, out, 5, 3, low=32)]
    far = [b.cmd(k % 4, 9, out << k, 32) for k in range(24 - PL_LG - BLK_LG - LB_W)] + [b.cmd(1, 9, 0xFFFFFF, 0, 63)]
    last = [b.cmd(0, 1, pg, 32, 31, user=4)]                                    # AWUSER[2] has no meaning for a write
    await b.begin(first)
    await b.answers(n=0)
    await b.begin(bad + far)
    await b.answers(n=len(bad + far))                                           # the page still waits for its other half
    await b.begin(last)
    await b.end()
    c = await b.check()
    assert codes(c, bad) == [FIELD] * len(bad) and codes(c, far) == [ADDR] * len(far)
    assert codes(c, first + last) == [OK] * 2


@cocotb.test()
async def twice(dut):
    """0x2: a piece that is there already, in a page that waits and in one that is written; the page itself goes on."""
    b = await Bench(dut).start()
    p0, p1 = page_of(2, 0, 1), page_of(2, 1, 1)
    a = [b.cmd(0, 1, p0, 0, 15), b.cmd(1, 2, p0, 16, 15), b.cmd(2, 3, p0, 40, 23)]
    dup = [b.cmd(3, 4, p0, 15, 0, dly=100), b.cmd(3, 5, p0, 16, 0), b.cmd(3, 6, p0, 30, 9), b.cmd(3, 7, p0, 63, 0), b.cmd(3, 8, p0, 0, 63)]
    await b.begin(a + dup)
    await b.cycles(400)
    rest = [b.cmd(0, 1, p0, 32, 7)]
    await b.play(rest)
    late = [b.cmd(0, 1, p1, 0, 63), b.cmd(0, 2, p1, 3, 0, dly=300)]
    await b.play(late)
    again = [b.cmd(1, 1, p1, 3, 0), b.cmd(2, 1, p1, 4, 9)]                       # page 1 is written: too late for it
    await b.play(again)
    c = await b.check()
    assert codes(c, a + rest) == [OK] * 4 and codes(c, dup) == [OVER] * 5 and codes(c, late) == [OK, OVER]
    assert codes(c, again) == [OVER] * 2


@cocotb.test()
async def skipped(dut):
    """0x6/1: a page before this one is missing. What waits behind it goes, too; the block goes on where it stands."""
    b = await Bench(dut).start()
    await b.play(b.whole(page_of(0, 0, 5)))
    two = [x for pg in (2, 3, 4) for x in b.whole(page_of(0, pg, 5), port=0, dly=80)]
    await b.play(two)
    one = [x for pg in (1, 2, 3) for x in b.whole(page_of(0, pg, 5), port=1, dly=80)]
    await b.play(one)
    fresh = b.whole(page_of(3, 1, 5))                                           # a block that holds nothing
    await b.play(fresh)
    c = await b.check()
    assert codes(c, two) == [SKIP] * 3 and codes(c, one) == [OK] * 3 and codes(c, fresh) == [SKIP]


@cocotb.test()
async def limit(dut):
    """0x4: one page more than may wait. Pieces of the pages that wait still go in."""
    b = await Bench(dut, cfg_max_units=NU).start()
    n = NU
    pages = [page_of(i // NP % NBK, i // (NP * NBK), i % NP) for i in range(n + 3)]
    half = [b.cmd(i % 4, i, p, 0, 31) for i, p in enumerate(pages[:n])]
    await b.begin(half)
    await b.until(lambda: int(dut.st_units.value) == n)
    more = [b.cmd(i % 4, i, p, 0, 63) for i, p in enumerate(pages[n:])]
    await b.begin(more)
    await b.cycles(1000)
    rest = [b.cmd(i % 4, i, p, 32, 31) for i, p in enumerate(pages[:n])]
    await b.play(rest)
    again = [b.cmd(i % 4, i, p, 0, 63) for i, p in enumerate(pages[n:])]
    await b.play(again)
    few = b.cfg["cfg_max_units"]
    c = await b.check()
    assert codes(c, half + rest) == [OK] * 2 * n and codes(c, more) == [LIMIT] * 3, codes(c, more)
    assert codes(c, again) == [OK] * 3 and few == n


@cocotb.test()
async def limit_small(dut):
    """The same with a limit of 1 and of 3, and with pages that need their answers taken before their place is free."""
    b = await Bench(dut, cfg_max_units=1).start()
    for lim in (1, 3):
        await b.set(cfg_max_units=lim)
        await b.play([x for i in range(3 * lim) for x in b.whole(page_of(lim, i, 2), port=0, dly=70)])
    for lim in (1, 3):
        await b.set(cfg_max_units=lim)
        hold = [b.cmd(0, 5, page_of(4 + lim, 0, i), 0, 63, hold=1500) for i in range(lim)]
        extra = b.whole(page_of(4 + lim, 0, 9), port=1, dly=600)
        await b.play(hold + extra)
    c = await b.check()
    assert c.stat["0x4"] > 4


@cocotb.test()
async def limit_edge(dut):
    """As many pages open as may be, all the time: the next one comes in the cycle after the last answer of another one, and
    gets no 0x4. Reads that still take data from the page before keep its place occupied."""
    b = await Bench(dut, cfg_tprog=300, cfg_ters=200).start()
    gone = 0
    for lim, reads, wait in ((NU, 0, 0), (NU, 200, 500), (5, 100, 0), (1, 200, 0), (NU - 1, 200, 900)):
        await b.set(cfg_max_units=lim, cfg_pw_pm=reads, cfg_fstall_pm=wait, cfg_lat=3 if reads else 30)
        n = 2 * lim + 12
        cmds = []
        for i in range(n):
            pg, pl = divmod(i, NP)
            page = page_of((gone // 1000 + pg // NPG) % NBK, pg % NPG, pl)
            cmds += b.whole(page, port=pl % 4, dly=-(gone % 1000 + i - lim + 1) if i >= lim else 0)
        await b.play(cmds)
        gone += 1000 + n
    c = await b.check()
    assert c.stat["good"] == b.n and c.stat["page forwarded"] > 20, c.stat


@cocotb.test()
async def late(dut):
    """0x5: a page that is not complete in time, and the ones behind it. A page that is complete may wait for ever."""
    b = await Bench(dut, cfg_t_collect=3).start()
    old = [b.cmd(0, i, page_of(0, i, 1), 0, 63 if i != 1 else 62, dly=20) for i in range(4)]
    await b.play(old)
    await b.cycles(200)
    slow = [b.cmd(1, 7, page_of(1, 0, 2), 0, 63, hold=2000), b.cmd(2, 7, page_of(1, 0, 3), 0, 63, hold=8000)]
    await b.play(slow)
    c = await b.check()
    assert codes(c, old) == [OK, TIME, SKIP, SKIP] and codes(c, slow) == [OK, TIME]
    b = Bench(dut, cfg_t_collect=0)                                             # 0: no limit
    await b.set(**b.cfg)
    await b.reset()
    wait = [b.cmd(1, 7, page_of(1, 0, 2), 0, 63, hold=60000)]
    await b.play(wait)
    c = await b.check()
    assert codes(c, wait) == [OK]


@cocotb.test()
async def late_long(dut):
    """The longest limits, up to 73 minutes: 0x5 comes for them, too. The clock is set forward while the pages wait."""
    b = await Bench(dut).start()
    for limit in (0xFFFFFFFF, 0xFFFFFFFE, 0x80000000, 0x7FFFFFFF):
        skip = min(limit, 0xFFFFFFFE) - 4
        await b.set(cfg_t_collect=limit)
        await b.reset()
        cmds = [b.cmd(1, 7, page_of(1, 0, 2), 0, 62), b.cmd(2, 8, page_of(1, 0, 3), 0, 63, hold=2500)]
        await b.begin(cmds)
        await b.cycles(1500)
        clock = dut.u_dut.u_ctl.u_dir.now
        clock.value = int(clock.value) + skip & 0xFFFFFFFF
        await b.end()
        c = await b.check(skip=skip)
        assert codes(c, cmds) == [TIME, OK], hex(limit)


# ---------------------------------------------------------------------------- order inside a block
@cocotb.test()
async def chain(dut):
    """All pages of some blocks at once, complete in any order: they go into the array one behind the other."""
    b = await Bench(dut).start()
    n = min(NPG, 8)
    for turn in range(4 * LONG):
        cmds, tail = [], []
        for k, pl in enumerate((0, 1, 6, 7)):
            for pg in range(n):                                                 # the first pieces of a block in order, over one port
                at = b.rng.randrange(1, 64)
                cmds.append(b.cmd(k, b.rng.randrange(9), page_of(k + turn & 3, pg, pl), 0, at - 1))
                tail.append(b.cmd(b.rng.randrange(4), b.rng.randrange(9), page_of(k + turn & 3, pg, pl), at, 63 - at, dly=b.rng.choice((0, 0, 900))))
        b.rng.shuffle(tail)
        await b.begin(cmds)
        await b.until(lambda: int(dut.n_aw.value) == b.n)
        await b.play(tail)
    c = await b.check()
    assert c.stat["good"] == b.n


@cocotb.test()
async def last_page(dut):
    """Two blocks are written to their ends, 1,024 pages at full size. Every page gets 0x2 then, only page 0 starts a block anew."""
    b = await Bench(dut, cfg_tprog=100, cfg_ters=300).start()
    pages, most = [[page_of(NBK - 1, pg, pl) for pg in range(NPG)] for pl in (0, NP - 1)], min(NU // 2, 24)
    order = [p for pair in zip(*pages) for p in pair]
    first = [x for i, p in enumerate(order) for x in b.whole(p, port=i % 4, id=i % 50, dly=min(0, most - 1 - i))]
    await b.play(first, limit_us=3000)
    p = pages[1]                                                                # the other block is read back at the end
    late = [b.cmd(0, 1, p[-1], 0, 63), b.cmd(1, 1, p[-1], 63, 0), b.cmd(2, 2, p[NPG // 2], 0, 63), b.cmd(3, 3, p[1], 0, 63)]
    await b.play(late)
    anew = b.whole(p[0], port=2, id=4) + b.whole(p[1], port=2, id=4)
    await b.play(anew)
    early = [b.cmd(0, 1, p[-1], 0, 63)]                                         # page 2 comes first now
    await b.play(early)
    c = await b.check()
    assert codes(c, first + anew) == [OK] * (2 * NPG + 2) and codes(c, late) == [OVER] * 4 and codes(c, early) == [SKIP]
    assert c.stat["page read back"] == NPG + 2


@cocotb.test()
async def rounds(dut):
    """Page 0 comes while older pages of its block wait: they are finished first, then the block starts again."""
    b = await Bench(dut, cfg_t_collect=8).start()
    cases = 0
    for pl, (miss_old, miss_new, zero) in enumerate([(None, None, 1), (2, None, 1), (None, 0, 1), (None, 1, 1), (2, 0, 1), (1, None, 1), (2, 1, 1), (None, None, 0)]):
        blk = 2
        if zero:
            await b.play(b.whole(page_of(blk, 0, pl)))
        first = 1 if zero else 0
        old = [b.cmd(0, 3, page_of(blk, pg, pl), 0, 63 if pg != miss_old else 60) for pg in range(first, 4)]
        new = [b.cmd(0, 3, page_of(blk, pg, pl), 0, 63 if pg != miss_new else 60, hold=30 * pg) for pg in range(0, 3)]
        tail = [b.cmd(0, 3, page_of(blk, 3, pl), 0, 63)]                        # belongs to the new round
        await b.begin(old + new + tail)
        cases += 1
        if pl % 2:
            await b.end()
    await b.end()
    c = await b.check()
    assert c.stat["good"] > 30 and c.stat["0x5"] >= 6 and cases == 8


# ---------------------------------------------------------------------------- failures
@cocotb.test()
async def program_fails(dut):
    """0x7 for the page, 0x6/2 for all that wait behind it, whatever they are doing at that moment. Then page 0 again."""
    b = await Bench(dut, cfg_tprog=600, cfg_ters=300, cfg_lat=6).start()
    n, seen = 0, set()
    for i in range(48 * LONG):
        pl, blk = i % NP, i // NP % NBK
        await b.play([x for pg in range(2) for x in b.whole(page_of(blk, pg, pl), port=0, dly=64)])
        await b.set(cfg_pfail_pm=1000)
        bad = b.whole(page_of(blk, 2, pl), port=0)
        # the pages behind it: at any distance from the failure
        d = b.rng.randrange(0, 1200)
        behind = [b.cmd(1, 5, page_of(blk, 3, pl), 0, 63, dly=0, hold=b.rng.choice((0, 0, 200, 700))),
                  b.cmd(1, 5, page_of(blk, 4, pl), 0, 40, hold=b.rng.choice((0, 300))), b.cmd(2, 5, page_of(blk, 4, pl), 41, 22, hold=0)]
        await b.begin(bad)
        await b.cycles(d + 1)
        await b.begin(behind)
        await b.answers(n=b.n - 3)
        await b.set(cfg_pfail_pm=0)
        await b.end()
        await b.play(b.whole(page_of(blk, 0, pl)))
        n += 1
        seen.add(d // 100)
    c = await b.check()
    assert c.stat["0x7"] == n and c.stat["0x6/2"] > n and len(seen) > 8


@cocotb.test()
async def erase_fails(dut):
    """Page 0 goes to another block when its erase fails; 0x8/1 when there is none left, then 0x1."""
    b = await Bench(dut, cfg_pfail_pm=1000, cfg_ters=200).start()
    first = [b.cmd(0, 1, page_of(1, pg, 4), 0, 63) for pg in range(3)]
    await b.play(first)
    await b.set(cfg_pfail_pm=0)
    then = [b.cmd(0, 1, page_of(1, pg, 4), 0, 63) for pg in range(3)]
    await b.play(then)
    other = [b.cmd(0, 1, page_of(2, pg, 4), 0, 63) for pg in range(3)]           # its own block is still good
    await b.play(other)
    c = await b.check()
    assert codes(c, first) == [DEAD, ADDR, ADDR] and codes(c, then) == [ADDR] * 3 and codes(c, other) == [OK] * 3
    assert sum(r[0] == "H" and r[2] == 3 for r in c.log.rows) == SPARES + 1, "one event per erase that failed"


@cocotb.test()
async def gone_block(dut):
    """A block is retired: at the OPEN of a page 0 for which no healthy block is left (0x8/1), and under a page that is being
    programmed (0x1). Its other pages lie in the read buffers; once the host knows, they are not read from there any more."""
    b = await Bench(dut, cfg_ters=200, cfg_tprog=400, cfg_tr=60).start()
    last = []

    async def look(blk, pl, pages, n, wait=150):
        for pg in [pg for _ in range(n) for pg in pages]:
            await b.pulse("look_go", look_page=page_of(blk, pg, pl))
            await b.cycles(wait)
    for pl in (4, 7, 9, 14):
        await b.play([b.cmd(0, 1, page_of(blk, pg, pl), 0, 63) for blk in (1, 3) for pg in range(3)])
        await b.set(cfg_pfail_pm=1000)                                          # page 3 fails: the block is bad, 0 .. 2 can be read
        bad = [b.cmd(0, 1, page_of(1, 3, pl), 0, 63), b.cmd(0, 1, page_of(2, 0, pl), 0, 63)]    # block 2 uses up all the spare ones
        await b.play(bad)
        await b.set(cfg_pfail_pm=0)
        await b.until(lambda: int(dut.quiet.value))
        await look(1, pl, (1, 2), 2)
        z = b.cmd(1, 2, page_of(1, 0, pl), 0, 63)
        await b.begin([z])
        await look(1, pl, (1, 2), 12, 11)                                       # before, in between and after the answer
        await b.end()
        await look(1, pl, (1, 2, 0), 2)
        z2 = b.cmd(1, 2, page_of(1, 0, pl), 0, 63)
        await b.play([z2])
        # the same under a page 3 of block 3
        await look(3, pl, (0, 2), 2)
        await b.set(cfg_lost_pm=1000)
        y = b.cmd(2, 3, page_of(3, 3, pl), 0, 63)
        await b.begin([y])
        await look(3, pl, (0, 2), 40, 11)
        await b.end()
        await look(3, pl, (0, 2), 2)
        await b.set(cfg_lost_pm=0)
        last.append((pl, bad, z, z2, y))
    c = await b.check()
    for pl, bad, z, z2, y in last:
        assert codes(c, bad) == [PROG, DEAD] and codes(c, [z, z2, y]) == [DEAD, ADDR, ADDR]
        for blk, x, pages in ((1, z, (1, 2)), (3, y, (0, 2))):
            told = next(k.t_b for k in c.cmds if k.num == x[6])
            for pg in pages:
                at = [[r[1] for r in c.log.rows if r[0] == k and r[2] == page_of(blk, pg, pl)] for k in "hK"]
                assert sum(t < told for t in at[0]) >= 2 and sum(t > told for t in at[1]) >= 2, "nothing was tested"
    assert c.stat["good"] == 24


@cocotb.test()
async def no_block_now(dut):
    """0x4 for a page 0 that hbf_blk sends away: only the ones behind it go as well (0x6/1)."""
    b = await Bench(dut, cfg_later_pm=1000).start()
    a = [b.cmd(0, 1, page_of(0, pg, 4), 0, 63) for pg in range(3)]
    await b.play(a)
    await b.set(cfg_later_pm=0)
    a2 = [b.cmd(0, 1, page_of(0, pg, 4), 0, 63) for pg in range(3)]
    await b.play(a2)
    c = await b.check()
    assert codes(c, a) == [LIMIT, SKIP, SKIP] and codes(c, a2) == [OK] * 3


# ---------------------------------------------------------------------------- answers
@cocotb.test()
async def same_id(dut):
    """Pages that finish in any order, refused commands in between: answers of one ID wait for each other, others do not."""
    b = await Bench(dut, cfg_tprog=1000).start()
    cmds = []
    for i in range(24):                                                         # one ID per port, holds of any length
        cmds += [b.cmd(i % 4, 7, page_of(1, 0, i % NP) if i < NP else page_of(2, 0, i % NP), 0, 63, hold=b.rng.randrange(0, 3000))]
        if i % 3 == 0:
            cmds += [b.cmd(i % 4, 7, page_of(1, 0, i % NP), 0, 0, user=8, hold=b.rng.randrange(0, 90))]
        if i % 3 == 1:
            cmds += [b.cmd(i % 4, 8 + i, page_of(1, 0, i % NP), 0, 0, user=8)]  # another ID: answered long before
    await b.play(cmds)
    c = await b.check()
    fast = [x for x in c.cmds if x.id > 8]
    slow = [x for x in c.cmds if x.id == 7 and x.answer == OK]
    assert max(x.t_b - x.last for x in fast) < 100 and max(x.t_b - x.last for x in slow) > 2000
    assert c.stat["good"] == 24


@cocotb.test()
async def one_id(dut):
    """One ID over and over on each port: the next command comes at any distance from the answer to the one before it, also in
    the cycle in which that answer leaves the table of the IDs."""
    b = await Bench(dut).start()
    await b.play([b.cmd(i % 4, 7, page_of(1, 0, 0), 0, 0, user=8, dly=b.rng.randrange(0, 24)) for i in range(800)])
    c = await b.check()
    assert c.stat["0x3"] == b.n


@cocotb.test()
async def port_blocked(dut):
    """BREADY of one port stays low: the other three go on. Then it takes everything at once."""
    b = await Bench(dut, cfg_tprog=300, cfg_bhold=2).start()
    for pg in range(3):
        cmds = [x for i in range(12) for x in b.cut(page_of(3, pg, i), 4, ids=3)]
        await b.begin(cmds)
        await b.until(lambda: int(dut.st_pages.value) == 12 * (pg + 1))         # programs go on without the answers
    await b.cycles(3000)
    asked = int(dut.n_aw.value) - int(dut.n_b.value)
    await b.set(cfg_bhold=0)
    await b.end()
    c = await b.check()
    stuck = [x for x in c.cmds if x.port == 1]
    first = min(x.t_b for x in stuck)
    assert sum(x.t_b > first - 10 for x in c.cmds if x.port != 1) == 0, "another port waited"
    assert asked == len(stuck) and c.stat["good"] == b.n


@cocotb.test()
async def many_commands(dut):
    """More single writes than there are places for commands: 0x4 for those, the others are not disturbed."""
    b = await Bench(dut).start()
    n = 24
    first = [b.cmd(p, k, page_of(0, 0, i % NP) if i < NP else page_of(1, 0, i % NP), k) for k in range(48) for i in range(n) for p in [i % 4]]
    await b.begin(first)
    await b.until(lambda: int(dut.n_aw.value) == b.n)
    await b.cycles(400)
    c0 = int(dut.n_b.value)
    c1 = b.n - c0
    assert c1 <= (1 << 10) and c0 > 0, (c0, c1)
    await b.set(cfg_t_collect=1)                                                # the rest will never come
    await b.end()
    c = await b.check()
    assert c.stat["0x4"] >= c0 and c.stat["0x5"] + c.stat["0x4"] == b.n         # some wait behind others with their ID


# ---------------------------------------------------------------------------- reads of pages that wait
@cocotb.test()
async def look(dut):
    """Look-ups of one page at every moment of its life: nothing, commands only, some pieces, all, written."""
    b = await Bench(dut, cfg_tprog=900).start()
    pg = [page_of(1, 0, 5), page_of(1, 1, 5), page_of(6, 0, 10)]
    for page in pg:
        await b.pulse("look_go", look_page=page)
        for beat, n in ((0, 1), (7, 9), (17, 3), (40, 24)):
            await b.begin([b.cmd(b.rng.randrange(4), 1, page, beat, n - 1, hold=b.rng.choice((0, 0, 9, 60)))])
            for _ in range(6):
                await b.pulse("look_go", look_page=page)
                await b.cycles(b.rng.randrange(1, 60))
        await b.begin([b.cmd(1, 1, page, 1, 5), b.cmd(2, 1, page, 16, 0), b.cmd(3, 1, page, 20, 19)])
        for _ in range(60):
            await b.pulse("look_go", look_page=page)
            await b.cycles(b.rng.randrange(1, 70))
        await b.end()
        for _ in range(5):
            await b.pulse("look_go", look_page=page)
            await b.cycles(500)
    c = await b.check()
    assert c.stat["good"] == b.n and c.stat["page forwarded"] > 60 and c.stat["page sensed"] >= 9, c.stat
    assert c.stat["beats missing"] > 500 and c.stat["beats forwarded"] > 2000


@cocotb.test()
async def look_often(dut):
    """Two reads of every page buffer while pages are collected and loaded: the loader goes first, nothing is lost."""
    b = await Bench(dut, cfg_pw_pm=300, cfg_fstall_pm=300, cfg_wstall_pm=700, cfg_tprog=400, cfg_ters=200).start()
    for k in range(3):
        await b.play([x for pg in range(4) for pl in range(NP) for x in b.whole(page_of(k, pg, pl), port=pl % 4, id=pl, dly=20)])
    c = await b.check()
    assert c.stat["good"] == b.n and c.stat["page forwarded"] > 80 and c.stat["page sensed"] > 15, c.stat


# ---------------------------------------------------------------------------- planes
@cocotb.test()
async def busy_planes(dut):
    """The read path keeps planes for a while: the write path waits for them, and serves others first."""
    b = await Bench(dut, cfg_occ_pm=30, cfg_occ_len=3000, cfg_pw_pm=20, cfg_nstall_pm=300).start()
    for k in range(2):
        await b.play([x for pg in range(4) for pl in range(NP) for x in b.whole(page_of(k, pg, pl), port=pl % 4, id=pl)])
    c = await b.check()
    assert c.stat["good"] == b.n
    dut._log.info("cycles on top of a program: at most %s", c.worst)


@cocotb.test()
async def turns(dut):
    """A read that waits when a plane is given back has its turn before the plane is taken again, however late that is (a channel
    that is throttled). One that never has its turn does not keep the writes away for ever, and only those of its own plane."""
    b = await Bench(dut, cfg_pend_pm=8, cfg_turn=2500, cfg_occ_len=300, cfg_tprog=1000).start()
    for k in (0, 3):
        await b.play([x for pg in range(k, k + 3) for pl in range(NP) for x in b.whole(page_of(0, pg, pl), port=pl % 4, id=pl)])
    await b.rest()
    await b.pulse("pend_go", pend_plane=5, cfg_turn=10**7)
    t = int(dut.now.value)
    x = b.whole(page_of(0, 7, 5), port=1)
    await b.begin([y for pg in (6, 7) for pl in range(NP) if (pg, pl) != (7, 5) for y in b.whole(page_of(0, pg, pl), port=pl % 4, id=pl)])
    await b.begin(x)
    await b.answers(n=b.n - 1)
    t1 = int(dut.now.value)
    await b.end()
    await b.set(cfg_turn=10)
    c = await b.check()
    assert c.stat["good"] == b.n and sum(w > 200 for w in c.turns) > 20, c.turns
    assert t1 < t + 20000 and t + (3 << 16) < codes_at(c, x)[0] < t + (4 << 16) + 5000, (t, t1, codes_at(c, x))


@cocotb.test()
async def stuck_planes(dut):
    """Planes that do not come free for a long time are given up and tried again; all others are served in the meantime."""
    b = await Bench(dut, cfg_occ_pm=1000, cfg_occ_len=20000).start()
    await b.cycles(300)
    await b.set(cfg_occ_pm=0)
    await b.play([x for pl in range(NP) for x in b.whole(page_of(0, 0, pl), port=pl % 4, id=pl)])
    c = await b.check()
    assert c.stat["good"] == NP and c.stat["plane given up"] > 0


@cocotb.test()
async def limits(dut):
    """At most cfg_max_prog planes program and cfg_max_erase planes erase at a time; 0 counts as 1."""
    b = await Bench(dut).start()
    for k, (np_, ne) in enumerate(((3, 2), (0, 0), (1, NP), (NP, 1))):
        await b.set(cfg_max_prog=np_, cfg_max_erase=ne)
        await b.play([x for pg in range(2) for pl in range(NP // 2) for x in b.whole(page_of(k, pg, pl), port=pl % 4, id=pl)])
        await b.rest()
        t = int(dut.now.value)
        b.marks = getattr(b, "marks", []) + [(t, max(np_, 1), max(ne, 1))]
    c = await b.check()
    assert c.stat["good"] == b.n
    ev, begin = [], 0
    for r in c.log.rows:
        if r[0] == "P":
            ev.append((r[1], r[3], 1))
            op = {**(op if ev[1:] else {}), r[2]: r[3]}
        if r[0] == "E" and r[2] in op:
            ev.append((r[1], op[r[2]], -1))
    for t, np_, ne in b.marks:
        n, top = {1: 0, 2: 0}, {1: 0, 2: 0}
        for x, k, d in ev:
            if begin < x <= t:
                n[k] += d
                top[k] = max(top[k], n[k])
        assert top[1] <= np_ and top[2] <= ne, (top, np_, ne)
        assert begin or (top[1], top[2]) == (np_, ne), f"never more than {top}"
        begin = t


@cocotb.test()
async def limits_moving(dut):
    """The limits change under full traffic, as with heat control: 2,000 cycles later no more planes work than allowed."""
    b = await Bench(dut, cfg_tprog=500, cfg_ters=700).start()
    where = [page_of(k, pg, pl) for k in range(4) for pg in range(min(NPG, 8)) for pl in range(NP)]
    most = min(56, NU - 8)                                                      # so many pages are open
    await b.begin([x for i, p in enumerate(where) for x in b.whole(p, port=i % 4, id=i % NP, dly=min(0, most - 1 - i))])
    spans = []
    while int(dut.n_b.value) < b.n:
        n = {1: b.rng.choice((1, 2, 3, 5, 8, NP)), 2: b.rng.choice((1, 2, 3, NP))}
        await b.set(cfg_max_prog=n[1], cfg_max_erase=n[2])
        t = int(dut.now.value)
        await b.cycles(2000 + b.rng.randrange(6000))
        spans.append((t + 2000, int(dut.now.value), n))
    c = await b.check()
    assert c.stat["good"] == b.n
    ev, op = [], {}
    for r in c.log.rows:
        if r[0] == "P":
            op[r[2]] = r[3]
            ev.append((r[1], r[3], 1))
        elif r[0] == "E" and r[2] in op:
            ev.append((r[1], op.pop(r[2]), -1))
    full = 0
    for a, z, lim in spans:
        n, top = {1: 0, 2: 0}, {1: 0, 2: 0}
        for t, k, d in ev:
            if t > a:
                top[k] = max(top[k], n[k])
            if t > z:
                break
            n[k] += d
        assert top[1] <= lim[1] and top[2] <= lim[2], f"cycles {a} to {z}: {top} planes at a time, allowed {lim}"
        full += top[1] == lim[1]
    assert full >= 3, f"the limit was reached in {full} of {len(spans)} spans"


@cocotb.test()
async def jobs(dut):
    """Erases for hbf_blk and planes lent to hbf_boot in between; an erase of a job that fails is only reported."""
    b = await Bench(dut, cfg_er_pm=4, cfg_lend_pm=30, cfg_ters=900, cfg_tprog=700).start()
    for k in range(3):
        await b.play([x for pg in range(3) for pl in range(NP) for x in b.whole(page_of(k, pg, pl), port=pl % 4, id=pl)], limit_us=1000)
    await b.set(cfg_pfail_pm=300)
    await b.cycles(20000)
    await b.set(cfg_pfail_pm=0)
    c = await b.check()
    done = [r for r in c.log.rows if r[0] == "j"]
    assert c.stat["good"] == b.n and len(done) == sum(r[0] == "J" for r in c.log.rows) > 30, c.stat
    assert sum(r[3] for r in done) > 3 and not any(r[0] == "H" for r in c.log.rows)
    assert c.stat["plane lent"] > 10


@cocotb.test()
async def lend_busy(dut):
    """hbf_boot wants a plane that erases, and one that the read path does not give: all other planes go on in the meantime."""
    b = await Bench(dut, cfg_tprog=500, cfg_ters=300).start()
    await b.play([x for pl in range(NP) for x in b.whole(page_of(1, 0, pl), port=pl % 4, id=pl)])
    # plane 3 erases for 30 us
    await b.set(cfg_ters=30000)
    a = b.whole(page_of(2, 0, 3), port=3)
    await b.begin(a)
    await b.cycles(2000)
    await b.set(cfg_ters=300)
    await b.pulse("lend_go", lend_plane=3)
    others = [x for pg in range(1, 4) for pl in range(NP) if pl != 3 for x in b.whole(page_of(1, pg, pl), port=pl % 4, id=pl)]
    await b.begin(others)
    await b.answers(n=b.n - 1)
    t1 = int(dut.now.value)
    await b.end()
    await b.rest()
    # the read path keeps plane 5; a page for it waits there already, then hbf_boot wants it, too
    await b.pulse("occ_go", occ_plane=5, cfg_occ_len=30000)
    t2 = int(dut.now.value)
    x = b.whole(page_of(1, 4, 5), port=1)
    await b.begin(x)
    await b.cycles(1000)
    await b.pulse("lend_go", lend_plane=5)
    more = [x for pg in range(4, 8) for pl in range(NP) if pl not in (3, 5) for x in b.whole(page_of(1, pg, pl), port=pl % 4, id=pl)]
    await b.begin(more)
    await b.answers(n=b.n - 1)
    t3 = int(dut.now.value)
    await b.end()
    c = await b.check()
    assert c.stat["good"] == b.n and c.stat["plane lent"] == 2 and c.stat["plane given up"] > 0
    assert t1 < 25000 < codes_at(c, a)[0], (t1, codes_at(c, a))
    assert t3 < t2 + 25000 and codes_at(c, x)[0] > t2 + 30000, (t2, t3, codes_at(c, x))


# ---------------------------------------------------------------------------- the channel changes its mind
@cocotb.test()
async def severe(dut):
    """Severe throttling: 0x9/1 for everything that has not been opened, complete or not; beats are still taken."""
    b = await Bench(dut, cfg_tprog=3000, cfg_ters=2000).start()
    for wait in (150, 900, 4200):
        a = [x for pg in range(3) for pl in range(NP) for x in b.whole(page_of(1, pg, pl), port=pl % 4, id=pl, hold=0 if pl % 3 else 1500)]
        await b.begin(a)
        await b.cycles(wait)
        await b.set(cfg_severe=1)
        t = int(dut.now.value)
        x = [b.cmd(p, 3, page_of(2, 0, p), 0, 63) for p in range(4)]
        await b.begin(x)
        await b.end()
        await b.rest()
        await b.set(cfg_severe=0)
    y = b.whole(page_of(5, 0, 3))
    await b.play(y)
    c = await b.check()
    assert c.stat["0x9/1"] > 20 and c.stat["good"] > 12 and codes(c, y) == [OK] and codes(c, x) == [HEAT] * 4


@cocotb.test()
async def stopped(dut):
    """The channel stops: complete pages are still written, the others and all new commands get 0xD/3. Then wr_idle."""
    b = await Bench(dut, cfg_tprog=800, cfg_ters=500).start()
    for wait in (100, 700, 2500):
        full = [x for pg in range(3) for pl in range(NP // 2) for x in b.whole(page_of(1, pg, pl), port=pl % 4, id=pl)]
        part = [b.cmd(pl % 4, 99, page_of(1, 0, pl), 0, 40) for pl in range(NP // 2, NP)]
        await b.begin(full + part)
        await b.cycles(wait)
        await b.set(stop=1)
        x = [b.cmd(p, 3, page_of(2, 0, p), 0, 63) for p in range(4)]
        await b.begin(x)
        await b.end()
        await b.rest()
        await b.set(stop=0)
    c = await b.check()
    assert c.stat["0xD/3"] > 24 and c.stat["good"] > 24 and codes(c, x) == [STOP] * 4 and codes(c, part) == [STOP] * len(part)


@cocotb.test()
async def flushed(dut):
    """hbf_route makes beats up: no page with one of them may be written, and everything comes to an end by itself."""
    b = await Bench(dut, cfg_tprog=800, cfg_ters=500).start()
    for wait in range(40, 900, 97):
        a = [x for pl in range(NP) for x in b.whole(page_of(wait % NBK, 0, pl), port=pl % 4, id=pl, hold=b.rng.choice((0, 0, 300)))]
        a += [b.cmd(pl % 4, 99, page_of((wait + 1) % NBK, 0, pl), 0, 40) for pl in range(4)]
        await b.begin(a)
        await b.cycles(wait)
        await b.set(flush=1)
        await b.end()
        await b.rest()
        await b.set(flush=0)
    c = await b.check()
    assert c.stat["0xD/3"] > 50 and c.stat["good"] > 20


@cocotb.test()
async def taken_away(dut):
    """hbf_blk takes blocks away (ADMIN commands): waiting pages get 0x6/1, a page 0 behind it starts the block again."""
    b = await Bench(dut, cfg_tprog=700, cfg_ters=400, cfg_t_collect=2).start()
    for i in range(20 * LONG):
        blk, pl = i % NBK, 3 * i % NP
        await b.play(b.whole(page_of(blk, 0, pl), port=0) + [])
        a = [b.cmd(1, 4, page_of(blk, pg, pl), 0, 63 if pg != 1 else 62) for pg in range(1, 4)]
        a += [b.cmd(1, 4, page_of(blk, 0, pl), 0, 60)] if i % 3 == 0 else []
        await b.begin(a)
        await b.cycles(b.rng.randrange(1, 400))
        await b.pulse("ib_go", ib_which=blk << PL_LG | pl)
        await b.end()
    c = await b.check()
    assert c.stat["0x6/1"] >= 60 * LONG and c.stat["good"] == 20 * LONG and c.stat["0x5"] < 5 * LONG        # page 0 after it


@cocotb.test()
async def given_up(dut):
    """A read has made hbf_blk give a block up in the middle of a program: 0x1 for that page and all behind it."""
    b = await Bench(dut).start()
    a = [b.cmd(1, 4, page_of(2, pg, 6), 0, 63) for pg in range(4)]
    await b.begin(a)
    await b.answers(n=1)
    await b.cycles(300)
    await b.set(cfg_lost_pm=1000)
    await b.end()
    await b.set(cfg_lost_pm=0)
    z = b.whole(page_of(2, 0, 6))
    await b.play(z)
    c = await b.check()
    assert codes(c, a) == [OK, ADDR, ADDR, ADDR] and codes(c, z) == [ADDR]


@cocotb.test()
async def reset(dut):
    """A reset at any moment, then it works as if nothing had been. The core dies are off as well."""
    b = await Bench(dut, cfg_tprog=300, cfg_ters=200).start()
    for i in range(6):
        await b.begin([x for pg in range(2) for pl in range(NP) for x in b.cut(page_of(1, pg, pl), 5)])
        await b.cycles(b.rng.randrange(20, 1500))
        await b.reset()
        await b.play([x for pg in range(2) for pl in range(4) for x in b.whole(page_of(1, pg, pl), port=0)])
    c = await b.check()
    assert c.stat["good"] == 8


@cocotb.test()
async def warm_reset(dut):
    """A reset while every place holds 8 beats of a page. The memories keep them; a read of a page that takes such a place gets the
    beat that has come in for it, and nothing of the time before."""
    b = await Bench(dut).start()
    for turn in range(3):
        await b.begin([b.cmd(i % 4, i, page_of(i // NP, 0, i % NP), 0, 7) for i in range(NU)])
        await b.answers(n=0)
        await b.until(lambda: int(dut.n_aw.value) == b.n)
        await b.cycles(900)
        await b.reset()
        new = [page_of(NBK - 1 - i // NP, 0, i % NP) for i in range(NU)]
        at = [b.rng.choice((0, 0, b.rng.randrange(64))) for _ in new]
        await b.begin([b.cmd(i % 4, i, p, k, 0) for i, (p, k) in enumerate(zip(new, at))])
        await b.until(lambda: int(dut.n_aw.value) == b.n)
        await b.cycles(400)
        for p in new:
            await b.pulse("look_go", look_page=p)
            await b.cycles(150)                 # hbf_wr_fw takes 130 cycles for a page here, two buffers of a plane may wait for it
        await b.play([b.cmd(i % 4, i, p, a, n - 1) for i, (p, k) in enumerate(zip(new, at)) for a, n in ((0, k), (k + 1, 63 - k)) if n])
    c = await b.check()
    assert c.stat["page forwarded"] == NU == c.stat["beats forwarded"] and c.stat["beats missing"] == 63 * NU and c.stat["good"] == b.n


# ---------------------------------------------------------------------------- everything at once
def traffic(b, n, blocks, wrong=0.12, ids=20):
    """n pages in sequences that mostly make sense: next page of a block, sometimes page 0 again, a gap, a repetition, a hole."""
    r, out, at = b.rng, [], {}
    for _ in range(n):
        blk = r.choice(blocks)
        pg = at.get(blk, 0)
        x = r.random()
        if x < wrong / 2 or pg >= NPG:
            pg = 0
        elif x < wrong * 0.8:
            pg = r.randrange(NPG)
        at[blk] = pg + 1 if x < wrong / 2 or x >= wrong * 0.8 or r.random() < 0.3 else 0        # mostly begins again after a mistake
        page = page_of(blk[0], pg, blk[1])
        hold = lambda: r.choice((0, 0, 0, 0, 30, 400, 2500)) if r.random() < 0.3 else 0
        k = r.choice((1, 1, 1, 2, 3, 5)) if r.random() < 0.95 else 64
        p = hash(blk) % 4 if r.random() < 0.9 else r.randrange(4)               # pages of a block mostly over one port, in order
        part = b.cut(page, k, ports=[p] if r.random() < 0.7 else None, ids=ids, dly=r.choice((0, 0, 0, 20, 200))) if k > 1 else \
            [b.cmd(p, r.randrange(ids), page, 0, 63, dly=r.choice((0, 0, 30, 100, 300)))]
        part = [x[:7] + (hold(),) for x in part]
        y = r.random()
        if y < wrong / 3 and len(part) > 1:
            part.pop()                                                          # never complete
            at[blk] = r.choice((0, pg + 1))
        elif y < wrong / 2:
            part.append(b.cmd(r.randrange(4), r.randrange(ids), page, r.randrange(64), 0))      # a piece too much
        elif y < wrong * 2 / 3:
            part.append(b.cmd(r.randrange(4), r.randrange(ids), page, 60, r.choice((3, 4, 9)), user=r.choice((0, 4, 2, 8)), low=r.choice((0, 1, 32))))
        out += part
    return out


async def storm(dut, n=700, blocks=40, wrong=0.12, **cfg):
    b = await Bench(dut, **{**dict(cfg_t_collect=4, cfg_tprog=500, cfg_ters=700, cfg_tr=200), **cfg}).start()
    r = b.rng
    where = [(r.randrange(NBK), r.randrange(NP)) for _ in range(blocks)]
    for _ in range(LONG):
        await b.play(traffic(b, n, where, wrong), limit_us=4000)
    c = await b.check()
    return c


@cocotb.test()
async def storm_plain(dut):
    """Random pages, with mistakes of the host."""
    c = await storm(dut)
    assert c.stat["good"] > 300


@cocotb.test()
async def storm_few_blocks(dut):
    """The same on six blocks: long rows of pages, rewrites that meet older pages."""
    c = await storm(dut, blocks=6, n=500)
    assert c.stat["good"] > 100 and c.stat["0x6/1"] > 50 and c.stat["0x2"] > 5


@cocotb.test()
async def storm_reads(dut):
    """With reads of the pages that are being written, on planes that both want, and slow core dies."""
    c = await storm(dut, blocks=24, cfg_pw_pm=60, cfg_occ_pm=10, cfg_occ_len=600, cfg_pend_pm=5, cfg_turn=400, cfg_fstall_pm=200, cfg_nstall_pm=200, cfg_wstall_pm=200,
                    cfg_bstall_pm=600)
    assert c.stat["page forwarded"] > 100 and c.stat["page sensed"] > 50


@cocotb.test()
async def storm_faults(dut):
    """With programs and erases that fail, blocks that are given up or taken away, jobs, planes that are lent, few places."""
    c = await storm(dut, blocks=30, cfg_pfail_pm=30, cfg_later_pm=60, cfg_lost_pm=25, cfg_er_pm=2, cfg_ib_pm=150, cfg_lend_pm=10, cfg_pw_pm=20,
                    cfg_occ_pm=4, cfg_occ_len=900, cfg_westall_pm=900, cfg_max_units=20, cfg_max_prog=6, cfg_max_erase=3, cfg_lat=40,
                    cfg_bstall_pm=300)
    assert c.stat["0x7"] > 0 and c.stat["0x6/2"] > 0 and c.stat["0x1"] > 0


@cocotb.test()
async def storm_worn(dut):
    """Core dies at the end of their life: planes run out of blocks while the pages of these blocks are read."""
    c = await storm(dut, blocks=24, cfg_pfail_pm=200, cfg_pw_pm=80, cfg_tr=60)
    assert c.stat["0x8/1"] > 0 and c.stat["read from a buffer"] > 50


@cocotb.test()
async def storm_settings(dut):
    """Every setting changes at any moment."""
    b = await Bench(dut, cfg_t_collect=6, cfg_tprog=500, cfg_ters=700, cfg_pw_pm=30).start()
    r = b.rng
    where = [(r.randrange(NBK), r.randrange(NP)) for _ in range(40)]
    await b.begin(traffic(b, 700 * LONG, where))
    while int(dut.n_b.value) < b.n:
        await b.cycles(max(1, r.choice((1, 10, r.randrange(3000)))))
        what, among = r.choice((("cfg_t_collect", (0, 2, 4, 6, 30)), ("cfg_max_units", (0, 1, 5, 20, NU, NU, 255)),
                                ("cfg_max_prog", (0, 1, 2, 5, NP)), ("cfg_max_erase", (0, 1, 2, NP))))
        await b.set(**{what: r.choice(among)})
    await b.end()
    c = await b.check()
    assert c.stat["0x4"] > 10 and c.stat["0x5"] > 10 and c.stat["good"] > 100


@cocotb.test()
async def storm_heat(dut):
    """Severe throttling, stops and flushes at random moments."""
    b = await Bench(dut, cfg_t_collect=6, cfg_tprog=500, cfg_ters=700, cfg_pw_pm=30).start()
    r = b.rng
    where = [(r.randrange(NBK), r.randrange(NP)) for _ in range(30)]
    await b.begin(traffic(b, 700 * LONG, where))
    while int(dut.n_b.value) < b.n:
        await b.cycles(r.randrange(200, 4000))
        what = r.choice(("cfg_severe", "stop", "flush"))
        await b.set(**{what: 1})
        await b.cycles(r.choice((1, 3, 50, 900)))
        await b.set(**{what: 0})
    await b.end()
    c = await b.check()
    assert c.stat["0x9/1"] > 10 and c.stat["0xD/3"] > 10 and c.stat["good"] > 100
