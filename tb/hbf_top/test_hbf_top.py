"""One complete channel with its core dies: every function that needs more than one of the blocks."""
import os

import cocotb

import ref_top as ref
from host import BLK_LG, HOST_PAGES, LB_W, NB, NP, PAGES, PL_LG, SPARES, STAGES, Host, Read
from ref_top import ADDR, BUSY, CECC, ERASED, FIELD, OK, PENDW, RETIRED, RETRY, SEVERE, UECC

EASY = os.environ.get("WR") == "easy"                           # the simple write path: one program at a time, few codes


def page_of(block, n, plane):
    """block of the plane, page of the block, plane"""
    return block << PL_LG + BLK_LG | n << PL_LG | plane


def rows(block, planes=range(NP), pages=range(PAGES)):
    """All pages of one block on some planes, in the order in which a host writes them."""
    return [page_of(block, n, p) for n in pages for p in planes]


@cocotb.test()
async def first_start(dut):
    """A new device: it starts by itself, everything is blank and is answered without a sense; then the first data."""
    h = await Host(dut).power_up()
    assert await h.rd("BUCSTS") == 1, "ready"
    assert await h.rd("STAT") >> 10 & 7 == 1, "a new device"
    h.closed.append([0, ref.FAR, BUSY])                         # EN = 0
    await h.play(h.spread([page_of(b, 3, p) for b in range(NB) for p in range(0, NP, 5)]))
    h.opened()
    await h.enable()
    n = int(dut.senses.value)
    pages = [h.rng.randrange(HOST_PAGES) for _ in range(60)]
    await h.play(h.spread(pages, style="any"))
    st = await h.check()
    assert st[BUSY] and st[ERASED], st
    assert int(dut.senses.value) == n, "a blank page was read from the array"
    w = [c for page in rows(1, range(0, NP, 3)) for c in h.unit(page, port=page % 4)]
    await h.play(writes=w)
    await h.play(h.spread(rows(1, range(0, NP, 3)), style="any"))
    st = await h.check()
    assert st[OK] > 1000 and not st[PENDW], st


@cocotb.test()
async def stop_and_start(dut):
    """Orderly stop, power off, start again: all data are there. Then without a stop: none of them may appear."""
    h = await Host(dut).power_up()
    await h.enable()
    some = rows(0, (1, 6, NP - 1)) + rows(2, (0, 6, 9), range(PAGES // 2))
    await h.play(writes=[c for page in some for c in h.unit(page, port=page % 4)])
    for k in range(2):
        await h.stop()
        assert await h.rd("BUCSTS") >> 2 == 2
        await h.power_off()
        await h.power_on()
        assert await h.rd("STAT") >> 10 & 7 == 3, "tables and data kept"
        await h.enable()
        h.opened()
        await h.play(h.spread(some * 2, style="any"))
        await h.check()
        # a block that was not finished goes on where it was
        n = PAGES // 2 + k
        await h.play(writes=[c for p in (0, 6, 9) for c in h.unit(page_of(2, n, p), port=1)])
        some += [page_of(2, n, p) for p in (0, 6, 9)]
    await h.play(h.spread(some, style="any"))
    st = await h.check()
    assert not st[ERASED] and not st[UECC], st
    t = h.now()
    await h.power_off()
    await h.power_on()
    assert await h.rd("STAT") >> 10 & 7 == 2, "tables loaded, data lost"
    await h.enable()
    h.mem.lost(t, h.now())
    await h.play(h.spread(some, style="any"))
    st = await h.check()
    assert st[ERASED], st
    # and the channel can be used again
    again = rows(0, (1, 6)) + rows(2, (0, 6), range(3))
    await h.play(writes=[c for page in again for c in h.unit(page, port=page % 4)])
    await h.play(h.spread(again, style="any"))
    await h.check()


@cocotb.test()
async def weights(dut):
    """The whole channel written through all four ports, in commands of every form, and read back."""
    h = await Host(dut, cfg_tr=200).power_up()
    await h.enable()
    for block, style in enumerate(("burst", "single", "mixed", "shuffled")):
        block %= NB
        w = [c for page in rows(block) for c in h.unit(page, port=(page & 3), style=style)]
        await h.play(writes=w)
        await h.play(h.spread(rows(block), style=("burst", "single", "any")[block % 3]))
        await h.check()
    everything = [page for b in range(NB) for page in rows(b)]
    h.rng.shuffle(everything)
    await h.play(h.spread(everything, style="any"))
    st = await h.check()
    assert set(k for k in st if isinstance(k, int)) == {OK}, st


async def fill(h, pages, style="burst", expect=None, check=True):
    """Write whole pages, port = page number, and wait for the answers."""
    await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3, style=style)])
    if check:
        await h.check(expect=expect)


@cocotb.test()
async def read_codes(dut):
    """The status of table 12 with its additional information, as the host of a whole channel sees it."""
    h = await Host(dut, cfg_tr=200).power_up()
    await h.enable()
    planes = range(0, NP, 3)
    await fill(h, rows(0, planes) + rows(1, planes))

    def adr(b, n, p, k=0):
        return page_of(b, n, p) << 12 | k << 6
    # 0x1 behind the capacity; 0x3 fields that nobody knows, a burst over the end of a page, a type of command that does not exist
    top = HOST_PAGES << 12
    w  = [Read(p, 5, a, l, want=(ADDR, 0)) for p in range(4) for a, l in ((top, 63), (1 << 35, 0), (top + 0x40, 7))]
    w += [Read(p, 6, adr(0, 1, 0), 0, user=u, want=(FIELD, 0)) for p in range(4) for u in (1 << 3, 8 << 2, 15 << 2, 4 << 6, 1, 3)]
    w += [Read(p, 7, adr(0, 1, 0, 60), 4, want=(FIELD, 0)) for p in range(4)]
    await h.play(w)
    await h.check()
    # 0x5: many wrong cells but correctable; info 2 health, info 1 read more often than the limit. The data are valid
    await h.wr("RDCFG", 0x130)                                  # one wrong cell is reason enough
    await h.wr("RDLIM", 3)
    await h.set(cfg_rber=int(2e-3 * 2**32))
    h.soft = (CECC,)
    for _ in range(3):
        await h.play(h.spread([page_of(0, n, p) for n in range(4) for p in planes]))
    await h.check()
    assert h.infos[CECC, 1] and h.infos[CECC, 2], h.infos
    # over the limit, and not a single wrong cell: also 0x5 info 1, it asks for a refresh of this block
    await h.set(cfg_rber=0)
    await h.wr("RDCFG", 0x730)
    h.infos.clear()
    await h.play(h.spread([page_of(0, 5, 0)]))
    await h.check()
    assert set(h.infos) == {(CECC, 1)}, h.infos
    await h.wr("RDLIM", 500_000)
    h.soft = ()
    # 0x6: the host repeats with the stage that it is told
    await h.wr("RDCFG", 0x731)
    await h.back(5, h.phys[1, 0], 2, 0, data=2)                 # a page that can be read at level 2 only
    for stage, want in ((0, (RETRY, 1)), (1, (RETRY, 2)), (2, None)):
        await h.play([Read(1, 9, adr(1, 2, 0), 63, user=stage << 6, want=want)])
        await h.check()
    await h.wr("RDCFG", 0x730)                                  # now the base die repeats by itself
    await h.play([Read(2, 9, adr(1, 2, 0), 63)])
    await h.check()
    # 0x4: lost. info 2: the block is not old, info 1: it was read more often than the limit
    await h.back(4, h.phys[1, 3], 4, 3, data=1)
    await h.play([Read(3, 9, adr(1, 4, 3), 63, want=(UECC, 2))])
    await h.check()
    await h.wr("RDLIM", 1)
    h.soft = (CECC,)
    await h.play([Read(3, 9, adr(1, k, 3), 0) for k in range(3)])
    await h.play([Read(3, 9, adr(1, 4, 3), 63, want=(UECC, 1))])
    await h.check()


@cocotb.test(skip=EASY)
async def write_codes(dut):
    """The status of table 13 with its additional information."""
    h = await Host(dut).power_up()
    await h.enable()
    await fill(h, rows(0, (0, 1), range(4)))
    # 0x1 behind the capacity, 0x3 fields and bursts that are not allowed, 0x2 a page that is there already, 0x6/1 a page too early
    w  = [c for p in range(4) for c in h.unit(HOST_PAGES + p, port=p, want=(1, 0))]
    w += [c for p in range(4) for u in (1 << 3, 1 << 6) for c in h.unit(page_of(1, 0, p), port=p, parts=[(3, 1)], user=u, want=(3, 0))]
    w += [c for p in range(4) for c in h.unit(page_of(1, 0, p), port=p, parts=[(60, 8)], want=(3, 0))]
    w += h.unit(page_of(0, 1, 0), port=2, want=(2, 0)) + h.unit(page_of(0, 5, 1), port=1, want=(6, 1))
    await h.play(writes=w)
    await h.check()
    # 0x2 a piece that is there already; the page itself is not harmed
    one = h.unit(page_of(0, 4, 0), port=0, style="single")
    two = h.unit(page_of(0, 4, 0), port=0, parts=[(7, 1)], want=(2, 0))
    await h.play(writes=one[:20] + two + one[20:])
    await h.check()
    # 0x5 not complete in time
    await h.wr("TMR0", 5 << 8 | 1)                              # 5 us
    await h.play(writes=h.unit(page_of(0, 5, 0), port=3, parts=[(0, 32), (40, 8)], want=(5, 0)))
    st = await h.check()
    assert st["write", 5] == 1
    await fill(h, [page_of(0, 5, 0)])                           # and once more, complete
    await h.wr("TMR0", 1000 << 8 | 1)
    # 0x4 more pages than allowed at the same time
    await h.wr("WRCFG", 0x108002)
    half = [h.unit(page_of(2, 0, p), port=0, style="single") for p in range(3)]
    for c in half[2]:
        c.unit.want = (4, 0)
    await h.play(writes=half[0][:9] + half[1][:9] + half[2][:1] + half[0][9:] + half[1][9:])
    half[2][0].unit.cmds = half[2][:1]
    await h.check()
    await h.wr("WRCFG", 0x108040)
    # 0x7 a program fails, 0x6/2 for all that follows, page 0 starts again somewhere else
    await fill(h, rows(3, (5,), range(3)))
    await h.back(3, h.phys[3, 5], 0, 5, data=1)
    w  = h.unit(page_of(3, 3, 5), port=1, want=(7, 0))
    w += h.unit(page_of(3, 4, 5), port=1, want=(6, 2)) + h.unit(page_of(3, 5, 5), port=1, want=(6, 2))
    await h.play(writes=w)
    await h.check()
    await h.play(h.spread(rows(3, (5,)), style="any"))
    await h.check()
    await fill(h, rows(3, (5,)))
    await h.play(h.spread(rows(3, (5,)) + rows(0, (0, 1)) + rows(2, (0, 1, 2)), style="any"))
    await h.check()


@cocotb.test()
async def refresh(dut):
    """Blocks are written again with the data they hold while the host reads them. With KEEP nobody notices: every read
    gets the data, but for the page that is just being written; without KEEP a part of the block is blank for a while."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=800, cfg_ters=2000).power_up()
    await h.enable()
    planes = range(0, NP, 4 if EASY else 1)
    pages = rows(1, planes)
    await fill(h, pages)
    await h.play(h.spread(pages))
    await h.check()
    for keep in (1, 0):
        await h.wr("BLKCFG", 0x20 | keep)
        h.mem.keep = bool(keep)
        h.stat.clear()
        # reads for as long as the writes take
        have = {page: h.mem.was[page][-1].what for page in pages}
        w = [c for page in pages for c in h.unit(page, port=page & 3, data=have[page])]
        await h.play(writes=w, wait=False)
        while int(h.d.busy_w.value):
            some = [h.rng.choice(pages) for _ in range(200)]
            await h.play(h.spread(some, style="any"), wait=False)
            await h.finished(writes=False)
        await h.finished()
        await h.play(h.spread(pages))
        st = await h.check()
        assert st[OK] > 5000 and (not st[ERASED] if keep else st[ERASED]), (keep, dict(st))


@cocotb.test()
async def no_spares_left(dut):
    """Every block of a plane fails from now on: the write path tries all that are left, then the capacity shrinks, and
    the host finds out in every way that the specification knows. After a new start it is still so."""
    h = await Host(dut).power_up()
    await h.enable()
    await fill(h, rows(1, (3, 4), range(3)))
    for b in range(NB + SPARES):
        await h.back(3, b, 0, 3, data=1)
    n = len(h.dies)
    await h.play(writes=h.unit(page_of(1, 0, 3), port=2, want=(8, 1)))
    st = await h.check()
    bad = [l for l in h.dies[n:] if l[0] == "E" and l[3] == "1"]
    assert len(bad) >= SPARES + 1, f"only {len(bad)} erases were tried"
    h.mem.gone((1 << PL_LG) | 3, h.now())
    await h.play(h.spread(rows(1, (3, 4)), style="any"))
    await h.play(writes=h.unit(page_of(1, 0, 3), port=0, want=(1, 0)) + h.unit(page_of(1, 1, 3), port=0, want=(1, 0)))
    st = await h.check()
    assert st[ADDR] and st[OK], st
    assert await h.rd("REDCAP") & 1

    async def bitmap():
        got = await h.admin_r(0x0A, len=1)
        assert got[0][0] == 0, got
        return got[0][2] | got[1][2] << 512
    want = 1 << (1 << PL_LG | 3)
    assert await bitmap() == want, f"{await bitmap():x}"
    assert await h.rd("BLOCKS") & 0xFFFF == 1
    await h.stop()
    await h.power_off()
    await h.power_on()
    await h.enable()
    h.opened()
    assert await bitmap() == want
    await h.play(h.spread(rows(1, (3, 4)), style="any"))
    await h.check()


@cocotb.test()
async def failures(dut):
    """Programs fail at random. The host does what 11.5.2.7 asks for: it starts the block again with page 0. In the end
    everything that was answered with 0x0 is there."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600, cfg_ters=1500, cfg_pfail_pm=12).power_up()
    await h.enable()
    rng = h.rng
    blocks = [(b, p) for b in range(NB) for p in range(0, NP, 4 if EASY else 1)]

    def lost(b, p):
        return h.mem.was[page_of(b, 0, p)][-1].what == "gone"

    def expect(u):
        block, n = h.mem.split(u.page)
        if h.mem.block[block].failed and n:
            return {(6, 2)}
        return {(0, 0), (7, 0)} if n else {(0, 0), (7, 0), (8, 1)}
    fails, n0 = 0, len(h.dies)
    for _ in range(12):
        units = []
        for b, p in rng.sample(blocks, min(len(blocks), 10)):
            x = h.mem.block[b << PL_LG | p]
            n = 0 if x.failed or x.next == PAGES else x.next
            if not lost(b, p):
                for k in range(n, min(PAGES, n + rng.randrange(1, 7))):
                    units.append(h.unit(page_of(b, k, p), port=p & 3, style=rng.choice(("burst", "mixed"))))
        await h.play(writes=[c for u in units for c in u])
        await h.check(expect=expect)
        for u in units:
            if (8, 1) in u[0].unit.status:
                h.mem.gone(h.mem.split(u[0].unit.page)[0], u[0].unit.end)
        some = [page_of(b, n, p) for b, p in rng.sample(blocks, 8) for n in rng.sample(range(PAGES), 6)]
        await h.play(h.spread(some, style="any"))
        st = await h.check()
        fails = sum(l[0] == "P" and l[3] == "1" for l in h.dies[n0:])
        assert st["write", 7] == fails, f"{fails} programs have failed, {st['write', 7]} pages were answered with 0x7"
    assert fails > 2, "nothing has failed"
    await h.play(h.spread([page_of(b, n, p) for b, p in blocks for n in range(PAGES)]))
    await h.check()


@cocotb.test()
async def lost_pages(dut):
    """Pages whose level has moved are read with other stages by the base die; pages that nobody can read any more get 0x4,
    and the block is made good by writing it again."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600, cfg_shift_pm=300, cfg_rber=int(3e-4 * 2**32)).power_up()
    await h.enable()
    planes = range(0, NP, 3)
    await fill(h, rows(0, planes))
    n = len(h.dies)
    await h.play(h.spread(rows(0, planes), style="any"))
    await h.check()
    assert any(l[0] == "S" and l[3] != "0" for l in h.dies[n:]), "no read-retry was needed"
    lost = [(h.rng.randrange(PAGES), p) for p in planes]
    for k, p in lost:
        await h.back(4, h.phys[0, p], k, p, data=1)
    await h.play([Read(p & 3, 1, page_of(0, k, p) << 12, 63, want=(UECC, 2)) for k, p in lost])
    others = [page_of(0, k, p) for p in planes for k in range(PAGES) if (k, p) not in lost]
    await h.play(h.spread(others, style="any"))
    await h.check()
    assert await h.rd("NERR") >= len(lost), "lost pages stand in the error log"
    await fill(h, rows(0, planes))
    await h.play(h.spread(rows(0, planes), style="any"))
    await h.check()


async def open_pages(h, old, todo, reads):
    """Traffic that is going to be cut: reads of old pages, writes of new ones."""
    rng = h.rng
    w = [c for page in todo for c in h.unit(page, port=page & 3, style=rng.choice(("burst", "single", "mixed")))]
    await h.play(h.spread([rng.choice(old) for _ in range(reads)], style="any"), w, wait=False)


async def go_on(h, old, todo):
    """After the cut: look, repeat what was not answered, write what is missing, look again."""
    await h.play(h.spread(h.rng.sample(old, 8) + todo, style="any"))
    await h.check()
    await h.recover()

    def missing(page):
        block, n = h.mem.split(page)
        return n >= h.mem.block[block].next
    await fill(h, [page for page in todo if missing(page)])
    await h.play(h.spread(h.rng.sample(old, 8) + todo, style="any"))
    await h.check()


@cocotb.test()
async def warm_resets(dut):
    """Resets at any moment while pages are written and read: what was answered is there, what was not is old or new,
    and the host can go on after it has sent the open pages once more (7.3)."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=1500, cfg_ters=2500).power_up()
    await h.enable()
    planes = range(0, NP, 3)
    old = rows(0, planes)
    await fill(h, old)
    for k in range(9):
        todo = [page_of(1 + k // 3 % (NB - 1), k % 3 * 4 + i, p) for i in range(4) for p in planes]
        await open_pages(h, old, todo, 400)
        await h.cycles(h.rng.randrange(1, 9000))
        if k % 3 == 2:                                          # the host asks for it over the register
            await h.wr("BUCR", 0x48424602)
            await h.until(h.d.rst_req, 1, 100_000, "BUCR does nothing")
        h.closed.append([h.now(), ref.FAR, BUSY])
        await h.reset(cycles=h.rng.randrange(2, 40))
        assert await h.rd("STAT") >> 10 & 7 == 4, "a start without loss of power"
        await h.play(h.spread(h.rng.sample(old, 8) + h.rng.sample(todo, 4)))
        await h.enable()
        h.opened()
        await go_on(h, old, todo)


@cocotb.test()
async def link_lost(dut):
    """The link goes down in the middle of traffic. The channel ends what is under way by itself, throws the answers
    away and is ready for the next commands without a reset."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=1000, cfg_ters=2000).power_up()
    await h.enable()
    rng = h.rng
    planes = range(0, NP, 3)
    old = rows(0, planes)
    await fill(h, old)
    for k in range(6):
        todo = [page_of(1 + k // 4, k % 4 * 3 + i, p) for i in range(3) for p in planes]
        await h.set(cfg_rstall_pm=rng.choice((0, 500, 1000)), cfg_bstall_pm=rng.choice((0, 500, 1000)))
        await open_pages(h, old, todo, 300)
        await h.cycles(rng.randrange(1, 6000))
        await h.set(flush=1)
        await h.cycles(rng.choice((1, 1, 30)))
        await h.set(flush=0, cfg_rstall_pm=0, cfg_bstall_pm=0)
        await h.until(h.d.flushing, 0, 100_000, "the channel does not get rid of the old commands")
        await go_on(h, old, todo)


@cocotb.test()
async def heat(dut):
    """Light throttling slows the reads down, severe throttling refuses flash commands with 0x9 while registers still
    answer, and shutdown ends in an orderly stop: afterwards all data are there."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600).power_up()
    await h.wr("THPER", 64)                                     # much faster steps than in the real device
    await h.wr("THCFG", 16 << 16 | 255 << 8 | 210)
    await h.wr("THGAP", 200 << 16 | 21)
    await h.enable()
    pages = rows(0, range(0, NP, 2))
    await fill(h, pages)

    async def pace():
        t = h.now()
        await h.play(h.spread(pages))
        return (h.now() - t) / len(pages)
    cold = await pace()
    await h.set(tj=178)                                         # 89 C: above LTT, and it does not help to slow down
    await h.until(h.d.light, 1, 20_000, "no light throttling")
    await h.cycles(3000)
    warm = await pace()
    assert cold < 60 and 190 < warm < 230, f"{cold} cycles per page, {warm} with a gap of 200 between two senses"
    assert await h.rd("TMON") & 2 and await h.rd("BUCSTS") & 1
    await h.set(tj=158)
    await h.until(h.d.light, 0, 20_000, "light throttling does not end")
    await h.check()
    # severe
    await h.play(h.spread(pages * 4), wait=False)
    await h.cycles(300)
    h.closed.append([h.now(), ref.FAR, SEVERE])
    await h.set(tj=201)                                         # above 100 C
    await h.until(h.d.cattrip, 1, 20_000, "no CATTRIP")
    await h.finished()
    assert await h.rd("BUCSTS") & 1 == 0 and await h.rd("TMON") & 1, "not ready, CES"
    w = h.unit(page_of(1, 0, 1), port=1, want=(9, 1)) + h.unit(page_of(1, 0, 2), port=2, style="single", want=(9, 1))
    await h.play(h.spread(pages[:20], style="any"), w)
    assert int(h.d.run.value) == 1 and (await h.admin_r(0x20, 0x350, user=2 | 4))[0][0] == 0, "registers answer"
    await h.set(tj=165)
    await h.until(h.d.cattrip, 0, 20_000, "CATTRIP stays")
    h.opened()
    await h.set(tj=150)
    await h.until(h.d.light, 0, 20_000, "light throttling does not end")
    await h.play(h.spread(pages, style="any"))
    st = await h.check()
    assert st[SEVERE] and st["write", 9] == 2, st
    # shutdown while pages are written
    more = [page_of(1, n, p) for n in range(3) for p in range(0, NP, 5)]
    refused = {(9, 1), (13, 1), (13, 2), (13, 3), (6, 1)}
    await h.play(writes=[c for page in more for c in h.unit(page, port=page & 3, want={(0, 0)} | refused)], wait=False)
    await h.cycles(1500)
    await h.set(tj=212)
    h.closed += [[h.now(), ref.FAR, SEVERE], [h.now(), ref.FAR, BUSY]]
    await h.until(h.d.shutdown, 1, 20_000, "no shutdown")
    for _ in range(4000):
        if int(h.d.shst.value) == 2:
            break
        await h.cycles(500)
    assert int(h.d.shst.value) == 2, f"no orderly stop: idle {int(h.d.idles.value):07b}"
    await h.finished()
    await h.check()
    await h.power_off()
    await h.set(tj=60)
    await h.power_on()
    await h.enable()
    h.opened()
    assert await h.rd("STAT") >> 10 & 7 == 3
    await h.play(h.spread(pages + more, style="any"))
    await h.check()


@cocotb.test()
async def admin_beside_reads(dut):
    """Jobs, logs and registers while the host reads the other half of the channel: no read is harmed, zones that were
    erased or exchanged are blank and can be written again."""
    h = await Host(dut, cfg_tr=300, cfg_tprog=500, cfg_ters=1500).power_up()
    await h.enable(wls=2)                                       # Zone Remapping wants wear levelling by the host
    planes, zones = range(0, NP, 2), NB // 2                    # a zone: two blocks of every plane
    keep, gone = rows(0, planes) + rows(1, planes), rows(NB - 2, planes, range(3)) + rows(NB - 1, planes, range(5))
    await fill(h, keep + gone)

    async def beside(job):
        """A command over the write address channel while the read ports are busy."""
        await h.play(h.spread([h.rng.choice(keep) for _ in range(1500)]), wait=False)
        t = h.now()
        got = await h.admin_w(*job)
        assert int(h.d.busy_r.value), "the reads are over already"
        return t, got

    def blank(blocks, t):
        for b in blocks:
            for p in range(NP):
                h.mem.erased(b << PL_LG | p, t, h.now())
    t, got = await beside((0x03, 0b0110, 1 << zones - 1))       # Secure Erase of the last zone
    assert got == (0, 0), f"Secure Erase: {got}"
    for _ in range(2000):
        if await h.rd("JOB") >> 28 & 3 == 2:
            break
    assert await h.rd("JOB") >> 28 == 2, "all blocks are erased"
    blank(range(NB - 2, NB), t)
    await h.finished()
    await h.play(h.spread(gone + keep[:20]))
    await h.check()
    await fill(h, gone)
    # exchange the last zone with one that holds nothing
    if zones > 2:
        a, b = zones - 1, zones - 2
        t, got = await beside((0x08, 0, a | b << 32))
        assert got == (0, 0), f"Zone Remapping: {got}"
        blank([2 * a, 2 * a + 1, 2 * b, 2 * b + 1], t)
        await h.finished()
        await h.play(h.spread(gone + keep[:20]))
        await h.check()
        await fill(h, gone)
    # registers and logs between the reads of the same ports
    w = h.spread([h.rng.choice(keep) for _ in range(600)], style="any")
    for k in range(60):
        op, arg, n, u = h.rng.choice(((0x20, 0x350, 0, 6), (0x20, 0x00C, 0, 6), (0x04, 1, 1, 2), (0x04, 0, 0, 2), (0x0A, 0, 0, 2), (0x09, 0, 0, 2)))
        w.insert(h.rng.randrange(len(w)), Read(h.rng.randrange(4), 0x3FFF, arg << 8 | op, n, u))
    await h.play(w)
    await h.flushed()
    h.log.step()
    adm = [c for c in h.log.reads if c.user & 3 == 2]
    assert len(adm) == 60 and all(b[4] == 0 for c in adm for b in c.beats), [(hex(c.addr), c.beats[0][3:5]) for c in adm if c.beats[0][4]]
    assert all(int(c.beats[0][5], 16) >> 16 == 0x0D04 for c in adm if c.addr == 0x00C20), "BUCC"
    await h.play(h.spread(gone + keep, style="any"))
    await h.check()
