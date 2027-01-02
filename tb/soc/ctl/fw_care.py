"""Tests of the flash care and of the long copies: the firmware on the virtual controller against the DMA, the flash with KEEP and the link counters of nodes.py. Started by fw_virt.py.

Rules that every test holds against the models: nothing is written to the flash outside a window; no program ends behind its window unless the program had to shut it early; every page holds its old contents after all; a wish goes away only when the block has
been written again in all planes (or the box says why not); no command is refused.
Times are shortened so that a block of 128 planes x 1,024 pages moves in some hundred thousand cycles: the settings T_PROG and T_ERASE of the DMA are set by the test, the program does not touch them."""
import functools
import random

import rig
from nodes import Links
from rig import AT, CARE, E, LIST, TABLE, WINDOW, packets_of, put_table, same
from tables import m4

MS = 500000


def make(seed, window=600000, lead=2000, prog=3, erase=60, share=128, die=0, gap=(120000, 160000), layers=1, stream=(2000, 6000), **k):
    """A play with flash care. gap: how long the last program of a step takes at the vector tiles, when the experts have read everything: the window. Program 3 units = 192 cycles of the strips, erase 60 units."""
    import fw_virt
    g = fw_virt.Rig(seed, die, times=dict(tile=(100, 900), vec=(50, 500), eng_layer=stream, end=gap), **{"wd": 8000000, **k})
    g.t = m4(layers, seed, care=True, window=window, lead=lead, share=share)
    g.t.setup = rig.zero_all()
    g.dma.reg[0x50], g.dma.reg[0x54] = prog, erase
    return g


def play_until(g, done, steps=400, at_most=60000 * 1000, care_at=CARE):
    """Plays until the condition holds, then stops at the end of the step."""
    n = g.box("done")
    g.play(g.t, 0, care=1, wait=False, care_at=care_at)
    g.until(lambda: g.box("done") > n or done() or g.box("step") >= steps or g.m.bark, at_most, "flash care")
    assert not g.m.bark, f"the watchdog had to call the program; it was at {g.m.hart.pc:08x}, faults {g.faults()[-2:]}, registers of the DMA: state {g.dma.state():x}, lost {g.dma.lost:x}"
    ok = done()
    g.m.mem.write(AT["stop"], (1).to_bytes(4, "little"))
    g.until(lambda: g.box("done") > n, 40 * MS, "stop")
    return ok


def blocks_done(g, want):
    """Every wish (channel, block): how often the block was written in all its planes; -> list of what is missing"""
    out = []
    for c, b in want:
        n = [g.dma.flash[c].redone[p, b] for p in range(128)]
        if min(n) == 0: out.append((c, b, f"{sum(x == 0 for x in n)} planes were not written again"))
    return out


def nothing_else(g, want):
    """No block is written that nobody asked for."""
    for c, f in enumerate(g.dma.flash):
        for (p, b), n in f.redone.items(): assert (c, b) in want, f"channel {c} block {b}: written although nobody asked"
        for (p, b) in f.next: assert (c, b) in want, f"channel {c} block {b}: begun although nobody asked"


def wishes(seed):
    """Wishes from the links (before the play and in the middle of it), from the engine adapters and from the host, on channels of both stacks: every block is written again in one of the next windows,
    exactly the records of the table go out beside it."""
    out = []
    for die in (0, 1):
        g = make(seed + 10 * die, die=die)
        r, want = g.r, set()
        for _ in range(3): want.add((r.randrange(32), r.randrange(64)))
        want = sorted(want)
        g.ready()
        for i, (c, b) in enumerate(want):
            page = b << 15 | r.randrange(1 << 15)
            if i % 3 == 0:
                wish = functools.partial(g.links[c >> 4].wants, c & 15, r.randrange(4), page)
                if die: g.m.later(90000, wish)                              # seen only by whoever looks at the counters after a step
                else: wish()
            if i % 3 == 1: g.senders.send(0, 8 if c >> 4 else 4, 5, [page | r.randrange(4) << 22 | (c & 15) << 24, 0], delay=60000)
            if i % 3 == 2:
                g.command(rig.WANT, c, b)
                g.until(lambda: g.box("done") == 1, MS)
        ok = play_until(g, lambda: g.box("blocks") >= len(want))
        assert ok, (die, blocks_done(g, want), g.box("blocks"), g.box("behind"), g.box("wishes"), g.faults())
        g.rest()
        assert not blocks_done(g, want), blocks_done(g, want)
        nothing_else(g, want)
        n = g.box("step")
        same([p for _, p in g.m.sent], packets_of(g.t, range(n)), "beside the care")
        assert g.box("wishes") == g.box("blocks") == len(want)
        g.good()
        assert g.dma.late == 0, f"{g.dma.late} programs ended while the experts read"
        out.append(f"{len(want)} blocks in {n} steps, {g.dma.programs} pages")
    return "; ".join(out)


def both_full(seed):
    """The stream of a step lasts longer than two reads of a chunk: both wait in their buffers when the window opens, so neither may lie on the other."""
    g = make(seed, share=255, stream=(30000, 40000), gap=(30000, 40000))
    c, b = g.r.randrange(32), g.r.randrange(64)
    g.links[c >> 4].wants(c & 15, g.r.randrange(4), b << 15 | g.r.randrange(1 << 15))
    g.ready()
    ok = play_until(g, lambda: g.box("blocks") >= 1)
    assert ok, (g.box("blocks"), g.box("behind"), g.faults())
    g.rest()
    assert not blocks_done(g, [(c, b)]), blocks_done(g, [(c, b)])
    assert g.dma.most == 2, f"{g.dma.most} chunks at most waited for a window: this test shows nothing"
    g.good()
    return f"block written again in {g.box('step')} steps, two chunks waited for a window"


def failing(seed):
    """Programs fail: the plane gets another block, the others go on; the wish stays until all planes are done. Pages that cannot be read: their planes are named in the box."""
    g = make(seed)
    c, b = g.r.randrange(32), g.r.randrange(64)
    f = g.dma.flash[c]
    for _ in range(5): f.fail_at[g.r.randrange(128), b, g.r.choice([0, 1, 7, 8, 500, 1023, g.r.randrange(1024)])] = 1
    bad = {k[0] for k in f.fail_at}
    lost = next(p for p in range(128) if p not in bad)
    f.lost.add((lost, b, 700))
    g.ready()
    g.command(rig.WANT, c, b)
    g.until(lambda: g.box("done") == 1, MS)
    ok = play_until(g, lambda: g.box("blocks") >= 1)
    assert ok, (g.box("behind"), g.box("redone"), g.faults())
    left = [p for p in range(128) if not f.redone[p, b]]
    assert left == [lost], f"planes not written again: {left}, unreadable was {lost}"
    assert g.box("redone") == len(bad), (g.box("redone"), len(bad))
    page = b << 15 | 700 << 5 | lost >> 2
    assert g.lost_pages() == [c << 27 | (lost & 3) << 22 | page], [hex(x) for x in g.lost_pages()]
    assert g.box("repeated") == 0, f"{g.box('repeated')} steps repeated for a page that only the care has missed"
    g.good(None)
    assert all(x[0] in (E["flash"], E["bad_step"]) for x in g.faults()), g.faults()
    return f"{len(bad)} planes twice, plane {lost} left out, {g.box('step')} steps"


def burst(seed):
    """All planes of a chunk come back with errors at once: more than the queues of the registers hold. The program must not hang and must not take the block for done; also in the last chunk, where no later page would show it."""
    out = []
    for page in (0, 1016 + seed % 8):
        g = make(seed)
        c, b = g.r.randrange(32), g.r.randrange(64)
        f = g.dma.flash[c]
        for p in range(128): f.fail_at[p, b, page] = 1                      # every plane loses its first spare block
        g.ready()
        g.command(rig.WANT, c, b)
        g.until(lambda: g.box("done") == 1, MS)
        lost, held, err, ans = [0], [], g.dma.error, g.dma.answer

        def answer(c, tag, e, held=held, err=err, ans=ans, lost=lost, g=g):  # the errors of a channel may come one per cycle of the strips: all errors of a chunk together, then its answer
            for h in held:
                err(*h)
                if g.dma.lost: lost[0] += 1
            held.clear()
            ans(c, tag, e)
        g.dma.error = lambda *a, held=held: held.append(a)
        g.dma.answer = answer
        ok = play_until(g, lambda: g.box("blocks") >= 1)
        assert lost[0], "the bench wants to lose errors"
        assert ok and not blocks_done(g, [(c, b)]), (blocks_done(g, [(c, b)]), g.faults())
        g.good(None)
        out.append(f"page {page}: {g.dma.programs} programs, {g.box('step')} steps")
    return "; ".join(out)


def refused(seed):
    """A copy that the DMA refuses (its place in HBM is outside the permitted words) has done nothing: the block must not count as written."""
    g = make(seed, share=255)
    c, b = 5, 9
    g.ready()
    g.command(rig.WANT, c, b)
    g.until(lambda: g.box("done") == 1, MS)
    n = [0]
    ok = g.dma.ok

    def no(w):
        n[0] += 1
        return False if g.dma.reg[0x14] >> 24 & 1 else ok(w)
    g.dma.ok = no
    play_until(g, lambda: g.box("blocks") >= 1, steps=80)
    assert g.box("blocks") == 0 or not blocks_done(g, [(c, b)]), "the wish is gone, the block has not been written"
    assert any(x[0] == E["dma"] for x in g.faults()), g.faults()
    told, behind = len(g.faults()), g.box("behind")
    assert behind == 1, "the wish is gone"
    g.dma.ok = ok                                                           # the next table names permitted words: the wish still stands, nobody has to repeat it
    assert play_until(g, lambda: g.box("blocks") >= 1), (g.box("behind"), g.faults())
    assert not blocks_done(g, [(c, b)]), blocks_done(g, [(c, b)])
    return f"{told} faults told, {behind} behind; written by the next play"


def untold(seed):
    """A lane loses more pages in a row than its channel can tell (docs/design/dma.md, section 3): the read answers 1, but not every lost page is named. What stands in the buffer then must never get into the flash; if a later read is
    whole, the block is written, if none is, the box names the fault and the old block stays."""
    out = []
    for k, times in enumerate((1, 2, 3, 1 << 30)):                          # so many reads in a row miss the pages
        g = make(seed * 10 + k, share=255)
        r, f = g.r, None
        c, b = r.randrange(32), r.randrange(64)
        f, lane, chunk = g.dma.flash[c], r.randrange(4), r.randrange(128)
        row = [(p, b, 8 * chunk + n) for n in range(8) for p in range(lane, 128, 4)]                       # 256 pages of this lane, one behind the other
        first = r.randrange(200)
        for i, x in enumerate(row[first:first + 40]):
            f.untold[x] = times
        g.ready()
        g.command(rig.WANT, c, b)
        g.until(lambda: g.box("done") == 1, MS)
        play_until(g, lambda: g.box("blocks") >= 1 or any(x[0] == E["dma"] for x in g.faults()), steps=60)
        assert not f.damage, f"{len(f.damage)} pages of rubbish were written into the flash as good weights, first {f.damage[0]}; {times} reads missed 40 pages of lane {lane} without naming them"
        whole = not blocks_done(g, [(c, b)])
        assert whole or g.faults(), "the block is not written and nobody is told"
        if times == 1: assert whole, g.faults()
        assert g.box("repeated") == 0, f"{g.box('repeated')} steps repeated for pages that only the care has missed"
        out.append("written" if whole else "old block stays, told")
        g.good(None)
    return "missing in 1, 2, 3 reads, always: " + ", ".join(out)


def early(seed):
    """Steps that come sooner than the table thought: the window is cut to `lead`, nothing new starts that would not end before it."""
    g = make(seed, window=600000, lead=3000, gap=(1000, 3000), prog=3, erase=10)
    c, b = g.r.randrange(32), g.r.randrange(64)
    g.ready()
    g.command(rig.WANT, c, b)
    g.until(lambda: g.box("done") == 1, MS)
    ok = play_until(g, lambda: g.box("blocks") >= 1, steps=600)
    assert ok, (g.box("behind"), g.box("step"), g.faults())
    assert not blocks_done(g, [(c, b)])
    g.good()
    return f"{g.box('step')} steps, {g.dma.late} programs ended after the experts had begun to read"


def short_window(seed):
    """The window of the table is shorter than an erase (3 ms in the chip): page 0 cannot start in any step. Nobody may write outside, and the box has to say that a block waits; when the play ends, the window stays open until the
    chunk that waits is written, so every play brings the block forward by one chunk and not by more."""
    g = make(seed, window=40000, lead=1000, gap=(15000, 19000), prog=3, erase=2000)
    c, b = 3, 4
    g.ready()
    g.command(rig.WANT, c, b)
    g.until(lambda: g.box("done") == 1, MS)
    at_stop = []

    def steps():
        if g.box("step") >= 60: at_stop.append((g.dma.programs, g.box("behind")))
        return bool(at_stop)
    play_until(g, steps, steps=60)
    assert at_stop[0] == (0, 1), at_stop[0]
    assert g.dma.programs <= 1024 and g.box("blocks") == 0, (g.dma.programs, g.box("blocks"))
    g.good(None)
    return f"60 steps without a page, {g.box('behind')} behind; {g.dma.programs} pages when the play had ended"


def pause(seed):
    """A table that names a pause (words 20 and 21 of its head): the next step waits with the window open until no more superblocks wait than it allows, at most for the time named. So also a table whose own window is shorter than an erase gets
    its blocks written. Nothing may run into the reads of the step that comes, a hot stack may not keep the steps waiting for nothing, and with no more waiting than allowed a step starts at once."""
    out = []
    for case in ("none", "one", "three, one may wait", "one may wait", "hot"):
        g = make(seed, window=40000, lead=1000, gap=(15000, 19000), prog=3, erase=2000, share=255)
        g.t.head["pause"], g.t.head["may_wait"] = 2000000, int("may wait" in case)
        s = g.r.randrange(2)
        want = [(16 * s + c, g.r.randrange(64)) for c in g.r.sample(range(16), {"none": 0, "three, one may wait": 3}.get(case, 1))]
        for k in (0, 1): g.m.set_pins(k, 1, 0, 2 if case == "hot" and k == s else 0)
        g.ready()
        for i, w in enumerate(want):
            g.command(rig.WANT, *w)
            g.until(lambda: g.box("done") == i + 1, MS)
        wait = []

        def start(node, v):
            if g.box("step") > len(wait): wait.append(g.box("late"))
        g.nodes.on_start.append(start)
        play_until(g, lambda: g.box("blocks") >= len(want) and case != "none", steps=12)
        waited = sum(x > 10000 for x in wait)                               # steps that the pause has held up, in cycles of the controller
        if case in ("none", "hot", "one may wait"):
            assert not waited, f"{case}: {waited} of {len(wait)} steps waited for nothing: {wait[:6]}"
            assert g.box("blocks") == 0
        else:
            assert waited and max(wait) < 1000000 + 20000, wait
            assert g.box("blocks") >= len(want) - 1, (case, g.box("blocks"), g.box("behind"), wait)
        assert g.dma.late == 0, f"{case}: {g.dma.late} programs ended while the experts of the next step read"
        g.good(None)
        nothing_else(g, want)
        out.append(f"{case}: {g.box('blocks')} written, {waited} of {len(wait)} steps held up")
    return "; ".join(out)


def heat(seed):
    """A stack gets hot in the middle: no window and no copies until it is cool again, then the care goes on by itself and nothing is lost."""
    for s in (0, 1):
        g = make(seed + s)
        c, b = 16 * s + g.r.randrange(16), g.r.randrange(64)
        for k in (0, 1): g.m.set_pins(k, 1, 0, 0)
        g.ready()
        g.command(rig.WANT, c, b)
        g.until(lambda: g.box("done") == 1, MS)
        g.play(g.t, 0, care=1, wait=False)
        g.until(lambda: g.box("pages") >= 8192, 60000 * 1000)
        g.m.set_pins(s, 1, 0, 2)
        g.rest(2000)
        n = len(g.dma.wins)
        step = g.box("step")
        started = g.dma.commands
        g.until(lambda: g.box("step") >= step + 5, 60000 * 1000)
        assert not [w for w in g.dma.wins[n:] if w[1] == s and w[2]], f"window of the hot stack {s} opened"
        assert g.dma.reg[0x10] == 0, "copies go on beside the stream"
        g.m.set_pins(s, 1, 0, 0)
        g.until(lambda: g.box("blocks") >= 1 or g.box("step") > step + 300, 60000 * 1000)
        assert g.box("blocks") == 1, ("the care never came back", g.box("behind"), g.box("step"))
        assert g.box("hot") >= 1
        g.m.set_pins(s, 1, 0, 3)                                            # and it is seen a second time
        h = g.box("hot")
        g.rest(2000)
        assert g.box("hot") > h, "the second alarm is not seen"
        g.m.mem.write(AT["stop"], (1).to_bytes(4, "little"))
        g.until(lambda: g.box("done") == 2, 40 * MS)
        assert not blocks_done(g, [(c, b)])
        g.good(None)
    return "both stacks"


def other_buffers(seed):
    """A play is stopped in the middle of a block, then another table is played whose buffers stand somewhere else, and somebody has used the old ones: not a single page of rubbish may get into the flash, and the block is finished."""
    for k in range(4):
        g = make(seed * 10 + k, share=40 if k & 1 else 200)
        c, b = g.r.randrange(32), g.r.randrange(64)
        g.ready()
        g.command(rig.WANT, c, b)
        g.until(lambda: g.box("done") == 1, MS)
        far = 2048 + g.r.randrange(4) * 1024
        assert play_until(g, lambda: g.box("pages") >= far), (g.box("pages"), g.faults())
        if k < 2: g.rest(100000)
        for m in g.dma.mem: m.clear()                                       # the host has written something else there
        ok = play_until(g, lambda: g.box("blocks") >= 1, care_at=CARE + (0x10000 if k & 2 else 0))
        assert ok, (g.box("behind"), g.faults())
        assert not blocks_done(g, [(c, b)]), blocks_done(g, [(c, b)])
        g.good()
    return "4 cases"


def many(seed):
    """Wishes come all the time on all channels, some for blocks that are just being written: none is lost, `behind` tells the truth."""
    g = make(seed, prog=1, erase=5, share=255, window=1200000, gap=(300000, 400000))
    g.ready()
    want = set()
    g.play(g.t, 0, care=1, wait=False)
    for k in range(6):
        c, b = g.r.randrange(32), g.r.randrange(4)
        want.add((c, b))
        g.links[c >> 4].wants(c & 15, g.r.randrange(4), b << 15 | g.r.randrange(1 << 15))
        s = g.box("step")
        g.until(lambda: g.box("step") >= s + g.r.randrange(1, 6), 60000 * 1000)
    g.until(lambda: g.box("behind") == 0 and not any(l.wish and any(l.wish.values()) for l in g.links) or g.box("step") > 400, 400000 * 1000)
    s = g.box("step")
    g.until(lambda: g.box("step") >= s + 2, 60000 * 1000)
    g.m.mem.write(AT["stop"], (1).to_bytes(4, "little"))
    g.until(lambda: g.box("done") == 1, 60 * MS)
    assert not blocks_done(g, want), blocks_done(g, want)
    nothing_else(g, want)
    g.good()
    twice = sum(max(g.dma.flash[c].redone[p, b] for p in range(128)) > 1 for c, b in want)
    return f"{len(want)} blocks, {g.box('step')} steps, {twice} written twice"


def asks_again(seed):
    """The flash asks for a block as long as somebody reads it. The last chunk is still read from the old blocks when the superblock is done already; a plane that could not be written again asks in every step. None of this is a new wish:
    the superblock is written once. A wish of the host counts at once, one of the flash some steps later as well."""
    out = []
    for case in ("healthy", "plane left behind"):
        g = make(seed, share=255)
        c, b = g.r.randrange(32), g.r.randrange(64)
        f, link, plane = g.dma.flash[c], g.links[c >> 4], g.r.randrange(128)
        ask = lambda p: link.wants(c & 15, p & 3, b << 15 | g.r.randrange(1024) << 5 | p >> 2)
        if case != "healthy": f.lost.add((plane, b, g.r.randrange(1024)))
        done_at = []

        def start(node, v):
            if g.box("blocks") >= 1 and node.y == 4:
                s = g.box("step")
                if not done_at: done_at.extend((s, g.dma.programs))
                if case == "healthy" and s == done_at[0]: ask(g.r.randrange(128))              # the last reads of the old block, seen in the step after
                if case != "healthy": ask(plane)
        g.nodes.on_start.append(start)
        g.ready()
        ask(plane)
        play_until(g, lambda: done_at and g.box("step") >= done_at[0] + 12, steps=400)
        n = max(f.redone[p, b] for p in range(128))
        assert g.box("blocks") == 1 and n == 1 and g.dma.programs == done_at[1], f"{case}: {g.box('blocks')} superblocks written for one wish, {done_at[1]} programs, then {g.dma.programs - done_at[1]} for nothing"
        g.nodes.on_start.remove(start)
        if case == "healthy": ask(g.r.randrange(128))                       # many steps later it is a new wish
        else:                                                               # the host has repaired it and wants it
            d = g.box("done")
            g.command(rig.WANT, c, b)
            g.until(lambda: g.box("done") == d + 1, MS)
        n0 = g.box("blocks")
        assert play_until(g, lambda: g.box("blocks") > n0), f"{case}: the new wish is not heard: {g.box('behind')} behind, {g.faults()[-2:]}"
        assert g.box("repeated") == 0, f"{case}: {g.box('repeated')} steps repeated for a page that only the care has missed"
        out.append(f"{case}: 1 superblock in {done_at[0]} steps, the next wish counts")
        g.good(None)
    return "; ".join(out)


def loading(seed):
    """CMD_LOAD: long copies in both directions, more than a channel can take at once, with errors: every page arrives, a failed write starts again, what fails three times is told."""
    g = make(seed, prog=1, erase=5)
    r = g.r
    g.ready()
    items, word = [], [0x100] * 32
    for i in range(24):
        c, wr = r.randrange(6) * 5, int(r.random() < 0.5)
        n = r.randrange(1, 40) * 128 if wr else r.randrange(1, 300)
        first = (r.randrange(64) << 17) if wr else r.randrange(1 << 20)
        items.append((c, wr, first, word[c], n))
        if wr:
            for k in range(n):
                p = first + k
                g.dma.mem[c][word[c] + 16 * k] = g.dma.flash[c].content(p & 127, p >> 17 & 63, p >> 7 & 1023)
        word[c] += 16 * n
    c, wr, first, w, n = next(x for x in items if x[1])
    g.dma.flash[c].fail_at[5, first >> 17, 0] = 1                            # fails once
    img = b"".join((c | wr << 24).to_bytes(4, "little") + ((f >> 2) | (f & 3) << 22).to_bytes(4, "little") + w.to_bytes(4, "little") + n.to_bytes(4, "little") for c, wr, f, w, n in items)
    g.m.hbm.write(0, 0, LIST // 64, img + bytes(-len(img) % 64))
    g.command(rig.LOAD, WINDOW | LIST, 0, len(items))
    g.until(lambda: g.box("done") == 1, 60000 * 1000, "load")
    assert g.box("result") == 0, g.faults()
    for c, wr, first, w, n in items:
        for k in range(n):
            p = first + k
            if not wr: assert g.dma.mem[c].get(w + 16 * k) == g.dma.flash[c].content(p & 127, p >> 17 & 63, p >> 7 & 1023), (c, k)
    assert g.dma.programs >= sum(n for _, wr, _, _, n in items if wr)
    g.good()
    g.dma.flash[c].fail_at[5, 3, 0] = 9                                      # fails always
    img = (c | 1 << 24).to_bytes(4, "little") + (3 << 15).to_bytes(4, "little") + (0).to_bytes(4, "little") + (256).to_bytes(4, "little")
    for k in range(256): g.dma.mem[c][16 * k] = g.dma.flash[c].content(k & 127, 3, k >> 7)
    g.m.hbm.write(0, 0, LIST // 64, img + bytes(48))
    g.command(rig.LOAD, WINDOW | LIST, 0, 1)
    g.until(lambda: g.box("done") == 2, 60000 * 1000, "load")
    assert g.box("result") == E["dma"], "a copy that failed three times counts as good"
    return f"{len(items)} copies, {sum(x[4] for x in items)} pages"


def doubt(seed):
    """Known fault of the base die (NEW-RD-1): a page that moves to its new block while its read is repeated at another level comes back with status 4, although it is healthy. It counts as lost only if the repeated step misses it, too;
    a page of a block that nobody writes is lost at once. When a block has moved, the program clears the counted losses of its zone."""
    for case in ("once", "twice", "other block"):
        g = make(seed)
        c, b = g.r.randrange(32), g.r.randrange(64)
        page, lane = (b if case != "other block" else (b + 2) % 64) << 15 | g.r.randrange(1 << 15), g.r.randrange(4)
        g.ready()
        g.command(rig.WANT, c, b)
        g.until(lambda: g.box("done") == 1, MS)
        left = [{"once": 1, "twice": 2, "other block": 1}[case]]

        def miss(node, v, left=left):
            if left[0] and g.box("pages") >= 1024 and node.y == (8 if c >> 4 else 4):
                left[0] -= 1
                g.links[c >> 4].page_lost(c & 15, lane, page)
                g.senders.send(0, node.y, 1, [page | lane << 22 | (c & 15) << 24 | 4 << 28, 0], delay=100)
        g.nodes.on_start.append(miss)
        ok = play_until(g, lambda: g.box("blocks") >= 1)
        assert ok and not left[0], (g.box("pages"), g.faults())
        assert g.box("repeated") == (2 if case == "twice" else 1), g.box("repeated")
        assert g.box("lost") == (0 if case == "once" else 1), (case, g.lost_pages(), g.faults())
        if case != "once": assert g.lost_pages() == [c << 27 | lane << 22 | page], [hex(x) for x in g.lost_pages()]
        g.command(rig.WANT, c, (b + 7) % 64)                                # two more steps with care, so that the program has a chance to clear the zone
        g.play(g.t, 3, care=1, wait=False)
        d = g.box("done")
        g.until(lambda: g.box("state") == rig.IDLE and g.box("cmd") == 0 and g.box("done") > d, 400 * MS)
        acc = [(a, v) for ch, kind, a, v in g.links[c >> 4].access if ch == (c & 15) and kind == 1]
        assert (0x394, 1 << (b >> 1)) in acc and (0x37C, 4) in acc and acc.index((0x394, 1 << (b >> 1))) + 1 == acc.index((0x37C, 4)), f"losses of zone {b >> 1} not cleared: {acc}"
        g.good(None)
    return "3 cases"


def drop(seed):
    """READY of a base die falls in the middle of a step and comes back: the step is done again, the play goes on, the box tells it."""
    for s in (0, 1):
        g = make(seed + s, layers=2)
        for k in (0, 1): g.m.set_pins(k, 1)
        g.ready()

        def fall(node, v, left=[1]):
            if left[0] and g.box("step") == 2:
                left[0] = 0
                g.m.set_pins(s, 0)
                g.m.later(3000, lambda: g.m.set_pins(s, 1))
        g.nodes.on_start.append(fall)
        g.play(g.t, 5, wait=False)
        g.until(lambda: g.box("done") == 1, 100 * MS)
        assert g.box("result") == 0 and g.box("good") == 5 and g.box("repeated") == 1 and g.box("drops") == 1, (g.box("repeated"), g.box("drops"), g.faults())
        assert (E["flash"], s) in [x[:2] for x in g.faults()], g.faults()
        g.good(None)
    return "both stacks"


def silent_bus(seed):
    """The registers of the DMA stop to answer in the middle: the program does not hang and does not fall into the same hole again, a play without flash care works; when they are back, care works again."""
    g = make(seed)
    c, b = 7, 33
    g.ready()
    g.command(rig.WANT, c, b)
    g.until(lambda: g.box("done") == 1, MS)
    g.play(g.t, 0, care=1, wait=False)
    g.until(lambda: g.box("pages") >= 2048, 60000 * 1000)
    g.m.silent.add(0)
    g.until(lambda: g.box("done") == 2, 400 * MS, "end after the bus has fallen silent")
    assert g.box("result") and any(x[0] == E["trap"] for x in g.faults()), g.faults()
    assert g.box("state") == 4
    n = g.box("n_faults")
    g.m.reg[0x03000048] = g.m.reg[0x03000048]
    g.nodes.hold = set()
    g.rest(400000)
    g.play(g.t, 3)
    assert g.box("result") == 0 and g.box("n_faults") == n, g.faults()
    g.m.silent.discard(0)
    assert play_until(g, lambda: g.box("blocks") >= 1), g.faults()
    assert not blocks_done(g, [(c, b)]), blocks_done(g, [(c, b)])
    g.good(None)
    return f"{n} faults told"


def flash_up(seed):
    """CMD_FLASH_UP against the start of the base die (docs/hbf_base_die.md): clock with both resets low, always-on part, supplies told over the sideband, then the channels; READY, links, KEEP and the switch of every channel.
    What does not come ends the command in time and is told with its channel."""
    for case in ("good", "slow", "no READY", "no link", "no sideband"):
        g = make(seed)
        g.m.slow = {"good": 0, "no link": 10000}.get(case, 2000)
        g.m.set_pins(0, 0), g.m.set_pins(1, 0)
        r, log = g.r, []
        up = {"good": 20000, "slow": 140 * MS, "no link": 20000, "no sideband": 20000}.get(case)
        for l in g.links:
            l.state = 0
            l.sideband = case != "no sideband"
            for c in range(16): l.mmio[c, 1, 0x334], l.mmio[c, 1, 0x00C] = 0x20, 7 << 24 | 4 << 16 | 1 << 6
        real = g.m.write

        def write(a, n, v, real=real):
            if a & ~0x10 == 0x03000040:
                s = a >> 4 & 1
                log.append((g.m.now, s, v))
                if v & 7 == 7 and up:
                    def ready(s=s):
                        if g.links[s].mmio.get((0, 0, 0x240)) != 1: return log.append((g.m.now, s, "no supplies"))
                        g.m.set_pins(s, 1)
                        if case != "no link" or s == 0: g.m.later(5000, lambda: setattr(g.links[s], "state", 1 << 16))
                    g.m.later(up, ready)
            real(a, n, v)
        g.m.write = write
        g.ready()
        t0 = g.m.now
        g.command(rig.FLASH_UP, 3)
        g.until(lambda: g.box("done") == 1, 2000 * MS, "start of the flash")
        took = g.m.now - t0
        for s in (0, 1):
            seq = [(t, v) for t, k, v in log if k == s]
            assert [v for _, v in seq][:3] == [4 | s << 8, 5 | s << 8, 7 | s << 8], seq
            assert seq[1][0] - seq[0][0] >= 1000 and seq[2][0] - seq[1][0] >= 2500, f"times between the steps: {seq}"
            if case != "no sideband": assert g.links[s].access and g.links[s].access[0] == (0, 0, 0x240, 1), g.links[s].access[:2]
        if case in ("good", "slow"):
            assert g.box("result") == 0 and g.box("n_faults") == 0, (case, g.box("result"), g.faults(), took, log[-3:], [l.state for l in g.links])
            for l in g.links:
                for c in range(16): assert l.mmio[c, 1, 0x334] == 0x21 and l.mmio[c, 1, 0x00C] == 7 << 24 | 4 << 16 | 1 << 6 | 1, (c, l.mmio)
        else:
            assert g.box("result") == E["flash"] and g.faults()[0][0] == E["flash"], g.faults()
            assert g.faults()[0][1] == {"no READY": 0, "no link": 16, "no sideband": 0}[case], g.faults()
            assert took < 2000 * MS
        assert not g.m.hang and not any(l.wrong for l in g.links)
        g.m.slow = 0
    return "5 cases"



def too_early(seed):
    """Nothing that orders pages leaves before the links work (a page ordered from a link in its reset is forgotten without an error). PLAY, whose list `setup` gives the engine its layers, LOAD and RAW are refused with
    E_FLASH, the channel and the state of its link: when the program starts with the command in all ways of starting, when one channel of 32 stands in its reset or was lost, when a link is lost before a bad step is repeated.
    A link that comes back within a millisecond (retrain) is waited for. Afterwards the same command passes."""
    out = []

    def quiet(g, n=0, copies=0):
        assert len(g.m.sent) == n, f"{len(g.m.sent) - n} packets left although a link does not work"
        assert g.dma.commands == copies, f"{g.dma.commands - copies} copy commands given although a link does not work"

    def all_up(g):
        for l in g.links: l.state, l.alone, l.base, l.broken = 1 << 16, {}, {}, set()
    for way in range(4):                                                     # the program begins with PLAY, before the flash is up
        g = make(seed + way, layers=1, strap=way)
        for l in g.links: l.state = 0
        a, w = put_table(g.m.hbm, 0, g.t, TABLE, CARE)
        g.start_with(rig.PLAY, a, w, 2, way & 1)
        g.until(lambda: g.box("done") == 1, 40 * MS, f"way {way}: PLAY at the start")
        assert g.box("result") == E["flash"] and g.faults() == [(E["flash"], 0, 0, 0)], (way, g.box("result"), g.faults())
        quiet(g)
        all_up(g)
        assert g.play(g.t, 2, care=way & 1) == 0 and g.box("good") == 2, g.faults()
        g.good(1)
    out.append("4 ways of starting")
    r = random.Random(seed)
    for what, state in (("in its reset", 0), ("lost", 3 << 16), ("with an error", 5 << 16)):
        g = make(seed, layers=1)
        g.ready()
        c = r.randrange(32)
        g.links[c >> 4].alone[c & 15] = state
        g.links[c >> 4].broken.add(c & 15)
        img = (c | 0 << 24).to_bytes(4, "little") + bytes(8) + (3).to_bytes(4, "little")
        g.m.hbm.write(0, 0, LIST // 64, img + bytes(48))
        for k, cmd in enumerate((lambda: g.play(g.t, 1, wait=False), lambda: g.command(rig.LOAD, WINDOW | LIST, 0, 1), lambda: g.command(rig.RAW, WINDOW | LIST, 0, 1))):
            cmd()
            g.until(lambda: g.box("done") == k + 1, 40 * MS, f"channel {c} {what}, command {k}")
            now = 1 << 17 if state and k else state                         # after the first tries to bring it back
            assert g.box("result") == E["flash"] and g.faults()[k] == (E["flash"], c, now, 0), (c, what, k, g.box("result"), g.faults())
            quiet(g)
        all_up(g)
        g.command(rig.LOAD, WINDOW | LIST, 0, 1)
        g.until(lambda: g.box("done") == 4, 400 * MS, "load")
        assert g.box("result") == 0 and g.dma.commands == 1, (g.box("result"), g.faults())
        assert g.play(g.t, 1) == 0
        g.good(3)
    out.append("one channel of 32")
    g = make(seed, layers=1)                                                 # a retrain: comes back in time
    g.ready()
    g.links[1].alone[5] = 0
    g.play(g.t, 1, wait=False)
    g.m.later(300000, lambda: (quiet(g), g.links[1].alone.clear()))
    g.until(lambda: g.box("done") == 1, 40 * MS, "retrain")
    assert g.box("result") == 0 and g.box("good") == 1
    g.good(0)
    g = make(seed, layers=2)                                                 # a link is lost while a step runs that has to be repeated
    g.ready()
    c, sent = r.randrange(32), []

    def fall(node, v):
        if g.box("step") == 1 and not sent:
            sent.append(0)
            g.links[c >> 4].broken.add(c & 15)
            g.links[c >> 4].alone[c & 15] = 3 << 16
            g.links[c >> 4].page_lost(c & 15, 0, 77)
    g.nodes.on_start.append(fall)
    g.play(g.t, 5, care=1, wait=False)
    g.until(lambda: g.box("done") == 1, 100 * MS, "lost in the middle")
    n = len(g.records())
    assert g.box("result") == E["flash"] and g.box("good") == 1 and g.box("step") == 2 and n == 2 * len(g.t.entries), (g.box("result"), g.box("good"), g.box("step"), n, g.faults())
    assert (E["flash"], c, 3 << 16) in [x[:3] for x in g.faults()], g.faults()
    out.append("lost before a repeated step")
    return ", ".join(out)


def copies(items):
    """The list of CMD_LOAD: (channel, write, first page as a linear number, word, pages)."""
    img = b"".join(b"".join(v.to_bytes(4, "little") for v in (c | wr << 24, f >> 2 | (f & 3) << 22, w, n)) for c, wr, f, w, n in items)
    return img + bytes(-len(img) % 64)


def link_faults(g):
    """Records of links that were brought back: (channel, tries)."""
    return [(x[1] >> 8 & 31, x[2]) for x in g.faults() if x[0] == E["flash"] and x[1] >> 16]


def link_lost(seed):
    """The link of a channel goes away while its block is written again, once, several times, again and again; and while nothing is copied there. No page and no block counts as bad; before the next step the program brings
    the link back in the only order that works (Links in nodes.py), then the block begins again at page 0; no step begins while a link is down. After the fourth time under one block a fault names channel and block, the
    channel rests, the wish stays and the next play fulfils it. Also with a DMA that has no code of its own for it."""
    out = []
    for what, times, code in (("once", 1, 14), ("3 times", 3, 14), ("once, code 4", 1, 4), ("too often", 99, 14)):
        g = make(seed + times + code)
        r = g.r
        a, b = r.sample(range(32), 2)
        want = {(a, r.randrange(64)), (b, r.randrange(64))}
        block = dict(want)[a]
        g.dma.cut_code = code
        g.ready()
        for x in want: g.links[x[0] >> 4].wants(x[0] & 15, r.randrange(4), x[1] << 15 | r.randrange(1 << 15))
        l, left = g.links[a >> 4], [times]
        if what == "3 times": l.refuse[a & 15] = 1

        def fall():
            writing = any(k[0] and m.get("fly") for k, m in g.dma.work[a].items())
            if left[0] and writing and not g.nodes.reading and a not in g.dma.dead and r.random() < 0.2:
                left[0] -= 1
                l.lose(a & 15)
                if r.random() < 0.3: g.links[1 - (a >> 4)].lose(r.randrange(16)) if b >> 4 == a >> 4 else None      # also one on which nothing is copied
            g.m.later(r.randrange(300, 9000), fall)
        g.m.later(1000, fall)
        gave_up = lambda: any(x[0] == E["dma"] for x in g.faults())
        ok = play_until(g, lambda: not blocks_done(g, want) if times < 99 else gave_up() and not blocks_done(g, want - {(a, block)}))
        lost = sum(x.losses for x in g.links)
        back = link_faults(g)
        assert ok and g.box("result") == 0, (what, g.box("result"), blocks_done(g, want), g.faults())
        assert left[0] == 0 or times == 99, f"the link was lost {times - left[0]} times only"
        assert g.box("links") == lost == len(back) if g.box("n_faults") <= 16 else True, (what, lost, g.box("links"), back)
        assert g.box("link_tries") == lost + (what == "3 times"), (what, g.box("link_tries"), lost)
        if what == "3 times": assert (a, 2) in back, back                # the refused reset shows in the record
        assert g.box("redone") == 0 and g.box("lost") == 0 and g.box("repeated") == 0, (what, g.box("redone"), g.box("lost"), g.box("repeated"))
        if times == 99:
            assert l.losses >= 4 and (E["dma"], rig.link_fault(a), block << 15) in [x[:3] for x in g.faults()], (l.losses, g.faults())
            left[0] = 0
            assert play_until(g, lambda: not blocks_done(g, want)), ("the wish is gone", blocks_done(g, want), g.faults())
        nothing_else(g, want)
        g.good(None)
        out.append(f"{what}: {lost} lost")
    return ", ".join(out)


def link_and_read(seed):
    """The link goes away while a copy from the flash is under way, and the lanes that wait for its pages never end (the state of today, docs/design/dma.md): the end of the link must not be reset under them. The play ends and
    names the channel, no reset of any end is tried, neither then nor by the next command; only the reset of the die helps."""
    g = make(seed)
    r = g.r
    a, b = r.randrange(32), r.randrange(64)
    g.dma.reads_end = False
    g.ready()
    g.links[a >> 4].wants(a & 15, r.randrange(4), b << 15 | r.randrange(1 << 15))
    hit = []

    def fall():
        if not hit and any(not k[0] for k in g.dma.work[a]) and not g.nodes.reading and r.random() < 0.2:
            hit.append(g.box("step"))
            g.links[a >> 4].lose(a & 15)
        g.m.later(r.randrange(300, 9000), fall)
    g.m.later(1000, fall)
    g.play(g.t, 0, care=1, wait=False)
    for k in range(2):
        if k: g.play(g.t, 1, wait=False)
        g.until(lambda: g.box("done") == k + 1, 1000 * MS, "a play whose copy never ends")
        assert hit and g.box("result") == E["flash"] and (E["flash"], a, 1 << 17) in [x[:3] for x in g.faults()], (k, hit, g.box("result"), g.faults())
        assert g.box("link_tries") == 0 and not any(l.held or l.wrong for l in g.links), (g.box("link_tries"), [l.held for l in g.links])
    assert not [x for l in g.links for x in l.access if x[1:3] == (1, 0x014)]
    return f"channel {a}, step {hit[0]}"


def load_again(seed):
    """CMD_LOAD writes a superblock in several copies. A page that cannot be programmed, or a link that goes away, in the second or a later copy: the channel begins again at the copy with page 0, because the base die takes
    pages only in their order, and all copies arrive. What fails three times ends with a fault that names channel and block. A copy to HBM is only repeated itself; the other channels go on."""
    out = []
    for what in ("page", "link", "both", "read", "too often"):
        g = make(seed, prog=1, erase=5)
        r = g.r
        g.ready()
        chans, items, word, pages = r.sample(range(32), 3), [], {}, {}
        rows = {}
        for c in chans:
            word[c], rows[c] = 0x100, []
            for b in r.sample(range(64), 2):
                total, at = 128 * r.randrange(8, 14), 0
                cuts = sorted(r.sample(range(1, total), 3)) + [total]
                if r.random() < 0.5: cuts[0] = r.randrange(1, 128)          # the first copy ends inside the first row of pages
                for end in sorted(set(cuts)):
                    rows[c].append((c, 1, b << 17 | at, word[c], end - at))
                    at = end
                pages[c, b] = total
                for k in range(total): g.dma.mem[c][word[c] + 16 * k] = g.dma.flash[c].content(k & 127, b, k >> 7)
                for i in range(len(rows[c]) - len(set(cuts)), len(rows[c])):
                    _, _, f, _, n = rows[c][i]
                    rows[c][i] = (c, 1, f, word[c] + 16 * (f & 0x1FFFF), n)
                word[c] += 16 * total
            rows[c].append((c, 0, r.randrange(1 << 20), word[c], r.randrange(400, 900)))
        while any(rows.values()):                                           # mixed, in their order for each channel
            c = r.choice([k for k in rows if rows[k]])
            items.append(rows[c].pop(0))
        c = chans[0]
        l, f = g.links[c >> 4], g.dma.flash[c]
        mine = [x for x in items if x[0] == c]
        hit = mine[r.choice((1, 2))]                                        # second or third copy of the first superblock
        g.m.hbm.write(0, 0, LIST // 64, copies(items))
        if what in ("page", "both"):
            p = hit[2] + r.randrange(hit[4])
            f.fail_at[p & 127, p >> 17 & 63, p >> 7 & 1023] = 1
        left = [{"page": 0, "too often": 99}.get(what, 1)]

        def fall():
            work = [m for k, m in g.dma.work[c].items() if (m.get("fly") if what != "read" else not k[0])]
            here = [m for m in work if what == "read" or m["page"] << 2 | m["lane"] == hit[2]]
            if left[0] and here and c not in g.dma.dead and r.random() < 0.4:
                left[0] -= 1
                l.lose(c & 15)
            g.m.later(r.randrange(5, 25), fall)
        g.m.later(100, fall)
        g.command(rig.LOAD, WINDOW | LIST, 0, len(items))
        g.until(lambda: g.box("done") == 1, 60000 * 1000, "load")
        if what == "too often":
            assert g.box("result") == E["dma"], g.box("result")
            told = [x[1:3] for x in g.faults() if x[0] == E["dma"]]
            assert told and told[0] == (rig.link_fault(c), hit[2] >> 2 | (hit[2] & 3) << 22), (told, hit, g.faults())
            assert l.losses == 3
            wrong = {k for k in pages if k[0] != c}
        else:
            assert g.box("result") == 0, (what, hit, mine, g.faults())
            assert left[0] == 0 and g.box("links") == l.losses == len(link_faults(g)), (what, left, g.box("links"), g.faults())
            wrong = set(pages)
        for k in wrong:
            for p in range(pages[k]):
                pl, pg = p & 127, p >> 7
                assert g.dma.flash[k[0]].next.get((pl, k[1])) == pages[k] >> 7, f"{what}: channel {k[0]} block {k[1]}: plane {pl} holds {g.dma.flash[k[0]].next.get((pl, k[1]))} of {pages[k] >> 7} pages"
        for k, wr, first, w, n in items:
            for i in range(n if not wr else 0):
                p = first + i
                assert g.dma.mem[k].get(w + 16 * i) == g.dma.flash[k].content(p & 127, p >> 17 & 63, p >> 7 & 1023), (what, k, i)
        g.good(None)
        out.append(f"{what}: {len(items)} copies, {g.dma.commands} commands")
    return ", ".join(out)


def broken_off(seed):
    """The link goes away while the experts read, so the step never ends: its readers wait for words. The program then resets neither the end of this link nor the base dies, not even after a restart of the processor, because a
    reader would take the first words of the next order for those that it has lost; it names the channel. After the reset of the whole die the flash can be started again."""
    g = make(seed, layers=1)
    g.ready()
    c, sent = g.r.randrange(32), []

    def fall(node, v):
        if g.box("step") == 1 and not sent:
            sent.append(1)
            g.nodes.hold.add((0, 4))                                        # this engine adapter gets no words any more
            g.nodes.hold.add((0, 8))
            g.links[c >> 4].lose(c & 15)
    g.nodes.on_start.append(fall)
    g.play(g.t, 5, wait=False)
    g.until(lambda: g.box("done") == 1, 3000 * MS, "a step that never ends")
    assert g.box("result") == E["step"] and (E["flash"], c, 1 << 17) in [x[:3] for x in g.faults()] and g.box("orders") == rig.OPEN, (g.box("result"), g.faults())
    resets = lambda: [x for l in g.links for x in l.access if x[1:3] == (1, 0x014)] + [k for l in g.links for k in l.held]
    n = len(g.m.sent)
    for turn in range(2):
        for cmd, where in ((lambda: g.play(g.t, 1, wait=False), c), (lambda: g.command(rig.FLASH_UP, 3), 0xFFFFFFFF)):
            done = g.box("done")
            cmd()
            g.until(lambda: g.box("done") == done + 1, 100 * MS, "a command after the broken step")
            assert g.box("result") == E["flash"] and g.faults()[-1][:2] == (E["flash"], where), (turn, g.box("result"), g.faults()[-2:])
        assert not resets() and len(g.m.sent) == n, (turn, resets(), len(g.m.sent) - n)
        if turn == 0:                                                       # the processor starts again, the readers do not
            g.command(rig.RESET)
            g.m.said.clear()
            g.until(lambda: g.box("magic") == rig.MAGIC and g.box("state") == rig.IDLE and b"ready" in g.m.said, 40 * MS, "restart")
    g.m.why = 0                                                             # reset of the whole die
    g.m.said.clear()
    g.m.reset()
    g.nodes.hold.clear()
    g.until(lambda: g.box("state") == rig.IDLE and b"ready" in g.m.said, 40 * MS, "reset of the die")
    assert g.box("orders") == 0
    return f"channel {c}"


def silent_node(seed):
    """A register of a node, asked for over the serial line: an answer that stays away once is asked for again and nobody hears of it but a counter; twice: the fault names node, register and step, nothing stops."""
    g = make(seed, layers=1)
    g.ready()
    g.m.node[0, 3, 2, 0x10] = 0x1234ABCD
    a = 0x40000000 | 3 << 25 | 2 << 20 | 0x40
    for silent, text, again, faults in ((0, b"1234ABCD", 0, 0), (1, b"1234ABCD", 1, 0), (2, b"no answer", 2, 1), (0, b"1234ABCD", 2, 1)):
        g.m.dumb[3, 2] = silent
        g.m.said.clear()
        g.m.typed += list(f"r {a:x}\r".encode())
        g.until(lambda: g.m.said.endswith(b"\n"), 40 * MS, "the console answers")
        assert text.lower() in bytes(g.m.said).lower(), (silent, bytes(g.m.said))
        assert g.box("asked_again") == again and g.box("n_faults") == faults and g.box("state") == rig.IDLE, (silent, g.box("asked_again"), g.faults(), g.box("state"))
    assert g.faults() == [(E["pkt"], a, 1 << 5, 0)], g.faults()
    assert g.play(g.t, 2) == 0
    g.good(1)
    return "no answer once, twice"


TESTS = [wishes, both_full, failing, burst, refused, untold, early, short_window, pause, heat, other_buffers, many, asks_again, loading, doubt, drop, silent_bus, flash_up, too_early, link_lost, link_and_read, load_again, broken_off, silent_node]
