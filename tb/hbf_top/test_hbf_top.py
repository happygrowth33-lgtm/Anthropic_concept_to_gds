"""One complete channel with its core dies: every function that needs more than one of the blocks."""
import os
import random
from collections import Counter

import cocotb
from cocotb.triggers import RisingEdge

import ref_top as ref
from host import BLK_LG, BOOT_LIMIT, HOST_PAGES, LB_W, NB, NP, PAGES, PL_LG, SPARES, STAGES, Host, Read
from ref_top import ADDR, BUSY, CECC, DENY, ERASED, FIELD, OK, PENDW, RETRY, SEVERE, UECC, Write


def page_of(block, n, plane):
    """block of the plane, page of the block, plane"""
    return block << PL_LG + BLK_LG | n << PL_LG | plane


def rows(block, planes=range(NP), pages=range(PAGES)):
    """All pages of one block on some planes, in the order in which a host writes them."""
    return [page_of(block, n, p) for n in pages for p in planes]


@cocotb.test()
async def first_start(dut):
    """A new device: it starts by itself, everything is blank and is answered without a sense; then the first data."""
    h = await Host(dut).power_up(wait=False)

    async def refused(info):
        """Flash commands get 0x2 and 0xD with this information, and nothing of a write stays."""
        w = [c for p in range(4) for c in h.unit(page_of(0, 0, p), port=p, parts=[(0, 5 * p + 1)], want=(13, info))]
        await h.play([Read(p, p, page_of(b, 3, p) << 12, 7, want=(BUSY, info)) for b in range(NB) for p in range(4)], w)
        await h.check()
    await refused(2)                                            # the start is under way
    assert await h.rd("BUCSTS") == 0 and int(dut.run.value) == 0, "not ready yet"
    await h.ready()
    assert await h.rd("BUCSTS") == 1, "ready"
    assert await h.rd("STAT") >> 10 & 7 == 1, "a new device"
    await refused(1)                                            # EN = 0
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
        # pages are being programmed, and one that has not arrived completely: 0xD info 3
        late = [page_of(1, k, p) for p in (2, 5, 8)]
        w = [c for i, page in enumerate(late) for c in h.unit(page, port=i)]
        w += h.unit(page_of(1, 0, 11), port=3, parts=[(0, 20), (30, 3)], want=(13, 3))
        await h.play(writes=w, wait=False)
        for _ in range(400):
            if int(dut.n_aw.value) == len(w) and int(dut.busy_w.value):
                break
            await h.cycles(10)
        await h.cycles(300)                                     # their data are there, too
        some += late
        assert not await h.rd("STAT") >> 13 & 1, "the power may not go before the stop"
        await h.stop()
        assert await h.rd("BUCSTS") >> 2 == 2 and await h.rd("STAT") >> 13 & 1, "stopped, the power may go"
        await h.power_off()
        await h.power_on()
        assert await h.rd("STAT") >> 10 & 15 == 3, "tables and data kept, and the power may not go again before the next stop"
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
async def stop_taken_back(dut):
    """The host sets EN again before the stop has ended, which it should not do. The stop goes through to its end or has not begun at
    all: in both cases the channel goes on by itself, and nothing is lost that has been answered. A page of which some pieces were
    refused never becomes complete: the pieces that came after the new EN get 0x5."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=900, cfg_ters=1500).power_up()
    await h.enable()
    await h.wr("TMR0", 30 << 8 | 1)                             # 30 us
    planes = range(0, NP, 3)
    old = rows(0, planes)
    await fill(h, old)
    either = {(0, 0), (13, 1), (13, 2), (13, 3), (5, 0), (6, 1), (6, 2)}
    stops = 0
    for k in range(10):
        todo = [page_of(1 + k // 4 % (NB - 1), k % 4 * 4 + i, p) for i in range(4) for p in planes]
        w = [c for page in todo for c in h.unit(page, port=page & 3, style=h.rng.choice(("burst", "single", "mixed")), want=either)]
        await h.play(h.spread([h.rng.choice(old) for _ in range(200)], style="any"), w, wait=False)
        await h.cycles(h.rng.randrange(1, 6000))
        h.closed.append([h.now(), ref.FAR, BUSY])
        await h.enable(0)
        await h.cycles(h.rng.choice((1, 100, 1000, 8000)))
        stops += int(h.d.shst.value) != 0
        await h.enable()
        for _ in range(4000):
            if int(h.d.run.value) and int(h.d.shst.value) == 0:
                break
            await h.cycles(500)
        else:
            raise AssertionError(f"the channel does not go on: run {int(h.d.run.value)}, shst {int(h.d.shst.value)}")
        await h.finished()
        h.opened()
        await h.check()
        await complete(h, old, todo)
    st = h.stat
    dut._log.info(f"{stops} of 10 stops had begun; refused: {st['write', 13]} pages, {st[BUSY]} beats")
    assert stops > 2 and st["write", 13] and st[BUSY], (stops, dict(st))


@cocotb.test()
async def weights(dut):
    """The whole channel written through all four ports, in commands of every form, and read back."""
    h = await Host(dut, cfg_tr=200).power_up()
    await h.enable()
    for block in range(max(NB, 4)):
        style = ("burst", "single", "mixed", "shuffled")[block % 4]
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


@cocotb.test()
async def fewer_ports(dut):
    """Table 4: a host may have 1, 2 or 4 AXI ports. With one port, and with two, it reaches every block of every plane, and each port
    that it has gives 48 GB/s at least."""
    h = await Host(dut, cfg_tr=200).power_up()
    await h.enable()
    there = []
    for turn, ports in enumerate(((0,), (0, 1), (2,), (3, 1))):
        todo = [page for b in range(turn, NB, 4) for page in rows(b, pages=range(4))]
        await h.play(writes=[c for k, page in enumerate(todo) for c in h.unit(page, port=ports[k % len(ports)],
                                                                             style=h.rng.choice(("burst", "burst", "mixed", "single")))])
        await h.check()
        assert (await h.admin_r(0x20, 0x350, port=ports[-1], user=2 | 4))[0][0] == 0, "registers answer at each port"
        there += todo
        await h.play(h.spread(h.rng.sample(there, len(todo)), style="any", ports=ports))
        cmds = h.spread(there, ports=ports)
        await h.play(cmds)
        st = await h.check()
        assert set(k for k in st if isinstance(k, int)) == {OK}, st
        for p in ports:
            t = [b[0] for c in cmds if c.p == p for b in c.beats]
            rate = 64 * len(t) / (max(t) - min(t) + 1)
            dut._log.info(f"ports {ports}: port {p} {rate:.1f} GB/s, {len(t) // 64} pages")
            assert rate >= 48, (ports, p, rate)


@cocotb.test()
async def batch_wait(dut):
    """5.3.2 with the time in the register TMR1: regular reads wait together until it is over, or for a batch read, which does not
    wait and takes them along; the first regular read behind it waits again. With 0, as after a reset, nobody waits."""
    h = await Host(dut).power_up()
    await h.enable()
    await fill(h, [page_of(0, n, p) for n in range(8) for p in range(NP)])
    await h.tables_saved()                                      # from here on no plane is borrowed
    batch, page = 1 << 2, iter([page_of(0, n, p) for n in range(8) for p in range(0, NP - 3, 4)])

    async def senses(*wave):
        """wave: (gap, user) for four reads, one per port, each of another plane. When they were taken, and when their pages were sensed."""
        cmds = []
        for gap, user in wave:
            first = next(page)
            cmds.append([Read(p, len(cmds), first + p << 12, 63, user, gap) for p in range(4)])
        n = len(h.dies)
        await h.play([c for four in cmds for c in four])
        await h.check()
        at = {int(l[2]): int(l[1]) for l in h.dies[n:] if l[0] == "S"}
        assert sorted(at) == sorted(c.addr >> 12 for four in cmds for c in four), "every page is sensed once"
        return [([c.t for c in four], [at[c.addr >> 12] for c in four]) for four in cmds]

    def way(taken, sensed):
        return [b - a for a, b in zip(taken, sensed)]
    alone = max(max(way(*x)) for x in await senses((0, 0), (0, 0)))
    assert alone < 60, alone
    await h.wr("TMR1", 1 << 8 | 1)                              # 1 us
    await h.cycles(200)                                         # hbf_csr_tmr calculates
    assert not await h.rd("STAT") >> 7 & 1, "no read is under way: the time holds"
    (t, s), (_, late) = await senses((0, 0), (100, 0))          # two groups, the time runs from the first read on
    assert 1000 <= min(s) - min(t) and max(s + late) - min(t) < 1040 + alone, (t, s, late)
    (_, s), (tb, sb) = await senses((0, 0), (400, batch))
    assert max(way(tb, sb)) < alone + 30 and min(tb) < min(s) and max(s) - min(tb) < alone + 40, (tb, sb, s)
    (tb, sb), (t, s) = await senses((0, batch), (30, 0))
    assert max(way(tb, sb)) < alone + 30 and 1000 <= min(s) - min(t) and max(s) - min(t) < 1040 + alone, (tb, sb, t, s)
    await h.wr("TMR1", 0)
    await h.cycles(200)
    assert max(max(way(*x)) for x in await senses((0, 0), (0, 0))) < 60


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
    w += [Read(p, 8, adr(0, 1, 0) | 1 << b, l, want=(FIELD, 0)) for p in range(4) for b in range(6) for l in (0, 63)]      # inside a beat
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
        await h.play([Read(1, 9, adr(1, 2, 0), 63, user=stage << 6, some=want)])
        await h.check()
    await h.wr("RDCFG", 0x730)                                  # now the base die repeats by itself
    await h.play([Read(2, 9, adr(1, 2, 0), 63)])
    await h.check()
    # 0x4: lost. info 2: the block is not old, info 1: it was read more often than the limit
    await h.wr("RDLIM", 8)
    await h.back(4, h.phys[1, 3], 4, 3, data=1)
    await h.play([Read(3, 9, adr(1, 4, 3), 63, want=(UECC, 2))])
    await h.check()
    h.soft = (CECC,)
    for _ in range(4):
        await h.play([Read(3, 9, adr(1, k, 3), 0) for k in range(3)])
    await h.play([Read(3, 9, adr(1, 4, 3), 63, want=(UECC, 1))])
    await h.check()


@cocotb.test()
async def write_codes(dut):
    """The status of table 13 with its additional information."""
    h = await Host(dut).power_up()
    await h.enable()
    await fill(h, rows(0, (0, 1), range(4)))
    # 0x1 behind the capacity, 0x3 fields and bursts that are not allowed, 0x2 a page that is there already, 0x6/1 a page too early
    w  = [c for p in range(4) for c in h.unit(HOST_PAGES + p, port=p, want=(1, 0))]
    w += [c for p in range(4) for u in (1 << 3, 1 << 6) for c in h.unit(page_of(1, 0, p), port=p, parts=[(3, 1)], user=u, want=(3, 0))]
    w += [c for p in range(4) for c in h.unit(page_of(1, 0, p), port=p, parts=[(60, 8)], want=(3, 0))]
    for p, b, parts in ((p, b, [part]) for p in range(4) for b in range(6) for part in ((9, 1), (0, 64))):      # address inside a beat
        c, = h.unit(page_of(1, 0, p), port=p, parts=parts, want=(3, 0))
        c.addr |= 1 << b
        w.append(c)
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
    planes = range(NP)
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
async def refresh_fails(dut):
    """A program fails in the middle of a rewrite with KEEP, while the block is read. Nothing is lost: what has been answered shows the
    new contents, all other pages show those from before the rewrite. As soon as the host has begun again with page 0, the pages
    behind it show the contents from before the rewrite once more, also those that had been answered (errata 6)."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=500, cfg_ters=800).power_up()
    await h.enable()
    await h.wr("BLKCFG", 0x21)
    h.mem.keep = True
    planes = range(0, NP, 3)
    pages = rows(1, planes)
    await fill(h, pages)
    bad = {p: h.rng.randrange(1, PAGES) for p in planes}        # the page that fails, in every plane another one

    async def write(todo, want=None):
        w = [c for page in todo for c in h.unit(page, port=page & 3, style=h.rng.choice(("burst", "mixed")))]
        await h.play(h.spread([h.rng.choice(pages) for _ in range(200)], style="any"), w)
        await h.play(h.spread(pages, style="any"))
        return await h.check(expect=want)
    await write([page_of(1, n, p) for p in planes for n in range(bad[p])])
    for p in planes:
        await h.back(3, h.phys[1, p], 0, p, data=1)
    st = await write([page_of(1, n, p) for p in planes for n in range(bad[p], PAGES)],
                     lambda u: (7, 0) if h.mem.split(u.page)[1] == bad[u.page & NP - 1] else (6, 2))
    assert st["write", 7] == len(planes) and st["write", 6], dict(st)
    then = {page: h.mem.was[page][-1].what for page in pages}
    await write(rows(1, planes, range(1)))
    back = sum(h.mem.was[page][-1].what != then[page] for page in pages if page >> PL_LG & PAGES - 1)
    await write(rows(1, planes, range(1, PAGES)))
    assert back == sum(bad.values()) - len(planes) and not st[ERASED] and not st[UECC], (back, dict(st))


async def health(h):
    """The smart log (5.2.4.4) against the log of the core dies since the start: pages read, read at another level, corrected and lost, programs
    and erases and how many of them failed. The state of the blocks as the registers have it."""
    await h.check()
    s = await h.smart()
    mine = [l for l in h.dies[h.since:] if int(l[2]) >> PL_LG + BLK_LG < NB + SPARES]           # without the blocks of the tables
    sensed, cells, broken = [], [], {}                          # cells: wrong ones in the worst word, 6 can be corrected
    for l in mine:
        block, page = (int(l[2]) >> PL_LG + BLK_LG, int(l[2]) & NP - 1), int(l[2])
        if l[0] == "E":
            broken.pop(block, None)
        elif l[0] == "P" and l[3] == "1":                       # what a failed program leaves can never be corrected
            broken.setdefault(block, set()).add(page)
        elif l[0] == "S":
            sensed.append(l)
            cells.append(15 if page in broken.get(block, ()) else max(int(a, 16) + (int(b, 16) & 1) for a, b in zip(l[5], l[6])))
    want = dict(read=len(sensed), retried=sum(l[3] != "0" for l in sensed), lost=sum(n > 6 and int(l[3]) >= 3 for n, l in zip(cells, sensed)),
                programs=sum(l[0] == "P" and l[3] == "0" for l in mine), prog_failed=sum(l[0] == "P" and l[3] == "1" for l in mine),
                erases=sum(l[0] == "E" and l[3] == "0" for l in mine), erase_failed=sum(l[0] == "E" and l[3] == "1" for l in mine))
    assert {k: s[k] for k in want} == want, "smart log and core dies"
    assert sum(0 < n <= 6 for n in cells) >= s["corrected"] >= sum(0 < n <= 6 and int(l[5], 16) > 0 for n, l in zip(cells, sensed)), s
    regs = dict(blocks="BLOCKS", spare="SPARE", pec_max="PECNOW", average="AVGPEC", entries="NERR", missed="NLOST")
    assert {k: s[k] for k in regs} == {k: await h.rd(r) for k, r in regs.items()}, "smart log and registers"
    assert (s["run"], s["en"], s["fatal"], s["starts"]) == (1, 1, 0, 1) and s["units"] >= s["programs"], s
    h.d._log.info(f"smart log: {s}")
    return s


async def bitmap(h):
    """Reduced Capacity: one bit for every block of the host that has no physical block any more."""
    got = await h.admin_r(0x0A, len=max(NB * NP // 512, 1) - 1)
    assert all(g[0] == 0 for g in got), got
    got = sum(g[2] << 512 * k for k, g in enumerate(got))
    there = (1 << NB * NP) - 1
    assert got & ~there in (0, (1 << NB * NP + (-NB * NP % 512)) - 1 & ~there), "blocks that are not there: all or none"
    return got & there


@cocotb.test()
async def bad_from_the_maker(dut):
    """Core dies with blocks that their maker has marked as bad. Nobody ever erases or programs them (nand_full looks after that), spare
    blocks take their places, and a plane that has more of them than spares has fewer blocks for the host. The others all work."""
    h = await Host(dut, cfg_tr=200).power_up(wait=False)
    many = {1: SPARES, 2: SPARES + 1, 5: SPARES + 2}
    bad = {(b, p) for p in range(NP) for b in h.rng.sample(range(NB + SPARES), many.get(p, h.rng.randrange(2)))}
    for b, p in sorted(bad) + [(NB + SPARES, 3)]:               # and one of those that hold the tables
        await h.back(2, b, 0, p, data=1)
    assert not int(dut.run.value), "too late: the marks are read during the first start"
    await h.ready()
    await h.enable()
    short = [max(sum(x[1] == p for x in bad) - SPARES, 0) for p in range(NP)]
    first = await bitmap(h)
    lost = [(b, p) for b in range(NB) for p in range(NP) if first >> (b << PL_LG | p) & 1]
    assert [sum(x[1] == p for x in lost) for p in range(NP)] == short, (lost, short)
    pages = [page_of(b, n, p) for b in range(NB) for n in range(3) for p in range(NP)]

    async def look():
        assert await bitmap(h) == first
        got = await h.rd("BLOCKS"), await h.rd("SPARE"), await h.rd("REDCAP") & 1
        assert got == (len(bad) + 1 << 16 | len(lost), 0, 1), f"{got}: {len(bad)} marked blocks and one of the tables, {len(lost)} missing"
        for b, p in lost:
            h.mem.gone(b << PL_LG | p, h.now())
        h.rng.shuffle(pages)
        await h.play(h.spread(pages, style="any"))
        return Counter(await h.check())

    async def write():
        w = [c for page in sorted(pages) if (page >> PL_LG + BLK_LG, page & NP - 1) not in lost for c in h.unit(page, port=page & 3)]
        await h.play(writes=w + [c for b, p in lost for c in h.unit(page_of(b, 0, p), port=p & 3, want=(1, 0))])
        await h.check()
        assert not bad & {(int(l[2]) >> PL_LG + BLK_LG, int(l[2]) & NP - 1) for l in h.dies if l[0] in "PE"}
    await write()
    st = await look()
    assert st[OK] and st[ADDR] and not st[ERASED], st
    await h.stop()
    await h.power_off()
    await h.power_on()
    assert await h.rd("STAT") >> 10 & 3 == 3, "tables and data kept"
    await h.enable()
    h.opened()
    again = await look()
    assert again[ERASED] == again[BUSY] == 0, again
    t = h.now()
    await h.power_off()                                         # without a stop: the data are gone, the marks are not
    await h.power_on()
    await h.enable()
    h.mem.lost(t, h.now())
    await look()
    await write()
    await look()


@cocotb.test()
async def no_spares_left(dut):
    """Every block of a plane fails from now on: the write path tries all that are left, then the capacity shrinks, and
    the host finds out in every way that the specification knows. After a new start it is still so."""
    h = await Host(dut).power_up()
    await h.enable()
    await fill(h, rows(1, (3, 4), range(3)))

    async def last_try(p):
        """Page 0 on a plane whose blocks all fail now. The host is warned when the last spare block goes: entry in the error log and
        interrupt. Only then comes the refusal. Returns what SPARE has shown meanwhile, with times, and when the erases failed."""
        for b in range(NB + SPARES):
            await h.back(3, b, 0, p, data=1)
        await h.wr("ISTAT", 0x7FFF)
        await h.wr("IMASK", 1 << 6)
        assert not int(dut.irq.value) and not [e for e in await h.errors() if e[0] == 6]
        rises, n, seen = [], len(h.dies), []

        async def watch():
            while True:
                await RisingEdge(dut.irq)
                rises.append(h.now())
        task = cocotb.start_soon(watch())
        w = h.unit(page_of(1, 0, p), port=2, want=(8, 1))
        await h.play(writes=w, wait=False)
        for _ in range(20_000):
            t = h.now()
            seen.append((await h.rd("SPARE"), t, h.now()))
            if int(dut.n_b.value) == int(dut.n_aw.value) and seen[-1][0] < SPARES:
                break
        await h.finished()
        await h.check()
        task.cancel()
        bad = [h.on + int(l[1]) + h.cfg["cfg_ters"] for l in h.dies[n:] if l[0] == "E" and l[3] == "1"]
        assert len(bad) >= SPARES + 1, f"only {len(bad)} erases were tried"
        last, end = bad[SPARES - 1], w[-1].end
        assert len(rises) == 1 and last < rises[0] < last + 500 < end, f"interrupt at {rises}, erases failed at {bad}, answer at {end}"
        assert await h.rd("ISTAT") >> 6 & 1 and int(dut.irq.value)
        told = [e for e in await h.errors() if e[0] == 6]
        assert len(told) == 1 and told[0][1] == 0 and told[0][5] & NP - 1 == p, f"error log: {told}"
        await h.wr("ISTAT", 1 << 6)
        await h.cycles(20)
        assert not int(dut.irq.value)
        return seen, bad
    assert await h.rd("SPARE") == SPARES
    seen, bad = await last_try(3)
    assert sorted({v for v, _, _ in seen}, reverse=True) == list(range(SPARES, -1, -1)), "SPARE counts down"
    for v, t0, t1 in seen:
        least, most = (max(SPARES - sum(x <= t for x in bad), 0) for t in (t1, t0 - 300))
        assert least <= v <= most, f"SPARE {v} at {t0}..{t1}, erases failed at {bad}"
    h.mem.gone((1 << PL_LG) | 3, h.now())
    await h.play(h.spread(rows(1, (3, 4)), style="any"))
    await h.play(writes=h.unit(page_of(1, 0, 3), port=0, want=(1, 0)) + h.unit(page_of(1, 1, 3), port=0, want=(1, 0)))
    st = await h.check()
    assert st[ADDR] and st[OK], st
    assert await h.rd("REDCAP") & 1

    want = 1 << (1 << PL_LG | 3)
    assert await bitmap(h) == want, f"{await bitmap(h):x}"
    assert await h.rd("BLOCKS") & 0xFFFF == 1
    copy = await h.rd("COPY")
    await h.stop()
    await h.power_off()
    await h.power_on()
    await h.enable()
    h.opened()
    assert await bitmap(h) == want and await h.rd("COPY") > copy
    await h.play(h.spread(rows(1, (3, 4)), style="any"))
    await h.check()
    # the same for the next plane, but now the power goes without a stop, soon after the tables have been saved by themselves
    copy = await h.rd("COPY")
    assert {v for v, _, _ in (await last_try(4))[0]} == {0}, "plane 3 has none already"
    for _ in range(400):
        if await h.rd("COPY") >= copy + 2:
            break
        await h.cycles(500)
    assert await h.rd("COPY") >= copy + 2, "the tables have not been saved"
    t = h.now()
    await h.power_off()
    await h.power_on()
    await h.enable()
    assert await bitmap(h) == want | want << 1, f"{await bitmap(h):x}"
    h.mem.lost(t, h.now())
    for p in (3, 4):
        h.mem.gone((1 << PL_LG) | p, h.now())
    await h.play(h.spread(rows(1, (3, 4, 5)), style="any"))
    await h.check()


@cocotb.test()
async def weak_blocks(dut):
    """A read never takes a block away: one that has lost pages is read as before, 0x4 for the lost pages only, and the same
    page read again does not make it worse. A physical block that has lost LOST_LIMIT = 2 pages in its life gets no new
    contents: the next page 0 goes to another one. When none is left for that, the host loses the block (0x8), and from then
    on nothing of it can be read or written (0x1), not even pages that were in the read buffers. A Secure Erase changes
    nothing in that and leaves nothing of the other blocks."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=500, cfg_ters=900).power_up()
    await h.enable()
    p, out, count = NP - 2, 0, Counter()
    mine, beside = rows(1, (p,), range(6)), rows(1, (p - 1,), range(6))
    await fill(h, mine + beside)
    while True:
        x, lost = h.phys[1, p], h.rng.sample(range(6), h.rng.choice((0, 1, 2, 2)))
        for k in lost:
            await h.back(4, x, k, p, data=1)
            for _ in range(3):                                  # the others push it out of the read buffers
                await h.play([Read(h.rng.randrange(4), 1, page_of(1, k, p) << 12, 63, want=(UECC, 2))])
                await h.play(h.spread([page_of(1, j, p) for j in range(6) if j not in lost], style="any"))
        await h.check()
        assert await h.rd("BLOCKS") == out << 16, "physical blocks out of use, retired blocks of the host"
        for k in lost:
            await h.back(4, x, k, p, data=0)
        count[x] += len(lost)
        out += count[x] >= 2
        if out > SPARES:
            break
        await fill(h, mine)
        assert count[h.phys[1, p]] < 2, "new contents in a weak block"
    await h.play(writes=h.unit(page_of(1, 0, p), port=2, want=(8, 1)))
    await h.check()
    assert await h.rd("BLOCKS") == SPARES + 1 << 16 | 1 and await h.rd("REDCAP") & 1
    h.mem.gone(1 << PL_LG | p, h.now())
    await h.play(h.spread(mine + beside, style="any"),
                 h.unit(page_of(1, 6, p), port=1, want=(1, 0)) + h.unit(page_of(1, 0, p), port=1, want=(1, 0)) + h.unit(page_of(1, 6, p - 1), port=1))
    st = await h.check()
    assert st[ADDR] and st[UECC] and st[OK], dict(st)
    t = h.now()
    assert await h.admin_w(0x03, 0b0110, 1) == (0, 0)
    while await h.rd("JOB") >> 28 & 3 == 1:
        await h.cycles(200)
    assert await h.rd("JOB") >> 28 == 2, "all blocks are erased"
    for q in range(2 * NP):
        if q != NP + p:
            h.mem.erased(q, t, h.now())
    await h.play(h.spread(mine + beside, style="any"))
    st = await h.check()
    assert st[ERASED], dict(st)


@cocotb.test()
async def failures(dut):
    """Programs fail at random. The host does what 11.5.2.7 asks for: it starts the block again with page 0. In the end
    everything that was answered with 0x0 is there."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600, cfg_ters=1500, cfg_pfail_pm=12).power_up()
    await h.enable()
    rng = h.rng
    blocks = [(b, p) for b in range(NB) for p in range(NP)]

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
    assert await h.rd("NLOST") == 0
    told = [e for e in await h.errors() if e[:2] == (2, 7)]
    want = [(int(l[2]) >> PL_LG + BLK_LG, int(l[2]) & NP - 1) for l in h.dies[n0:] if l[0] == "P" and l[3] == "1"]
    assert len(told) == len(want) if len(want) < 40 else told, f"{len(told)} failed programs in the log, {len(want)} in the core dies"
    assert [(e[4], e[5] & NP - 1) for e in told] == want[-len(told):], "physical blocks and planes in the log"
    await h.play(h.spread([page_of(b, n, p) for b, p in blocks for n in range(PAGES)]))
    s = await health(h)
    assert s["prog_failed"] == fails and s["read"] > 100, s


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
    lost = [(h.rng.randrange(PAGES - 3), p) for p in planes]    # not one of the two that are still in the read buffers
    for k, p in lost:
        await h.back(4, h.phys[0, p], k, p, data=1)
    await h.play([Read(p & 3, 1, page_of(0, k, p) << 12, 63, want=(UECC, 2)) for k, p in lost])
    others = [page_of(0, k, p) for p in planes for k in range(PAGES) if (k, p) not in lost]
    await h.play(h.spread(others, style="any"))
    await h.check()
    told = [e[5] for e in await h.errors() if e[:2] == (1, UECC)]
    assert sorted(told) == sorted(page_of(0, k, p) for k, p in lost), f"error log: {[hex(x) for x in told]}"
    # one lost page more in two of these blocks: they are given up when they are written again
    assert await h.rd("BLOCKS") == 0
    old = dict(h.phys)
    twice = [(k ^ 1, p) for k, p in lost[1:3]]
    for k, p in twice:
        await h.back(4, h.phys[0, p], k, p, data=1)
    await h.play([Read(p & 3, 1, page_of(0, k, p) << 12, 63, want=(UECC, 2)) for k, p in twice])
    await fill(h, rows(0, planes))
    await h.play(h.spread(rows(0, planes), style="any"))
    await h.check()
    assert await h.rd("BLOCKS") >> 16 == 2, "two physical blocks are out of use"
    # what is out of use never comes back
    seen = set()
    for _ in range(NB + SPARES):
        await fill(h, [page_of(0, 0, p) for _, p in twice])
        seen |= {(h.phys[0, p], p) for _, p in twice}
    assert not seen & {(old[0, p], p) for _, p in twice}, "a block that was given up is in use again"
    s = await health(h)
    assert s["lost"] == len(lost + twice) and s["retried"] > s["lost"] and s["corrected"] > 50, s
    await h.play(h.spread([page_of(0, 0, p) for p in planes]))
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
    await complete(h, old, todo)


async def complete(h, old, todo):
    """Write the pages that are not there and look at all of them."""
    def missing(page):
        block, n = h.mem.split(page)
        return n >= h.mem.block[block].next
    await fill(h, [page for page in todo if missing(page)])
    await h.play(h.spread(h.rng.sample(old, 8) + todo, style="any"))
    await h.check()


@cocotb.test(skip=BOOT_LIMIT > 1_000_000)
async def silent(dut):
    """Core dies that do not answer (3551, 3088). The start ends with BUCFS and without RDY within BUCCAP.TO (2968). Every flash command is
    refused at once, registers and commands answer over both ways, there is one interrupt and one entry in the error log. The alarm of the
    heat still works, and that it was seen outlives the reset. When the core dies answer again, the host starts the channel with BUCR and
    finds the data of the last stop. The same if they answer, but cannot erase: then there is one entry more for every table block.
    A single plane that does not answer costs only itself. (Build with a small BOOT_LIMIT, see run.py.)"""
    h = await Host(dut, cfg_tr=200, cfg_tprog=500, cfg_ters=900).power_up()
    await h.enable()
    rng, rises, pages = h.rng, [], rows(1, range(0, NP, 3), range(4))
    await fill(h, pages)

    async def watch():
        while True:
            await RisingEdge(dut.irq)
            rises.append(h.now())
    cocotb.start_soon(watch())

    async def refused(info):
        """Flash commands of every form, at every port."""
        w = [c for p in range(4) for c in h.unit(page_of(0, 0, p), port=p, style=rng.choice(("burst", "mixed", "single")), want=(13, info))]
        r = [Read(p, rng.randrange(0x3000), rng.choice(pages) << 12, rng.choice((0, 7, 63)), user=rng.choice((0, 4)), want=(BUSY, info))
             for p in range(4) for _ in range(20)]
        t = h.now()
        await h.play(r, w)
        await h.check()
        assert h.now() - t < 20_000, "refused, but late"

    async def dead_start(code, masks):
        """The host waits for RDY; what it finds instead."""
        t, n = h.now(), len(rises)
        await h.wr("IMASK", 1 << 13)
        await h.enable(wls=2)                                   # Zone Remapping wants wear levelling by the host
        await refused(2)
        await h.until(dut.fatal, 1, 100 * BOOT_LIMIT, "the start does not end")
        limits = (h.now() - t) / BOOT_LIMIT
        dut._log.info(f"{masks}: given up after {limits:.2f} time limits, that is {limits * 16:.0f} ms with the true limit of 16 ms")
        assert limits * 16 < 500 * (await h.rd("BUCCAP") >> 24), "BUCCAP.TO is over"
        await refused(4)
        for (status, info, data), in (await h.admin_r(0x20, 0x10, user=2 | 4), await h.admin_r(0x02, 0x10)):
            assert (status, info, data & 0xFFFFFFFF) == (0, 0, 2), "BUCFS, not RDY"
        assert await h.rd("BUCSTS") == 2
        s = await h.smart()
        assert (s["run"], s["en"], s["fatal"], s["starts"], s["read"], s["programs"], s["erases"]) == (0, 1, 1, 0, 0, 0, 0), s
        told = await h.errors()
        blocks = [(9, 4, 0, p) for p in range(8)] if "cfg_pfail_pm" in masks else []
        assert sorted((*e[:3], e[5]) for e in told) == [*blocks, (9, code, 0, 0)], f"error log: {told}"
        assert await h.admin_w(0x03, 0b0110, 1) == await h.admin_w(0x08, 0, 0 | 1 << 16) == (4, 2), "Secure Erase, Zone Remapping"
        assert len(rises) == n + 1 and int(dut.irq.value) and await h.rd("ISTAT") == 1 << 13 | 1 << 9, f"interrupts at {rises}"
        await h.wr("ISTAT", 1 << 13)
        await h.wr("THPER", 64)                                 # faster samples than in the real device
        await h.set(tj=205)
        await h.until(dut.cattrip, 1, 20_000, "no alarm")
        await h.set(tj=60)
        await h.until(dut.cattrip, 0, 20_000, "the alarm stays")
        await refused(4)
        await h.cycles(3000)
        assert len(rises) == n + 1 and not int(dut.irq.value) and not int(dut.run.value), "nothing more comes of it"

    async def again():
        """The host asks for a reset of the channel."""
        await h.wr("BUCR", 0x48424602)
        await h.until(dut.rst_req, 1, 100_000, "BUCR does nothing")
        await h.reset(wait=False)

    for code, masks in ((6, dict(cfg_deaf=2)), (6, dict(cfg_deaf=1)), (5, dict(cfg_mute=(1 << 8) - 1)), (5, dict(cfg_pfail_pm=1000))):
        await h.stop()
        await h.power_off()
        await h.set(**masks)
        await h.power_on(wait=False)
        await dead_start(code, masks)
        if "cfg_mute" in masks:                                 # still dead: the same once more, with a reset when the new tables stand
            await again()
            await h.until(dut.fatal, 0, 1000, "BUCFS after a reset")
            await h.until(dut.tables_ok, 1, 100 * BOOT_LIMIT, "no tables")
            await h.reset(wait=False)
            await h.until(dut.fatal, 1, 100 * BOOT_LIMIT, "the start does not end")
            await refused(4)
        await h.set(cfg_mute=0, cfg_deaf=0, cfg_pfail_pm=0)
        await again()
        await h.ready()
        await h.enable()
        h.opened()
        assert await h.rd("BUCSTS") == 1 and await h.rd("STAT") >> 10 & 7 == 3, "the tables of the stop"
        assert await h.rd("TMON") & 1, "TMON.CES has to stay until the host clears it or the power goes"
        await h.wr("TMON", 0)
        assert await h.rd("TMON") & 1 == 0
        await h.play(h.spread(pages, style="any"))
        assert (await h.check())[OK]
    # one plane with tables and one without do not answer
    await h.stop()
    await h.power_off()
    await h.set(cfg_mute=1 << 3 | 1 << 12)
    t = h.now()
    await h.power_on(wait=False)
    await h.until(dut.run, 1, 100 * BOOT_LIMIT, "two planes stop the whole channel")
    assert (h.now() - t) / BOOT_LIMIT * 16 < 500
    await h.enable()
    h.opened()
    good = [p for p in range(NP) if p not in (3, 12)]
    more = rows(2 % NB, good, range(3))
    await fill(h, more)
    await h.play(h.spread([page for page in pages if page & NP - 1 in good] + more, style="any"))
    await h.check()


@cocotb.test(skip=BOOT_LIMIT > 1_000_000)
async def half_silent(dut):
    """A new device in which one plane of every pair does not answer. The start waits its whole time limit for each of those that could have
    a copy of the tables and an eighth of it for each of the others: with 128 planes 184 ms, BUCCAP.TO is 500. The other half works."""
    dead = range(0, NP, 2)
    h = await Host(dut, cfg_tr=200, cfg_tprog=500, cfg_ters=900, cfg_mute=sum(1 << p for p in dead)).power_up(wait=False)
    t, limits = h.now(), 4 + (len(dead) - 4) / 8
    await h.until(dut.run, 1, 100 * BOOT_LIMIT, "the start does not end")
    dut._log.info(f"run after {(h.now() - t) / BOOT_LIMIT:.2f} time limits, {limits:.2f} of them for the silent planes")
    assert 0 < h.now() - t - limits * BOOT_LIMIT < 100_000, "the rest is the start itself"
    assert await h.rd("STAT") >> 10 & 7 == 1, "a new device"
    await h.enable()
    pages = rows(1, range(1, NP, 2), range(4))
    await fill(h, pages)
    await h.play(h.spread(pages, style="any"))
    assert (await h.check())[OK]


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
        before = await h.smart()
        await open_pages(h, old, todo, 400)
        await h.cycles(h.rng.randrange(1, 9000))
        if k % 3 == 2:                                          # the host asks for it over the register
            await h.wr("BUCR", 0x48424602)
            await h.until(h.d.rst_req, 1, 100_000, "BUCR does nothing")
        h.closed.append([h.now(), ref.FAR, BUSY])
        await h.reset(cycles=h.rng.randrange(2, 40))
        assert await h.rd("STAT") >> 10 & 7 == 4, "a start without loss of power"
        after = await h.smart()
        less = [x for x in after if after[x] < before[x] and x not in ("run", "en")]
        assert not less and after["starts"] == before["starts"] + 1, f"smaller after a reset: {less}, {before}, {after}"
        await h.play(h.spread(h.rng.sample(old, 8) + h.rng.sample(todo, 4)))
        await h.enable()
        h.opened()
        await go_on(h, old, todo)
    # the other kinds of reset concern the link, the channel only passes the wish on; without the right code nothing happens
    for kind in (0, 1):
        await h.wr("BUCR", 0x48424600 | kind)
        await h.until(h.d.rst_req, 1, 100_000, "BUCR does nothing")
        assert int(h.d.rst_type.value) == kind
        await h.until(h.d.rst_req, 0, 100_000, "the request stays")
    for word in (0x48424603, 0x48424502, 2):
        await h.wr("BUCR", word)
    await h.cycles(3000)
    assert int(h.d.rst_req.value) == 0 and int(h.d.run.value) == 1
    await h.play(h.spread(old, style="any"))
    await h.check()


@cocotb.test()
async def reset_before_ready(dut):
    """LOCKOUT, the alarm that was seen (TMON.CES) and the logs outlive every reset, also one that comes before the channel has
    ever been ready, when its tables are not valid yet. Only a loss of power clears them."""
    h = await Host(dut).power_up(wait=False)
    lockout = 0x140
    for code, gap in ((5, 0), (9, 40)):
        if gap:                                                 # a second reset before the log has wiped its memory
            await h.cycles(gap)
            await h.reset(wait=False)
        await h.cycles(1500)
        assert await h.access(lockout) == 0, "LOCKOUT after power-up"
        await h.access(lockout, 1)
        await h.set(lk_event_valid=1, lk_event_code=code)
        await h.set(lk_event_valid=0)
        await h.cycles(200)
        assert not int(h.d.run.value) and int(h.d.cold.value), "too late, the channel is ready"
        for ces in (0, 1):                                      # before it was ready, then in operation
            await h.reset(wait=False)
            assert int(h.d.cold.value) == 1 - ces               # the tables: valid once the channel has been ready
            await h.ready()
            log, hbf = [e[:2] for e in await h.errors(log=2)], await h.errors()
            assert await h.access(lockout) == 1 and log == [(8, code)], f"LOCKOUT {await h.access(lockout)}, link log {log}"
            assert await h.rd("NERR") == len(hbf) and all(e[0] in (7, 9) for e in hbf), hbf      # heat and tables, nothing else
            assert await h.rd("TMON") & 1 == ces
            await h.wr("THPER", 64)
            await h.set(tj=201)
            await h.until(h.d.cattrip, 1, 20_000, "no CATTRIP")
            await h.set(tj=60)
            await h.until(h.d.cattrip, 0, 20_000, "CATTRIP stays")
        await h.power_off()
        await h.power_on(wait=False)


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
    n = len(h.dies)                                             # and so do the programs, one plane at a time now
    more = rows(1, range(0, NP, 2), range(2))
    await fill(h, more)
    assert h.together(n) == 1, f"{h.together(n)} planes programmed at the same time"
    await h.set(tj=158)
    await h.until(h.d.light, 0, 20_000, "light throttling does not end")
    await h.check()
    # severe, while pages are read and one has arrived in part
    await h.play(h.spread(pages), h.unit(page_of(2 % NB, 0, 3), port=3, parts=[(5, 9)], want=(9, 1)), wait=False)
    await h.cycles(300)
    h.closed.append([h.now(), ref.FAR, SEVERE])
    await h.set(tj=201)                                         # above 100 C
    await h.until(h.d.cattrip, 1, 20_000, "no CATTRIP")
    await h.finished()
    assert await h.rd("BUCSTS") & 1 == 0 and await h.rd("TMON") & 1, "not ready, CES"
    w = h.unit(page_of(1, 0, 1), port=1, want=(9, 1)) + h.unit(page_of(1, 0, 3), port=2, style="single", want=(9, 1))
    await h.play(h.spread(pages[:8], style="any"), w)
    assert int(h.d.run.value) == 1 and (await h.admin_r(0x20, 0x350, user=2 | 4))[0][0] == 0, "registers answer"
    # 2**12 cycles after the last flash command has ended the doors are shut; commands wait outside until it is cooler
    await h.play(h.spread(pages * 3), wait=False)
    await h.cycles(5000)
    assert int(h.d.ar_ready.value) == 0 and int(h.d.aw_ready.value) == 0, "AXI is still ready"
    n = int(h.d.n_ar.value)
    assert await h.rd("STAT") >> 4 & 1, "the registers answer over the sideband"
    await h.cycles(300)
    assert int(h.d.n_ar.value) == n and int(h.d.busy_r.value), "a command has slipped through"
    await h.set(tj=165)
    await h.until(h.d.cattrip, 0, 20_000, "CATTRIP stays")
    h.opened()
    await h.set(tj=150)
    await h.until(h.d.light, 0, 20_000, "light throttling does not end")
    await h.finished()
    await h.play(h.spread(pages, style="any"))
    st = await h.check()
    assert st[SEVERE] and st["write", 9] == 3, st
    # shutdown while pages are written
    last = [page_of(1, n, p) for n in range(3) for p in range(1, NP, 5)]
    refused = {(9, 1), (13, 1), (13, 2), (13, 3), (6, 1)}
    await h.play(writes=[c for page in last for c in h.unit(page, port=page & 3, want={(0, 0)} | refused)], wait=False)
    await h.cycles(1500)
    await h.set(tj=212)
    h.closed += [[h.now(), ref.FAR, SEVERE], [h.now(), ref.FAR, BUSY]]
    await h.until(h.d.shutdown, 1, 20_000, "no shutdown")
    for _ in range(4000):
        if int(h.d.shst.value) == 2:
            break
        await h.cycles(500)
    assert int(h.d.shst.value) == 2, f"no orderly stop: idle {int(h.d.idles.value):07b}"
    assert int(h.d.cattrip.value) == 1, "the alarm has to stay while it is hot"
    await h.finished()
    await h.check()
    await h.power_off()
    await h.set(tj=60)
    await h.cycles(20)                                          # the last three samples count, also those before the reset ends
    await h.power_on()
    await h.enable()
    h.opened()
    assert await h.rd("STAT") >> 10 & 7 == 3
    await h.play(h.spread(pages + more + last, style="any"))
    await h.check()


@cocotb.test()
async def refused_then_shutdown(dut):
    """A port is full of long reads that are refused for their user field, and another one of such writes, when the stack gets
    far too hot. Every command is answered all the same, the channel comes to rest, saves its tables and starts from them. The
    alarm (CATTRIP) works in the stopped channel, too, however it was stopped."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600).power_up()
    await h.wr("THPER", 64)
    await h.enable()
    pages = rows(0, range(0, NP, 3), range(2))
    await fill(h, pages)
    for wait, stall, good in ((1, 0, 0), (60, 600, 0), (300, 0, 1), (900, 300, 3)):
        p = h.rng.randrange(4)
        odd = [Read(p, i, h.rng.choice(pages) << 12, 63, 1 << 3) for i in range(10)]
        w = [c for _ in range(10) for c in h.unit(page_of(1, 0, 3), port=p ^ 1, user=1 << 3, want={(3, 0), (9, 1), (13, 2), (13, 3)})]
        await h.set(cfg_rstall_pm=stall, cfg_bstall_pm=stall)
        await h.play(odd + h.spread(pages * good, ports=[q for q in range(4) if q != p]), w, wait=False)
        await h.cycles(wait)
        h.closed += [[h.now(), ref.FAR, SEVERE], [h.now(), ref.FAR, BUSY]]
        await h.set(tj=220)
        await h.until(h.d.shutdown, 1, 20_000, "no shutdown")
        for _ in range(2000):
            if int(h.d.shst.value) == 2:
                break
            await h.cycles(100)
        assert int(h.d.shst.value) == 2, f"no orderly stop: idle {int(h.d.idles.value):07b}"
        await h.finished()
        await h.flushed()
        h.log.step()
        for c in odd:                                           # 0x3, or for those that came too late 0x9 or 0x2
            got = {(b[4], b[3]) for b in c.beats}
            assert len(got) == 1 and got <= {(FIELD, 0), (SEVERE, 1), (BUSY, 3)}, got
            c.want = got.pop()
        assert sum(c.want == (FIELD, 0) for c in odd) >= 3, "the port was not full of them"
        await h.check()
        assert int(h.d.cattrip.value) and await h.rd("STAT") >> 13 & 1, "the alarm stays, and the power may go"
        await h.power_off()
        await h.set(tj=60)
        await h.cycles(20)
        await h.power_on()
        await h.enable()
        h.opened()
        assert await h.rd("STAT") >> 10 & 7 == 3, "it did not start from the tables of the stop"
        await h.play(h.spread(pages, style="any"))
        await h.check()
    await h.stop()                                              # by the host this time, and it gets hot afterwards
    await h.set(tj=205)
    await h.until(h.d.cattrip, 1, 20_000, "no alarm in a stopped channel")
    await h.set(tj=60)
    await h.until(h.d.cattrip, 0, 20_000, "the alarm stays")


@cocotb.test()
async def settings_beside_reads(dut):
    """RDCFG is written at any moment beside reads. The read path gets new settings only while it has nothing to do (a_cfg of the
    bench), so one rule holds for a whole page; and once older reads have been answered it has got them."""
    h = await Host(dut, cfg_tr=200).power_up()
    await h.enable()
    planes = range(0, NP, 2)
    await fill(h, rows(0, planes))
    await h.set(cfg_rber=int(1.7e-3 * 2**32))                   # one wrong cell in a beat, on average
    h.soft = (CECC,)
    rng, n, seen = h.rng, Counter(), Counter()

    def fresh(p):                                               # not one of the last two of its plane: they are in the buffers, with
        n[p] += 1                                               # the hints of their time
        return page_of(0, n[p] % PAGES, p) << 12
    for turn in range(120):
        never = bool(turn & 1)                                  # CECC_THR 7: no beat gets 0x5, 1: every beat with a wrong cell
        lots = [Read(rng.randrange(4), i, fresh(rng.choice(planes)), 63) for i in range(rng.choice((1, 1, 2, 5)))]
        one = [Read(lots[0].p, 100, lots[0].addr | rng.randrange(64) << 6, 0)]
        await h.play(rng.choice((one, lots, one + lots)), wait=False)
        await h.cycles(rng.choice((1, 200, 270, 290, 310, 330, 350, 370, rng.randrange(600))))
        await h.wr("RDCFG", 0x730 if never else 0x130)
        await h.finished()
        await h.cycles(5)
        last = [Read(q, 50, fresh(p), 63) for q, p in enumerate(rng.sample(planes, 4))]
        await h.play(last)
        await h.check()
        for c in lots + last:
            hint = [b[4] == CECC for b in c.beats]
            if hint:
                assert not any(hint) or all(any(hint[k:k+20]) for k in range(45)), f"two rules in one page, turn {turn}: {hint}"
                assert c in lots or any(hint) != never, f"the new setting does not hold, turn {turn}"
                seen[any(hint), c in lots] += 1
    assert min(seen[rule, True] for rule in (False, True)) > 20, dict(seen)


@cocotb.test()
async def read_among_rewrites(dut):
    """Light throttling, 200 cycles from one sense to the next; reads wait for every plane, and one plane is written page after
    page. A read of that plane has to let two programs pass at most: the write path leaves the plane alone until it has had
    its sense."""
    h = await Host(dut, cfg_tr=100, cfg_tprog=400, cfg_ters=600).power_up()
    await h.wr("THPER", 64)
    await h.wr("THCFG", 16 << 16 | 255 << 8 | 210)
    await h.wr("THGAP", 200 << 16 | 21)
    await h.enable()
    await fill(h, rows(0))
    await h.tables_saved()
    await h.set(tj=178)
    await h.until(h.d.light, 1, 20_000, "no light throttling")
    await h.cycles(3000)
    n, plane = len(h.dies), h.rng.randrange(NP)
    mine = [Read(0, 7, page_of(0, k, plane) << 12, 63) for k in range(PAGES)]           # one ID: one after the other
    others = h.spread([page_of(0, k, p) for _ in range(2) for k in range(PAGES) for p in range(NP) if p != plane], ports=(1, 2, 3))
    await h.play(mine + others,
                 [c for page in rows(1, (plane,)) + rows(2, (plane,)) for c in h.unit(page, port=page & 3)], wait=False)
    await h.finished()
    await h.check()
    begun = [int(l[1]) for l in h.dies[n:] if l[0] == "P" and int(l[2]) & NP - 1 == plane]
    end = min(begun[-1], max(c.beats[-1][0] for c in others))   # after that there is no crowd or no write any more
    passed, last = [], 0
    for c in mine:
        came = c.beats[0][0]
        if came < end:
            passed.append(sum(max(c.t, last) < t < came for t in begun))
        last = came
    dut._log.info(f"plane {plane}: {len(begun)} programs; begun while a read waited for its turn: {passed}")
    assert len(passed) > 6 and max(passed) <= 2, passed


@cocotb.test()
async def mixture(dut):
    """Everything at once and at random: blocks that are written on, begun again, and begun again while older pages of them
    still wait; pieces of two pages mixed, and over several ports; reads of all of them; pages with moved levels, programs that fail
    or KEEP, heat, registers and logs, stops, resets, power cuts, Secure Erase and Zone Remapping."""
    rng = random.Random(cocotb.RANDOM_SEED * 7919 + 1)
    keep = rng.random() < 0.5
    h = await Host(dut, cfg_tr=rng.choice((60, 200, 700)), cfg_tprog=rng.choice((300, 900, 2500)), cfg_ters=rng.choice((500, 2500)),
                   cfg_shift_pm=rng.choice((0, 60)), cfg_pfail_pm=0 if keep else rng.choice((0, 6)), cfg_nstall_pm=rng.choice((0, 0, 150))).power_up()
    dut._log.info(f"KEEP {keep}, {h.cfg}")

    async def begin_session():
        await h.wr("BLKCFG", 0x20 | keep)
        await h.wr("THPER", 64)
        await h.wr("THCFG", 16 << 16 | 255 << 8 | 210)
        await h.wr("THGAP", 60 << 16 | 21)
        nonlocal wls
        wls = 1 if keep else rng.choice((1, 2))
        await h.enable(wls=wls)
        h.opened()
    wls = 1
    await begin_session()
    h.mem.keep = keep
    blocks = [b << PL_LG | p for b in range(NB) for p in range(NP)]
    retired = set()

    def expect(u):
        block, n = h.mem.split(u.page)
        if block in retired:
            return {(1, 0), (6, 2)}
        if (8, 1) in u.status and n == 0:
            retired.add(block)
            h.mem.gone(block, u.end)
        if h.mem.block[block].failed and n:
            return (6, 2)
        return {(0, 0), (7, 0)} | ({(8, 1)} if n == 0 else set()) if h.cfg["cfg_pfail_pm"] else (0, 0)

    def begin():
        """The pages that the host writes in this round: a list of units."""
        units, twice = [], set()
        for block in rng.sample(blocks, rng.randrange(2, 16)):
            b, plane = h.mem.block[block], block & NP - 1
            if block in retired:
                continue
            n, k = 0 if b.failed or b.next == PAGES else b.next, rng.randrange(1, 7)
            todo = list(range(n, min(PAGES, n + k)))
            fresh = n == 0 or rng.random() < 0.25
            if n and fresh:
                todo = todo * rng.randrange(2) + list(range(k))
            if fresh and keep:                                  # a plane holds the old contents of one block only, spare blocks are few
                if plane in twice or any(h.mem.block[x].old for x in blocks if x & NP - 1 == plane and x != block):
                    continue
                twice.add(plane)
            for page in todo:
                units.append(h.unit(h.mem.join(block, page), port=(0, 1, 2, 3) if len(todo) == 1 and len(units) < 40 else plane & 3,
                                    style=rng.choice(("burst", "burst", "mixed", "single", "shuffled")), gap=rng.choice((0, 0, 0, 9))))
        return units

    for _ in range(int(os.environ.get("ROUNDS", 8))):
        await h.set(cfg_rstall_pm=rng.choice((0, 0, 300, 900)), cfg_bstall_pm=rng.choice((0, 0, 300, 900)), tj=rng.choice((60, 60, 178)))
        units = begin()
        hot  = [c.unit.page for u in units for c in u[:1]]
        hot += [h.mem.join(rng.choice(blocks), rng.randrange(PAGES)) for _ in range(30)]
        reads = h.spread(rng.choices(hot, k=rng.randrange(50, 700)), style=rng.choice(("any", "any", "burst")), gap=rng.choice((0, 0, 30)))
        for c in reads:
            c.user = rng.choice((0, 0, 4))
        for _ in range(12):
            op, arg, n, u = rng.choice(((0x20, 0x350, 0, 6), (0x04, 1, 1, 2), (0x04, 0, 0, 2), (0x0A, 0, 0, 2)))
            reads.insert(rng.randrange(len(reads)), Read(rng.randrange(4), 0x3FFF, arg << 8 | op, n, u))
        await h.play(reads, h.mixed(units), wait=False)
        what = rng.choice(("", "", "", "stop", "reset", "cut", "erase", "swap"))
        if what == "cut" and retired:                           # nobody promises that this is saved already
            what = "stop"
        if what == "erase":                                     # a zone, as soon as the writes are done, beside the reads
            await h.finished(reads=False)
            await h.check(expect=expect, settle=False)
            z, t = rng.randrange(NB // 2), h.now()
            assert await h.admin_w(0x03, 0b0110, 1 << z) == (0, 0)
            while await h.rd("JOB") >> 31:
                pass
            for b in (2 * z, 2 * z + 1):
                for p in range(NP):
                    if b << PL_LG | p not in retired:
                        h.mem.erased(b << PL_LG | p, t, h.now())
        if what == "swap" and wls == 2 and NB >= 4:             # two zones, each whole
            a, b = rng.sample(range(NB // 2), 2)
            await h.finished(reads=False)
            await h.check(expect=expect, settle=False)
            t = h.now()
            assert await h.admin_w(0x08, 0, a | b << 16) == (0, 0)
            for x in (z << PL_LG | p for z in (2 * a, 2 * a + 1, 2 * b, 2 * b + 1) for p in range(NP)):
                if x not in retired:
                    h.mem.erased(x, t, h.now())
        await h.finished()
        await h.check(expect=expect)
        if what in ("stop", "reset", "cut"):
            t = h.now()
            if what == "stop":
                await h.stop()
            else:
                h.closed.append([t, ref.FAR, BUSY])
            await (h.reset() if what == "reset" else h.power_off())
            await h.power_on()
            if what == "cut":
                h.mem.lost(t, h.now())
            await begin_session()
        dut._log.info(f"round done, then {what or 'nothing'}: {dict(h.stat)}")
    await h.set(cfg_rstall_pm=0, cfg_bstall_pm=0, tj=60)
    await h.play(h.spread([h.mem.join(b, n) for b in blocks for n in range(PAGES)]))
    await h.check()
    dut._log.info(f"beats by status: {dict(h.stat)}; 0xA up to {h.mem.settled} cycles after the data had come")


@cocotb.test()
async def unfinished(dut):
    """Reads that meet a page of which a part has arrived (5.4.3): they get this part from the write path and 0xA for the
    rest, before and after they are in the array, on every port and with every ID. Four turns at least, and as many as it takes until
    500 beats have met the case: how many do in one turn depends on the time that data and commands need on their ways."""
    h = await Host(dut, cfg_tr=300, cfg_tprog=1500).power_up()
    await h.enable()
    rng, planes, n = h.rng, range(0, NP, 3), 0
    while n < 4 or h.stat[PENDW] <= 500:
        assert n < min(12, PAGES), f"the case is met too rarely: {h.stat}"
        pages, w = rows(1, planes, (n,)), []
        for page in pages:
            unit = h.unit(page, port=page & 3, style=rng.choice(("single", "mixed", "shuffled")))
            for c in unit:
                c.gap = rng.choice((0, 0, 3, 20, 150))
            w += unit
        r = []
        for _ in range(300):
            k = rng.randrange(64)
            r.append(Read(rng.randrange(4), rng.randrange(0x3000), rng.choice(pages) << 12 | k << 6, rng.choice((0, 0, min(1, 63 - k), 63 - k)),
                          gap=rng.randrange(80)))
        await h.play(r, w)
        await h.play(h.spread(pages))
        await h.check()
        n += 1
    dut._log.info(f"{n} turns, beats by status: {dict(h.stat)}; 0xA up to {h.mem.settled} cycles after the data had come")
    assert h.stat[OK] > 500 + 64 * len(planes) * n, h.stat


@cocotb.test()
async def data_held_back(dut):
    """The host sends the first eight beats of a page and then the commands for the rest, but not their data. A read of these eight beats
    gets them at another port. At the same port it stands behind commands for its page that cannot go on: it waits for 256 cycles
    and is refused with 0xA, for the host may want to see it before it sends the data. Never the old contents."""
    h = await Host(dut, cfg_tr=300, cfg_tprog=1500).power_up()
    await h.enable()
    for turn in range(8):
        p, pages = turn & 3, [page_of(turn >> 2, 0, k) for k in range(turn & 3, NP, 4)][:3]
        for page in pages:
            w = h.unit(page, port=p, parts=[(0, 8)] + [(8 * k, 8) for k in range(1, 8)])
            w[1].gaps = [3000] + [0] * 7                        # the data of the second piece, and with them all that follow
            same, other = Read(p, 1, page << 12, 7, gap=600), Read(p ^ 1 + turn % 3, 2, page << 12, 7, gap=600)
            await h.play([same, other], w)
            await h.check()
            got = [{b[4] for b in c.beats} for c in (same, other)]
            assert got == [{PENDW}, {OK}], (got, same.t, [c.t for c in w], [c.d[0] for c in w])
            assert DENY <= same.beats[0][0] - same.t < DENY + 40, "it waits, but not for ever"
            await h.play([Read(p, 3, page << 12, 63)])
            await h.check()
    assert h.stat[PENDW] == 8 * 8 * 3


@cocotb.test()
async def all_fail(dut):
    """Every plane programs, and all of them fail at the same time: each gets its answer, its line in the log and a new
    physical block."""
    h = await Host(dut, cfg_tprog=300).power_up()
    await h.enable()
    await h.tables_saved()
    await h.set(cfg_tprog=2500)
    h.cfg["cfg_tprog"] = 2500
    await h.wr("LOGKIND", 1 << 2)
    await h.wr("IMASK", 1 << 2)
    assert await h.rd("ISTAT") == 1 << 11, "the channel has told that it is ready, nothing else"
    await h.wr("ISTAT", 1 << 11)
    await fill(h, rows(0, pages=(0,)))
    assert int(dut.irq.value) == 0
    old = dict(h.phys)
    await h.set(cfg_pfail_pm=1000)
    n = len(h.dies)
    await h.play(writes=[c for page in rows(0, pages=(1,)) for c in h.unit(page, port=page & 3, want=(7, 0))])
    await h.check()
    await h.set(cfg_pfail_pm=0)
    begun = sorted((int(l[1]), int(l[2]) & NP - 1) for l in h.dies[n:] if l[0] == "P")
    assert h.together(n) == NP, f"only {h.together(n)} planes programmed at the same time, begin (time, plane): {begun}"
    told = await h.errors()
    assert sorted(e[5] for e in told) == rows(0, pages=(1,)) and all(e[4] == h.phys[0, e[5] & NP - 1] for e in told), told
    assert await h.rd("NLOST") == 0 and await h.rd("ISTAT") == 1 << 2 and int(dut.irq.value) == 1
    await h.wr("ISTAT", 1 << 2)
    assert int(dut.irq.value) == 0
    await h.play(h.spread(rows(0, pages=(0,))))                 # what was there before can still be read
    await h.check()
    await fill(h, rows(0, pages=range(3)))
    assert all(h.phys[k] != old[k] for k in old)
    await h.play(h.spread(rows(0, pages=range(4))))
    await h.check()


@cocotb.test()
async def admin_beside_reads(dut):
    """Jobs, logs and registers while the host reads the whole channel: no read is harmed, zones that were erased or exchanged
    are blank and can be written again; what they held before is seen by older reads only, and never in the other zone."""
    h = await Host(dut, cfg_tr=300, cfg_tprog=500, cfg_ters=1500).power_up()
    await h.enable(wls=2)                                       # Zone Remapping wants wear levelling by the host
    planes, zones = range(0, NP, 2), NB // 2                    # a zone: two blocks of every plane
    keep, gone = rows(0, planes) + rows(1, planes), rows(NB - 2, planes, range(3)) + rows(NB - 1, planes, range(5))
    await fill(h, keep + gone)

    async def beside(job):
        """A command over the write address channel while the read ports are busy."""
        await h.play(h.spread([h.rng.choice(keep if k % 4 else gone) for k in range(1500)]), wait=False)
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
    # exchange the last two zones; with two zones only, this would be the one that is kept
    if zones > 2:
        a, b = zones - 1, zones - 2
        gone += rows(2 * b, planes, range(4)) + rows(2 * b + 1, planes, range(2))
        await fill(h, gone[-6 * len(planes):])
        t, got = await beside((0x08, 0, a | b << 16))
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
    assert all(int(c.beats[0][5], 16) >> 16 == 0x0704 for c in adm if c.addr == 0x00C20), "BUCC"
    await h.play(h.spread(gone + keep, style="any"))
    await h.check()
    # a stop does not wait for the end of a Secure Erase of the whole channel
    n, t = len(h.dies), h.now()
    assert await h.admin_w(0x03, 0b0100) == (0, 0)
    await h.cycles(3000)
    await h.stop()
    assert await h.rd("JOB") >> 28 == 3, "cut short"
    blank(range(NB), t)
    await h.enable()
    await h.until(h.d.run, 1, 1_000_000, "no start after the stop")
    h.opened()
    await h.play(h.spread(gone + keep))
    st = await h.check()
    erases = sum(l[0] == "E" for l in h.dies[n:])
    assert erases < NP * (NB + SPARES), f"{erases} erases: the whole channel"


@cocotb.test()
async def zones_under_reads(dut):
    """Two zones are exchanged while reads of both wait for their planes. A read shows what it asked for or "not written"
    (0x7), never the contents of the other zone."""
    if NB < 4:
        return
    h = await Host(dut, cfg_tr=1500, cfg_tprog=300, cfg_ters=600).power_up()
    await h.enable(wls=2)
    # one read alone: it waits behind another page of its plane, or is sensed, or on its way, when the zones are exchanged
    one, two, busy = page_of(0, 0, 5), page_of(2, 0, 5), page_of(0, 1, 5)
    for turn, wait in enumerate((1, 700, 1600, 2400, 3100)):
        await h.play(writes=h.unit(one, port=0, data=["1" * 128] * 64) + h.unit(busy, port=0) + h.unit(two, port=1, data=["2" * 128] * 64))
        await h.check()
        c = Read(1, 7, one << 12, 63)
        await h.play([Read(1, 6, busy << 12, 63), c], wait=False)
        await h.cycles(wait)
        t = h.now()
        got = await h.admin_w(0x08, 0, 0 | 1 << 16, port=turn & 3)
        assert got == (0, 0), f"Zone Remapping: {got}"
        for b, p in ((b, p) for b in range(4) for p in range(NP)):
            h.mem.erased(b << PL_LG | p, t, h.now())
        await h.finished()
        await h.check()
        assert c.t < t and {(b[4], b[5]) for b in c.beats} == {(OK, "1" * 128)}, "a read from before the exchange got something else"
    planes = sorted(h.rng.sample(range(NP), 5))
    pages = [page for b in range(4) for page in rows(b, planes, range(3))]          # blocks 0 to 3 are zones 0 and 1
    for turn in range(6):
        await fill(h, pages)
        await h.play(h.spread([h.rng.choice(pages) for _ in range(150)], style="any"), wait=False)
        await h.cycles(h.rng.randrange(2500))
        t = h.now()
        got = await h.admin_w(0x08, 0, 0 | 1 << 16, port=turn & 3)
        assert got == (0, 0), f"Zone Remapping: {got}"
        for b in range(4):
            for p in range(NP):
                h.mem.erased(b << PL_LG | p, t, h.now())
        late = h.spread(pages)                                                      # sent after the answer: nothing is left
        await h.finished()
        await h.play(late)
        st = await h.check()
    assert st[OK] > 1000 and st[ERASED] > 6 * 64 * len(pages), dict(st)


@cocotb.test()
async def block_counters(dut):
    """What the registers say about blocks is what the core dies have seen: how often a block was read since its last erase, whether
    that was too often, its erases, its next page; the erases of a zone, the average and the largest number. The numbers go with the
    physical blocks when zones are exchanged, and a stop with loss of power changes none of them."""
    h = await Host(dut, cfg_tr=150, cfg_tprog=300, cfg_ters=500).power_up()
    await h.enable(wls=2)
    rng, ahead, limit = h.rng, {}, 15                           # (block, plane) -> pages written since its last page 0
    every = [(b, p) for b in range(NB) for p in range(NP)]

    async def write(b, planes, n):
        await fill(h, rows(b, planes, range(n)))
        ahead.update({(b, p): n for p in planes})

    async def number(addr):
        if rng.random() < 0.7:
            return await h.access(addr)                         # over the sideband
        status, info, data = (await h.admin_r(0x20, addr, port=rng.randrange(4), user=2 | 4))[0]
        assert (status, info) == (0, 0), f"register {addr:x}: {status:x}/{info}"
        return data & 0xFFFFFFFF

    async def compare(what):
        await h.check()
        erased, read = Counter(), Counter()
        for l in h.dies:
            x = int(l[2]) >> PL_LG + BLK_LG, int(l[2]) & NP - 1
            if l[0] == "E":
                erased[x] += 1
                read[x] = 0
            elif l[0] == "S":
                read[x] += 1
        erased = Counter({x: n for x, n in erased.items() if x[0] < NB + SPARES})          # not the block of the tables
        worn = {e: erased[h.phys[e], e[1]] for e in every}
        for b, p in every:
            at, x = 0x10000 + 8 * (b << PL_LG | p), (h.phys[b, p], p)
            low, high = await number(at), await number(at + 4)
            blank = ahead[b, p] == 0
            want = (read[x], 0, 0, 0, int(read[x] > limit and not blank), int(blank), 0, 0, worn[b, p], ahead[b, p])
            got = (low & 0xFFFFF, low >> 24 & 3, low >> 26 & 1, low >> 27 & 1, low >> 28 & 1, low >> 29 & 1, low >> 30 & 1, low >> 31,
                   high & 0xFFFF, high >> 16)
            assert got == want, f"{what}: block {b} of plane {p}, reads lost busy keep over blank failed retired cycles next: {got}, not {want}"
        for z in range(NB // 2):
            n = sum(worn[b, p] for b in (2 * z, 2 * z + 1) for p in range(NP))
            assert await number(0x400 + 4 * z) == n, f"{what}: erases of zone {z}, {n} expected"
        got = await number(0x148), await h.rd("PECNOW")
        assert got == (sum(erased.values()) // (NP * (NB + SPARES)), max(erased.values())), f"{what}: average and maximum {got}"
        return sum(read[h.phys[e], e[1]] > limit for e in every if ahead[e]), got
    for b in range(NB):
        await write(b, range(NP), 2)
    for k in range(30):
        await write(rng.randrange(NB) if k % 3 else 0, rng.sample(range(NP), 5), rng.randrange(1, 4))       # zone 0 more than the others
    await compare("written")
    await h.wr("RDLIM", limit)
    h.soft = (CECC,)                                            # 0x5 info 1: read too often
    often = [(b, p) for p in rng.sample(range(NP), 4) for b in rng.sample(range(NB), 2)]
    for k in range(80):                                         # two blocks of a plane in turn: their pages leave the buffers in between
        await h.play([Read(p & 3, 0, page_of(b, rng.randrange(ahead[b, p]), p) << 12, 63) for b, p in often[k & 1::2] + rng.sample(every, 3)])
    over, _ = await compare("read")
    assert over >= 3, f"{over} blocks read too often"
    b, p = often[0]
    await write(b, [p], 1)                                      # written anew: its reads count from 0
    await compare("written anew")
    t = h.now()
    assert await h.admin_w(0x08, 0, 0 | 1 << 16) == (0, 0), "Zone Remapping"
    h.phys.update({(b, p): h.phys[b ^ 2, p] for b in range(4) for p in range(NP)})
    for b, p in ((b, p) for b in range(4) for p in range(NP)):
        h.mem.erased(b << PL_LG | p, t, h.now())
        ahead[b, p] = 0
    await compare("zones exchanged")
    for b in range(1, 4):
        await write(b, rng.sample(range(NP), 6), 2)
    _, numbers = await compare("before the stop")
    assert numbers[0] >= 1, numbers
    s = await health(h)
    assert (s["average"], s["pec_max"]) == numbers and s["cycles"] == s["erases"] and s["lost"] == s["blocks"] == 0 and s["spare"] == SPARES, s
    assert abs(s["us"] - h.now() // 1000) < 10, f"{s['us']} us of life at {h.now()} ns"
    await h.stop()
    await h.power_off()
    await h.power_on()
    await h.enable(wls=2)
    h.opened()
    assert (await compare("after the loss of power"))[1] == numbers
    now = await h.smart()
    assert all(now[k] == s[k] for k in ("average", "pec_max", "cycles", "blocks", "spare")), f"{now}, before {s}"
    assert not any(now[k] for k in ("read", "retried", "lost", "programs", "erases", "prog_failed", "erase_failed")), f"after a power-up: {now}"


@cocotb.test()
async def exchange_cut_short(dut):
    """The link is lost, a reset comes or the host stops the channel in the middle of an exchange of two zones, while reads of both
    wait. Everything goes on afterwards, and every block has its own contents as a whole or none, never those of the other zone."""
    if NB < 4:
        return
    h = await Host(dut, cfg_tr=1200, cfg_tprog=300, cfg_ters=600).power_up()
    await h.enable(wls=2)
    planes = sorted(h.rng.sample(range(NP), 4))
    pages = [page for b in range(4) for page in rows(b, planes, range(2))]          # blocks 0 to 3 are zones 0 and 1
    fate, hit = Counter(), 0
    for turn in range(15):
        cut = ("link", "reset", "stop")[turn % 3]
        await fill(h, pages)
        t = h.now()
        swap = Write(turn & 3, 0x3FFF, 0x08, [f"{1 << 16:0128x}"], user=2, gap=h.rng.randrange(1200))
        await h.play(h.spread([h.rng.choice(pages) for _ in range(120)], style="any", gap=60), [swap], wait=False)
        await h.cycles(1200 + h.rng.randrange(7000))
        hit += await h.rd("JOB") >> 30 & 1                      # the exchange is under way
        if cut == "link":
            await h.set(flush=1)
            await h.cycles(h.rng.choice((1, 30)))
            await h.set(flush=0)
            await h.until(h.d.flushing, 0, 200_000, "the channel does not get rid of the old commands")
        elif cut == "reset":
            h.closed.append([h.now(), ref.FAR, BUSY])
            await h.reset(cycles=h.rng.randrange(2, 40))
            await h.enable(wls=2)
            h.opened()
        else:
            await h.stop()
            await h.finished()
            await h.enable(wls=2)
            await h.ready()
            h.opened()
        for _ in range(500):
            if not await h.rd("JOB") >> 30 & 1:
                break
            await h.cycles(200)
        else:
            raise AssertionError(f"after {cut}: the exchange does not end")
        end, look = h.now(), h.spread(pages)
        await h.play(look)
        await h.flushed()
        h.log.step()
        for x in (b << PL_LG | p for b in range(4) for p in planes):
            seen = {beat[4] for c in look if h.mem.split(c.addr >> 12)[0] == x for beat in c.beats}
            assert seen in ({OK}, {ERASED}), f"after {cut}: block {x:x} shows {seen}"
            if seen == {ERASED}:
                h.mem.erased(x, t, end)
            assert swap.status is None or (swap.status == 0) == (seen == {ERASED}), \
                f"after {cut}: block {x:x} {seen}, answer {swap.status:x}/{swap.info}"
            fate[cut, "blank" if seen == {ERASED} else "kept"] += 1
        await h.check()
    dut._log.info(f"{hit} of 15 cuts fell into an exchange; blocks afterwards: {dict(fate)}")
    assert hit >= 5 and {k for _, k in fate} == {"blank", "kept"}, (hit, dict(fate))


@cocotb.test()
async def wrong_level(dut):
    """Up to 3 cells in 100 are wrong. The code notices a word with 7 wrong cells and more, but for one in about 47,600, which it takes
    for another word. First the host repeats failed reads itself (RETRY_HOST = 1), and only the first stage is bad: if one word of a
    page fails every beat of it has to say "again" (0x6), and at the next stage all is well. What is left is a page in which no word
    fails but such a one, at worst one in 290,000 (calculated, at 1 wrong cell in 217).
    Then no stage can read the pages: at the last one every beat has its own status, one with a good status can be wrong, and
    the 0x4 of another beat of the page says so."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=600, cfg_ters=1500).power_up()
    await h.enable()
    pages = rows(0, pages=range(3))                             # one more per plane than it has buffers
    await fill(h, pages)
    right = {page: h.mem.was[page][-1].what for page in pages}

    async def look(rdcfg, rate):
        """Reads all pages once. For each: the set of (status, info) of its beats, and the beats that look good and are wrong."""
        await h.wr("RDCFG", rdcfg)
        await h.set(cfg_rber=int(rate * 2**32))
        cmds = h.spread(pages)
        await h.play(cmds)
        await h.flushed()
        h.log.step()
        h.log.reads.clear()
        out = []
        for c in cmds:
            what = right[c.addr >> 12]
            assert all(b[4] in (OK, CECC) or b[5] == ref.ZERO for b in c.beats), f"data beside a bad status, {c}"
            out.append(({(b[4], b[3]) for b in c.beats}, [k for k, b in enumerate(c.beats) if b[4] in (OK, CECC) and b[5] != what[k]]))
        return out

    rounds = int(os.environ.get("ROUNDS", 40))
    failed, good, wrong = 0, 0, 0
    for turn in range(rounds):
        # without and with the advice to refresh (0x5)
        for codes, false in await look(0x731 if turn & 1 else 0x531, (0.03, 0.01, 0.005)[turn % 3]):
            assert codes == {(RETRY, 1)} or {c for c, _ in codes} <= {OK, CECC}, f"a page with the codes {codes}"
            failed += codes == {(RETRY, 1)}
            good   += codes != {(RETRY, 1)}
            wrong  += len(false)
    dut._log.info(f"the host repeats: {failed} pages failed, {good} are good, {wrong} wrong beats among these")
    assert min(failed, good) > 100 and wrong < 2, (failed, good, wrong)
    await h.set(cfg_rber=0)
    again = h.spread(pages)
    for c in again:
        c.user = 1 << 6
    await h.play(again)
    st = await h.check()
    assert st[OK] == 64 * len(pages), dict(st)
    beats = wrong = 0
    for _ in range(rounds // 4):
        for codes, false in await look(0x530, 0.03):
            assert UECC in {c for c, _ in codes} <= {OK, CECC, UECC}, f"a page with the codes {codes}"
            beats += 64
            wrong += len(false)
    dut._log.info(f"no stage can read them: 0x4 in every page, {beats} beats, {wrong} of them wrong with a good status")


@cocotb.test()
async def new_contents_under_reads(dut):
    """Blocks get other contents again and again while the host reads them all the time, with KEEP and without, with wear levelling by
    the stack and by the host: what a beat shows was in the page at some time between its command and its answer."""
    h = await Host(dut, cfg_tr=150, cfg_tprog=300, cfg_ters=500, cfg_rber=int(3e-4 * 2**32)).power_up()
    await h.enable()
    h.soft = (CECC,)
    pages = rows(1, (3, 4, 7))                                  # planes 3 and 7 share a sense port
    await fill(h, pages)
    for keep, wls in ((1, 1), (0, 1), (0, 2), (1, 2)):
        await h.enable(wls=wls)
        await h.wr("BLKCFG", 0x20 | keep)
        h.mem.keep = bool(keep)
        h.stat.clear()
        await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3)], wait=False)
        while int(h.d.busy_w.value):
            await h.play(h.spread([h.rng.choice(pages) for _ in range(300)], style="any"), wait=False)
            await h.finished(writes=False)
        await h.finished()
        await h.play(h.spread(pages))
        st = await h.check()
        assert st[OK] > 3000 and (not st[ERASED] if keep else st[ERASED]), (keep, wls, dict(st))
    # a rewrite with KEEP that is begun again: the contents from before it come back until each page is there once more
    await fill(h, pages[:4 * 3])
    await fill(h, pages[:2 * 3])
    await h.play(h.spread(pages))
    await h.check()


@cocotb.test()
async def erase_under_reads(dut):
    """Secure Erase of a zone while the host goes on reading it, half of it in the middle of a rewrite with KEEP; at once new
    contents are written. Every read is answered, and nothing old comes after the end of the job."""
    h = await Host(dut, cfg_tr=250, cfg_tprog=300, cfg_ters=150).power_up()
    await h.enable()
    await h.wr("BLKCFG", 0x21)
    b, planes = NB - 2, (2, 5, 6)                               # the last zone
    pages = rows(b, planes) + rows(b + 1, planes, range(6))
    await fill(h, pages)
    h.mem.keep = True
    await fill(h, rows(b, planes, range(5)))                    # these blocks consist of two physical ones now
    for turn in range(2):
        await h.play(h.spread([h.rng.choice(pages) for _ in range(500)], style="any"), wait=False)
        t = h.now()
        assert await h.admin_w(0x03, 0b0110, 1 << b // 2) == (0, 0)
        while await h.rd("JOB") >> 28 & 3 == 1:
            await h.finished(writes=False)
            await h.play(h.spread([h.rng.choice(pages) for _ in range(60)], style="any"), wait=False)
        assert await h.rd("JOB") >> 28 == 2, "all blocks are erased"
        await h.finished(writes=False)
        for x in (b, b + 1):
            for p in range(NP):
                h.mem.erased(x << PL_LG | p, t, h.now())
        await h.play(h.spread([h.rng.choice(pages) for _ in range(200)], style="any"), wait=False)
        await h.finished()
        st = await h.check()
        assert st[ERASED], dict(st)
        await fill(h, pages)
        await h.play(h.spread(pages))
        await h.check()
