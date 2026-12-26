"""Does a page that moves to another block while its read is being repeated keep the read level of the old place? (NEW-RD-1)"""
import os
from collections import Counter

import cocotb

import ref_top as ref
from host import BLK_LG, NB, NP, PAGES, PL_LG, Host, Read
from ref_top import ERASED, OK, PENDW, RETRY, UECC

PLANE = int(os.environ.get("PLANE", 5))


def page_of(block, n, plane):
    return block << PL_LG + BLK_LG | n << PL_LG | plane


def dies(h, since):
    """(S sense, P program, E erase; physical block, page, level or `failed`) of what the core dies did on this plane."""
    out = []
    for l in h.dies[since:]:
        page = int(l[2])
        if l[0] in "SPE" and page & NP - 1 == PLANE:
            out.append(f"{l[0]} block {page >> PL_LG + BLK_LG} page {page >> PL_LG & PAGES - 1} " + (f"level {l[3]}" if l[0] == "S" else f"failed {l[3]}"))
    return out


async def begin(dut, keep=1, **cfg):
    h = await Host(dut, **{**dict(cfg_tr=300, cfg_tprog=500, cfg_ters=800), **cfg}).power_up()
    await h.enable(wls=int(os.environ.get("WLS", 1)))
    await h.tables_saved()
    dut._log.info(f"RDCFG {await h.rd('RDCFG'):x}, BLKCFG {await h.rd('BLKCFG'):x} as after a reset")
    await h.wr("BLKCFG", 0x20 | keep)                           # LOST_LIMIT 2 as after reset
    h.mem.keep = bool(keep)
    return h


def write(h, block, pages, port=0):
    """The pages of a block with the contents they have, or new ones."""
    w = []
    for n in pages:
        have = h.mem.was[page_of(block, n, PLANE)][-1].what
        w += h.unit(page_of(block, n, PLANE), port=port, data=have if isinstance(have, list) else None)
    return w


async def out_of_buffers(h, *pages):
    """Two other pages of the plane, so that the next read of a page is sensed again."""
    await h.play([Read(1, 9, page_of(1, k, PLANE) << 12, 63) for k in pages])


async def lost_in(h, block):
    """Lost pages that the channel has counted for the physical block behind this block of the host."""
    return await h.access(0x10000 + 8 * (block << PL_LG | PLANE)) >> 24 & 3


async def look(h, name, n, wait=None, user=0, wpage=None):
    """A read of page n of block 1; `wait` cycles later the page is written again with the same data. Returns {(status, info): beats}, right data?"""
    right = h.mem.was[page_of(1, n, PLANE)][-1].what
    since = len(h.dies)
    w = write(h, 1, [n if wpage is None else wpage]) if wait is not None else []
    for c in w[:1]:
        c.gap = wait
    c = Read(1, 7, page_of(1, n, PLANE) << 12, 63, user=user)
    await h.play([c], w)
    await h.flushed()
    h.log.step()
    h.dies += h.nand()
    codes = Counter((b[4], b[3]) for b in c.beats)
    good = all(b[5] == right[k] for k, b in enumerate(c.beats))
    h.d._log.info(f"{name}: accepted {c.t}, answered {c.beats[0][0]}..{c.beats[-1][0]}, (status, info): beats {dict(codes)}, data right: {good}")
    for x in dies(h, since):
        h.d._log.info(f"    {x}")
    return dict(codes), good


GOOD = {(OK, 0): 64}


@cocotb.test()
async def level_kept(dut):
    """Old place readable at level 3 only (the last one that is allowed after a reset), new place at level 1 only: a read that began
    before the page moved needs level 3 there or level 1 here."""
    h = await begin(dut)
    n, wait = 5, int(os.environ.get("WAIT", 600))
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    await h.back(5, x, n, PLANE, data=3)
    first = await look(h, "1. page at its old place, nobody writes", n)
    assert first == (GOOD, True), first
    await out_of_buffers(h, 8, 9)
    await h.play(writes=write(h, 1, range(n)))                  # the rewrite with the same data, up to the page before
    await h.check()
    y = h.phys[1, PLANE]
    assert y != x, "the rewrite went to the same block"
    await h.back(5, y, n, PLANE, data=1)
    dut._log.info(f"plane {PLANE}, block 1 of the host: old place block {x}, new place block {y}; lost pages counted {await lost_in(h, 1)}")
    got = await look(h, f"2. the page moves: its write comes {wait} cycles after the read", n, wait)
    if not os.environ.get("ATONCE"):
        lost = await lost_in(h, 1)
        await out_of_buffers(h, 8, 9)
    again = await look(h, "3. the same read once more, the page is at its new place", n)
    lost = await lost_in(h, 1)
    dut._log.info(f"lost pages counted for block {y}: {lost}; lost pages in the smart log: {(await h.smart())['lost']}; error log (kind, code, info, level, "
                  f"physical block, page): {await h.errors()}")
    assert again == (GOOD, True), again
    assert got == (GOOD, True), f"a page that is readable at both places was answered with {got[0]}"


@cocotb.test()
async def without_keep(dut):
    """BLKCFG as after a reset, KEEP = 0: the host writes the block anew from page 0 while a read of its page 5 is between two levels.
    The page is gone then. Is that told as 0x7 (erased), or as a lost page of the new block?"""
    h = await begin(dut, keep=0)
    n, wait = 5, int(os.environ.get("WAIT", 600))
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    await h.back(5, x, n, PLANE, data=3)
    first = await look(h, "1. nobody writes", n)
    assert first == (GOOD, True), first
    await out_of_buffers(h, 8, 9)
    got = await look(h, f"2. page 0 is written {wait} cycles after the read", n, wait, wpage=0)
    lost = await lost_in(h, 1)
    again = await look(h, "3. the same read once more", n)
    dut._log.info(f"old block {x}, new block {h.phys[1, PLANE]}: {lost} lost pages counted for the new one, smart log lost {(await h.smart())['lost']}, "
                  f"error log {await h.errors()}")
    assert lost == 0, f"a loss was booked on the new block; the read was answered with {got[0]}, later reads with {again[0]}"


@cocotb.test()
async def false_losses(dut):
    """The same for two pages: the new block has done nothing wrong. Is it given up at the next rewrite?"""
    h = await begin(dut)
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    for n in (5, 7):
        await h.back(5, x, n, PLANE, data=3)
    await h.play(writes=write(h, 1, range(5)))
    await h.check()
    y = h.phys[1, PLANE]
    for n in (5, 7):
        await h.back(5, y, n, PLANE, data=1)
    codes = []
    for n in (5, 7):
        codes.append(await look(h, f"page {n} moves", n, 600))
        await h.play(writes=write(h, 1, [n + 1]))
    await h.play(writes=write(h, 1, range(9, PAGES)))
    dut._log.info(f"block {y}: {await lost_in(h, 1)} lost pages counted; physical blocks out of use {await h.rd('BLOCKS') >> 16}, SPARE {await h.rd('SPARE')}")
    await h.play([Read(1, 9, page_of(1, k, PLANE) << 12, 63) for k in range(PAGES)])
    h.log.step()
    st = Counter(b[4] for c in h.log.reads[-PAGES:] for b in c.beats)
    dut._log.info(f"all pages of the block read once more: beats by status {dict(st)}")
    h.log.reads.clear()
    for k in range(3):                                          # the next refresh of this block
        await h.play(writes=write(h, 1, range(PAGES)))
        dut._log.info(f"after rewrite {k + 1}: physical blocks out of use {await h.rd('BLOCKS') >> 16}, SPARE {await h.rd('SPARE')}")
    assert await h.rd("BLOCKS") >> 16 == 0, f"a good block was given up; the reads had said {codes}"


@cocotb.test()
async def swap_waits(dut):
    """A read is being repeated when two zones are to be exchanged: does the exchange wait for the end of the read?"""
    h = await begin(dut, keep=0)
    await h.enable(wls=2)
    n = 5
    for b in (1, 3):
        await h.play(writes=write(h, b, range(n + 1)))
    await h.check()
    await h.back(5, h.phys[1, PLANE], n, PLANE, data=3)
    for wait in (30, 330, 500, 700, 800, 1000, 1300, 1500):     # before, between and behind the senses of the read
        await out_of_buffers(h, 0, 1)
        right = h.mem.was[page_of(1, n, PLANE)][-1].what
        c, since = Read(1, 7, page_of(1, n, PLANE) << 12, 63), len(h.dies)
        await h.play([c], wait=False)
        await h.cycles(wait)
        t = h.now()
        got = await h.admin_w(0x08, 0, 0 | 1 << 16)
        end = h.now()
        await h.finished()
        await h.flushed()
        h.log.step()
        h.dies += h.nand()
        codes = Counter((b[4], b[3]) for b in c.beats)
        good = all(b[5] == right[k] for k, b in enumerate(c.beats))
        dut._log.info(f"exchange asked for {t - c.t} cycles after the read: read answered {c.beats[0][0] - c.t}..{c.beats[-1][0] - c.t}, {dict(codes)}, "
                      f"right {good}; exchange answered {end - c.t} with {got}; {dies(h, since)}")
        assert got == (0, 0) and codes == GOOD and good
        h.phys[1, PLANE], h.phys[3, PLANE] = h.phys[3, PLANE], h.phys[1, PLANE]
        for b in range(4):
            for p in range(NP):
                h.mem.erased(b << PL_LG | p, t, end)
        h.log.reads.clear()
        await h.back(5, h.phys[3, PLANE], n, PLANE, data=0)
        for b in (1, 3):
            await h.play(writes=write(h, b, range(n + 1)))
        await h.check()
        await h.back(5, h.phys[1, PLANE], n, PLANE, data=3)


@cocotb.test()
async def host_repeats(dut):
    """RETRY_HOST = 1: the host asks for the next level itself, and between two of its reads it has written the page again."""
    h = await begin(dut)
    await h.wr("RDCFG", 0x531)
    n = 5
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    await h.back(5, h.phys[1, PLANE], n, PLANE, data=3)
    await h.play(writes=write(h, 1, range(n)))
    await h.check()
    await h.back(5, h.phys[1, PLANE], n, PLANE, data=1)
    stage, seen = 0, []
    for k in range(8):
        codes, good = await look(h, f"stage {stage}", n, user=stage << 6)
        seen.append((stage, codes, good))
        (st, info), = codes if len(codes) == 1 else [max(codes)]
        if k == 1:
            await h.play(writes=write(h, 1, [n]))               # the page moves now, the host knows when that is over
            dut._log.info("page written again, answered")
        if st != RETRY:
            break
        stage = info
    dut._log.info(f"stages and answers: {seen}")


async def newest(h, since):
    """Physical block of the last page 0 that was programmed in this plane since that line of the log of the core dies."""
    await h.flushed()
    h.dies += h.nand()
    return [int(l[2]) >> PL_LG + BLK_LG for l in h.dies[since:] if l[0] == "P" and int(l[2]) & NP - 1 == PLANE and not int(l[2]) >> PL_LG & PAGES - 1][-1]


@cocotb.test()
async def arrival(dut):
    """The usual case of a refresh: the copy of a page that is there needs read level 1, the copy that is being written can be read at level 0
    and at no other. One read of each page, a little before or after its write arrives. Which of them are answered with 0x4?"""
    h = await begin(dut)
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x, tprog = h.phys[1, PLANE], h.cfg["cfg_tprog"]
    first, last, step = (int(v) for v in os.environ.get("GAPS", "-1700,1300,100").split(","))
    gaps, rows_ = list(range(first, last + 1, step)), []
    while gaps:
        now, gaps = gaps[:PAGES - 1], gaps[PAGES - 1:]
        for n in range(1, PAGES):
            await h.back(5, x, n, PLANE, data=1)
        since = len(h.dies)
        await h.play(writes=write(h, 1, [0]))
        y = await newest(h, since)
        for n in range(1, PAGES):
            await h.back(5, y, n, PLANE, data=8)
        for n, gap in enumerate(now, 1):
            right = h.mem.was[page_of(1, n, PLANE)][-1].what
            since = len(h.dies)
            w = write(h, 1, [n])
            c = Read(1, 7, page_of(1, n, PLANE) << 12, 63, gap=max(gap, 0))
            w[0].gap = max(-gap, 0)
            await h.play([c], w)
            await h.flushed()
            h.log.step()
            h.dies += h.nand()
            codes = Counter((b[4], b[3]) for b in c.beats)
            good = all(b[5] == right[k] for k, b in enumerate(c.beats))
            what = " ".join({"S": f"{'old' if int(l[2]) >> PL_LG + BLK_LG == x else 'new'}{l[3]}", "P": "PROG"}.get(l[0], l[0])
                            for l in h.dies[since:] if int(l[2]) & NP - 1 == PLANE and int(l[2]) >> PL_LG & PAGES - 1 == n)
            rows_.append((gap, dict(codes), good))
            dut._log.info(f"read {gap:5} cycles after the write: {dict(codes)}, right {good}; answered {c.beats[0][0] - c.t} cycles after it was accepted; {what}")
        for n in range(len(now) + 1, PAGES):
            await h.play(writes=write(h, 1, [n]))
        await h.play([Read(1, 9, page_of(1, k, PLANE) << 12, 63) for k in range(PAGES)])        # all is over: every page is good at its new place
        await h.flushed()
        h.log.step()
        after = [c for c in h.log.reads if len(c.beats) == c.len + 1][-PAGES:]
        assert all(b[4] == OK for c in after for b in c.beats) and len(after) == PAGES, "a page at its new place cannot be read"
        h.log.reads.clear()
        x = y
    lost = [g for g, codes, good in rows_ if any(k[0] == UECC for k in codes)]
    dut._log.info(f"{len(lost)} of {len(rows_)} reads were answered with 0x4 although the page could be read at both places all the time, tPROG {tprog}: {lost}")
    assert not lost


@cocotb.test()
async def refresh_moved(dut):
    """Random reads while a block of every plane is written again with the data it holds (KEEP). Of 1,000 pages SHIFT need another level than 0,
    one of 1 to 3, and four levels are allowed: so every page can be read at every moment. How many reads get 0x4?"""
    h = await Host(dut, cfg_tr=200, cfg_tprog=int(os.environ.get("TPROG", 800)), cfg_ters=2000).power_up()
    await h.enable()
    await h.tables_saved()
    await h.wr("BLKCFG", 0x21)
    h.mem.keep = True
    await h.set(cfg_shift_pm=int(os.environ.get("SHIFT", 300)), cfg_shift_max=3)
    pages = [page_of(1, n, p) for n in range(PAGES) for p in range(NP)]
    await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3)])
    await h.check()
    have = {page: h.mem.was[page][-1].what for page in pages}

    async def count(name):
        await h.flushed()
        h.log.step()
        n = Counter()
        for c in h.log.reads:
            if len(c.beats) != c.len + 1:
                continue
            page, first = c.addr >> 12, c.addr >> 6 & 63
            if c.user & 3 == 2 or page not in have:             # ADMIN commands
                continue
            codes = {b[4] for b in c.beats}
            n["reads"] += 1
            n["with 0x4"] += UECC in codes
            n["with another error"] += bool(codes - {OK, UECC})
            n["wrong data without an error"] += any(b[4] == OK and b[5] != have[page][first + k] for k, b in enumerate(c.beats))
        h.log.reads = [c for c in h.log.reads if len(c.beats) != c.len + 1]
        dut._log.info(f"{name}: {dict(n)}; smart log lost {(await h.smart())['lost']}")
        return n
    await h.play(h.spread(pages))
    before = await count("nobody writes, every page once")
    total = Counter()
    for k in range(int(os.environ.get("ROUNDS", 4))):
        await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3, data=have[page])], wait=False)
        while int(h.d.busy_w.value):
            await h.play(h.spread([h.rng.choice(pages) for _ in range(200)], style="any"), wait=False)
            await h.finished(writes=False)
        await h.finished()
        total += await count(f"rewrite {k + 1} beside reads")
        await h.play(h.spread(pages))
        after = await count("nobody writes, every page once")
        assert not after["with 0x4"], after
        dut._log.info(f"physical blocks out of use {await h.rd('BLOCKS') >> 16}, SPARE {await h.rd('SPARE')}")
    assert not before["with 0x4"] and not total["with 0x4"], (dict(before), dict(total))


@cocotb.test()
async def two_wait(dut):
    """The old copy of page 6 needs level 1, its new copy can be read at level 0 and at no other. While page 5 is being programmed two reads
    of this plane come, first of page 9, then of page 6, and behind them the write of page 6. Between two programs one sense of a waiting
    read has its turn, that of page 9. So the read of page 6 begins when page 6 has just been programmed."""
    h = await begin(dut)
    await h.play(writes=write(h, 1, range(PAGES)))
    await h.check()
    x = h.phys[1, PLANE]
    await h.back(5, x, 6, PLANE, data=1)
    control = await look(h, "nobody writes", 6)
    assert control == (GOOD, True), control
    await out_of_buffers(h, 12, 13)
    since = len(h.dies)
    await h.play(writes=write(h, 1, range(5)))
    y = await newest(h, since)
    await h.back(5, y, 6, PLANE, data=8)
    right, since = h.mem.was[page_of(1, 6, PLANE)][-1].what, len(h.dies)
    w = write(h, 1, [5]) + write(h, 1, [6])
    w[1].gap = int(os.environ.get("BEHIND", 400))
    r = [Read(1, 8, page_of(1, 9, PLANE) << 12, 63, gap=300), Read(1, 7, page_of(1, 6, PLANE) << 12, 63, gap=20)]
    await h.play(r, w)
    await h.flushed()
    h.log.step()
    h.dies += h.nand()
    for c, n in zip(r, (9, 6)):
        dut._log.info(f"page {n}: accepted {c.t - w[0].t} cycles after the write of page 5, answered {c.beats[0][0] - w[0].t}..{c.beats[-1][0] - w[0].t}, "
                      f"(status, info): beats {dict(Counter((b[4], b[3]) for b in c.beats))}")
    dut._log.info(f"write of page 6 accepted {w[1].t - w[0].t} cycles after that of page 5; old place block {x}, new place block {y}")
    for l in dies(h, since):
        dut._log.info(f"    {l}")
    codes = dict(Counter((b[4], b[3]) for b in r[1].beats))
    await out_of_buffers(h, 12, 13)
    again = await look(h, "the same read once more", 6)
    assert again == (GOOD, True), again
    assert codes == GOOD and all(b[5] == right[k] for k, b in enumerate(r[1].beats)), codes
