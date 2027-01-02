"""Flash care, copies, lost pages and the start of the base dies on the whole tile: the program sw/ctl, the real registers of the copy commands (dma_regs behind reg_cdc) with their windows, the real chain to the links; DMA,
flash and base die are models (sim_port.py, nodes.py). The same rules as in fw_care.py, which runs many more cases on the virtual controller. Started by run.py care.
The times of a program and an erase are shortened: the test writes the two registers itself, through the probe; the program leaves them alone. `rewrite` takes the program for blocks of 16 pages (sw/ctl/build.py):
two superblocks of 1,024 pages need more than ten million cycles."""
import os

import cocotb

import rig
from packets import KIND
from rig import AT, CARE, E, LIST, WINDOW, packets_of, same
from tables import m4
from test_firmware import begin, dut_seed, note

T_PROG = 0x30000050                     # register of the DMA, T_ERASE is the next one
SLOW = dict(tile=(100, 900), vec=(50, 500), eng_layer=(2000, 4000), end=(16000, 20000))


async def make(dut, die=0, prog=2, erase=20, window=60000, lead=1000, share=255, times=SLOW, **k):
    g = await begin(dut, die, times=times, **k)
    g.t = m4(1, dut_seed(), care=True, window=window, lead=lead, share=share)
    g.t.setup = rig.zero_all()
    e = await g.b.j.mem_write(T_PROG, [prog, erase])
    assert e == 0 and (int(dut.cfg_t_prog.value), int(dut.cfg_t_erase.value)) == (prog, erase), f"the registers of the times cannot be written: error {e}"
    return g


async def want(g, c, b):
    n = g.box("done")
    await g.command(rig.WANT, c, b)
    await g.until(lambda: g.box("done") == n + 1, 600000, "a wish")


async def play_until(g, done, limit=1500000):
    n = g.box("done")
    await g.play(g.t, 0, care=1, wait=False)
    await g.until(lambda: g.box("done") > n or done(), limit, "flash care", 200)
    ok = done()
    g.b.poke(AT["stop"], 1)
    await g.until(lambda: g.box("done") > n, 600000, "stop", 200)
    return ok


@cocotb.test()
async def rewrite(dut):
    """Two wishes, one of each stack, one from the counters of a link and one from the engine; a program fails, a page cannot be read: both blocks (of 16 pages) are written again in all other planes with the same contents, only in windows; exactly the
    records of the table go out beside it. Times of a copy command."""
    g = await make(dut, short=True)
    r = g.r
    jobs = [(r.randrange(16), r.randrange(64)), (16 + r.randrange(16), r.randrange(64))]
    (c0, b0), (c1, b1) = jobs
    g.dma.flash[c0].fail_at[r.randrange(128), b0, r.choice([0, 5, 15])] = 1
    lost, page = r.randrange(128), int(os.environ.get("PAGE", r.choice([0, 5, 14])))
    g.dma.flash[c1].lost.add((lost, b1, page))
    g.links[0].wants(c0, r.randrange(4), b0 << 15 | r.randrange(1 << 15))
    g.senders.send(0, 8, 5, [b1 << 15 | r.randrange(1 << 15) | (c1 & 15) << 24, 0], delay=5000)
    w0, t0 = int(dut.awake.value), g.P.now
    ok = await play_until(g, lambda: g.box("blocks") >= 2 or g.dma.bad_items)
    assert not g.dma.bad_items, f"the program gave a list with items that no DMA can take: {g.dma.bad_items[:3]}"
    assert ok, (g.box("behind"), g.faults())
    assert min(g.dma.flash[c0].redone[p, b0] for p in range(128)) == 1
    left = [p for p in range(128) if not g.dma.flash[c1].redone[p, b1]]
    assert left == [lost], left
    assert g.lost_pages() == [c1 << 27 | (lost & 3) << 22 | b1 << 15 | page << 5 | lost >> 2], [hex(x) for x in g.lost_pages()]
    n = g.box("step")
    same([p for _, p in g.sent], packets_of(g.t, range(n)), "beside the care")
    note(dut, f"care: 2 superblocks in {n} steps, {g.dma.programs} pages written, {g.box('redone')} planes twice; {g.P.now - t0} cycles, the core was awake in {int(dut.awake.value) - w0}; {len(g.dma.log)} commands, {g.chain.count} accesses to the links")
    acc = [x[2:] for s in (0, 1) for x in g.links[s].access]
    assert acc.count((0x37C, 4)) == 2, acc
    g.good(None)
    assert all(x[0] == E["flash"] for x in g.faults()), g.faults()


@cocotb.test()
async def lost_page(dut):
    """A page of the stream is lost, on both ways at once: the step is played again, the page counts once."""
    g = await make(dut, die=1, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=(2000, 4000), end=(4000, 5000)))
    c, page, lane, hit = g.r.randrange(16), g.r.getrandbits(21), g.r.randrange(4), [0]

    def start(node, v):
        hit[0] += 1
        if hit[0] == 3:                                                     # second step
            g.senders.send(0, 8, 1, [page | lane << 22 | c << 24 | 4 << 28, 1 << 10], delay=200)
            g.links[1].page_lost(c, lane, page)
    g.nodes.on_start.append(start)
    assert await g.play(g.t, 4, care=1) == 0, g.faults()
    assert (g.box("good"), g.box("repeated"), g.box("lost"), g.box("step")) == (4, 1, 1, 5), g.faults()
    same([p for _, p in g.sent], packets_of(g.t, range(5)), "lost page")
    assert g.lost_pages() == [(16 + c) << 27 | lane << 22 | page]
    note(dut, "lost page: step played again, page named once")
    g.good(None)


@cocotb.test()
async def loading(dut):
    """Long copies in both directions for several channels: everything arrives; time of a command."""
    g = await make(dut)
    r = g.r
    items, word = [], [0x100] * 32
    for i in range(10):
        c, wr = r.randrange(4) * 9, i & 1
        n, first = (r.randrange(1, 6) * 128, r.randrange(64) << 17) if wr else (r.randrange(1, 300), r.randrange(1 << 20))
        items.append((c, wr, first, word[c], n))
        if wr:
            for k in range(n): g.dma.mem[c][word[c] + 16 * k] = g.dma.flash[c].content(first + k & 127, first + k >> 17 & 63, first + k >> 7 & 1023)
        word[c] += 16 * n
    img = b"".join((c | wr << 24).to_bytes(4, "little") + ((f >> 2) | (f & 3) << 22).to_bytes(4, "little") + w.to_bytes(4, "little") + n.to_bytes(4, "little") for c, wr, f, w, n in items)
    g.b.hbm.write(0, 0, LIST // 64, img + bytes(-len(img) % 64))
    n0, t0 = g.box("done"), g.P.now
    await g.command(rig.LOAD, WINDOW | LIST, 0, len(items))
    await g.until(lambda: g.box("done") == n0 + 1, 3000000, "load", 100)
    assert g.box("result") == 0, g.faults()
    for c, wr, first, w, n in items:
        for k in range(n):
            if not wr: assert g.dma.mem[c].get(w + 16 * k) == g.dma.flash[c].content(first + k & 127, first + k >> 17 & 63, first + k >> 7 & 1023), (c, k)
    assert g.dma.programs == sum(n for _, wr, _, _, n in items if wr)
    note(dut, f"load: {len(items)} copies, {sum(x[4] for x in items)} pages in {g.P.now - t0} cycles")
    g.good()


@cocotb.test()
async def flash_up(dut):
    """The start of both base dies over pins and links."""
    g = await make(dut)
    seen = []
    for l in g.links:
        l.state = 0
        for c in range(16): l.mmio[c, 1, 0x334], l.mmio[c, 1, 0x00C] = 0x20, 7 << 24 | 4 << 16 | 1 << 6
    dut.st_ready.value = 0

    async def pins():
        was = None
        while True:
            v = (int(dut.st_refclk_en.value), int(dut.st_resetsb_n.value), int(dut.st_resetbd_n.value))
            if v != was: seen.append((g.P.now, v))
            if v[2] == 3 and (was is None or was[2] != 3):
                def up():
                    assert all(l.mmio.get((0, 0, 0x240)) == 1 for l in g.links), "the channels start without their supplies"
                    dut.st_ready.value = 3
                    for l in g.links: l.state = 1 << 16
                g.P.later(30000, up)
            was = v
            await g.b.cycles(10)
    cocotb.start_soon(pins())
    n0, t0 = g.box("done"), g.P.now
    await g.command(rig.FLASH_UP, 3)
    await g.until(lambda: g.box("done") == n0 + 1, 2000000, "start of the base dies", 100)
    assert g.box("result") == 0, g.faults()
    for l in g.links:
        for c in range(16): assert l.mmio[c, 1, 0x334] == 0x21 and l.mmio[c, 1, 0x00C] == 7 << 24 | 4 << 16 | 1 << 6 | 1, c
    assert int(dut.st_chipid.value) == 1 << 3 | 0, f"chip numbers {int(dut.st_chipid.value):x}"
    note(dut, f"start of the base dies: {g.P.now - t0} cycles with models that need 30,000; pins {[(t - t0, v) for t, v in seen]}")
    g.good()


@cocotb.test()
async def link_lost(dut):
    """The link of a channel goes away while its block (of 16 pages) is written again: nothing counts as bad, the program brings the link back over the register chain before the next step and begins the block again at page 0; a
    second time under a refused reset. Then a list of copies: the link goes away in the third copy of a superblock, a page of the second one cannot be programmed: the channel begins again at the copy with page 0."""
    g = await make(dut, short=True)
    r = g.r
    c, b = r.randrange(32), r.randrange(64)
    l, left = g.links[c >> 4], [2]
    l.refuse[c & 15] = 1

    def fall():
        if left[0] and any(k[0] and m.get("fly") for k, m in g.dma.work[c].items()) and not g.nodes.reading and c not in g.dma.dead and r.random() < 0.3:
            left[0] -= 1
            l.lose(c & 15)
        if left[0]: g.P.later(r.randrange(50, 800), fall)
    fall()
    l.wants(c & 15, r.randrange(4), b << 15 | r.randrange(1 << 15))
    t0 = g.P.now
    ok = await play_until(g, lambda: g.box("blocks") >= 1 or g.dma.bad_items)
    assert ok and left[0] == 0 and g.box("result") == 0 and not g.dma.bad_items, (left, g.box("result"), g.faults())
    assert min(g.dma.flash[c].redone[p, b] for p in range(128)) == 1 and g.box("redone") == 0 and g.box("lost") == 0 and g.box("repeated") == 0, (g.box("redone"), g.box("lost"), g.faults())
    back = [(x[1], x[2]) for x in g.faults()]
    assert g.box("links") == 2 and g.box("link_tries") == 3 and back == [(rig.link_fault(c), 2), (rig.link_fault(c), 1)], (g.box("links"), g.box("link_tries"), g.faults())
    note(dut, f"link lost twice under one block: written again after {g.box('step')} steps, {g.P.now - t0} cycles, 3 tries for 2 links")
    # copies
    b2, word, sizes, at, items = (b + 1) % 64, 0x4000, [200, 330, 90, 148], 0, []
    for n in sizes:
        items.append((c, 1, b2 << 17 | at, word + 16 * at, n))
        at += n
    for k in range(at): g.dma.mem[c][word + 16 * k] = g.dma.flash[c].content(k & 127, b2, k >> 7)
    other = (c + 16) % 32
    items.insert(2, (other, 0, r.randrange(1 << 20), 0x100, 150))
    p = 200 + r.randrange(330)
    g.dma.flash[c].fail_at[p & 127, b2, p >> 7] = 1
    left[0] = 1

    def fall2():
        if left[0] and any(k[0] and m.get("fly") and (m["page"] << 2 | m["lane"]) & 0x1FFFF == 530 for k, m in g.dma.work[c].items()) and c not in g.dma.dead:
            left[0] = 0
            l.lose(c & 15)
        if left[0]: g.P.later(5, fall2)
    fall2()
    img = b"".join(b"".join(v.to_bytes(4, "little") for v in (ch | wr << 24, f >> 2 | (f & 3) << 22, w, n)) for ch, wr, f, w, n in items)
    g.b.hbm.write(0, 0, LIST // 64, img + bytes(-len(img) % 64))
    n0, t0, k0 = g.box("done"), g.P.now, g.dma.commands
    await g.command(rig.LOAD, WINDOW | LIST, 0, len(items))
    await g.until(lambda: g.box("done") == n0 + 1, 3000000, "load", 100)
    assert g.box("result") == 0 and left[0] == 0 and g.box("links") == 3, (g.box("result"), left, g.box("links"), g.faults())
    short = [k for k in range(128) if g.dma.flash[c].next.get((k, b2)) != (at + 127 - k) >> 7]
    assert not short, f"planes {short[:9]} do not hold all pages"
    note(dut, f"copies: {len(items)} in the list, {g.dma.commands - k0} given, {g.P.now - t0} cycles; a page that failed in the second, a link lost in the third copy of a superblock")
    g.good(None)
