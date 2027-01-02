"""Scenes for the fork server (test_serve.py). The flash holds the experts (stage B)."""
import functools

import cocotb
from cocotb.triggers import Timer

from test_two import FLIPS, QUICK, WORN
from two import (BUCR, CAUSE, CTL, DOWN, ERROR, FROM_BASE, ISTAT, LINK, NCH, READY, RESET_KEY, STAT, Stuck, Two, now)


async def plain(t):
    """Three layers without any trouble."""
    await t.run()


class Look:
    """What happens on the way from the lanes, for the log: words, the time of the longest pause."""
    def __init__(self, t):
        self.t, self.t0 = t, now()

    def __call__(self, text):
        t = self.t
        t.log(f"{now() - self.t0:8.0f} ns  {text}; words {[t.get('n_words', c) for c in t.all]} of {[64 * t.get('n_orders', c) for c in t.all]} ordered, wrong "
              f"{[t.get('n_wrong', c) for c in t.all]}, lost pages {[t.get('n_lost', c) for c in t.all]}, failed first reads {[t.get('n_uecc', c) for c in t.all]}")


async def strike(t, c, how):
    """The link of channel c ends."""
    if how == "link":
        t.put("do_linkerror", 1, c)
        await Timer(3, "ns")
        t.put("do_linkerror", 0, c)
    else:
        await t.wr(c, BUCR, RESET_KEY | 2)


async def noticed(t, c, ns=20_000):
    """Until the compute die has the interrupt and sees its link down, as firmware would wait for it."""
    t0 = now()
    while True:
        s = await t.reg(c, STAT)
        if t.get("irq") and s & (DOWN | ERROR):
            return s
        assert now() - t0 < ns, f"channel {c}: nobody has noticed the lost link, STAT {s:#x}, interrupt {t.get('irq')}"
        await Timer(100, "ns")


async def repair(t, c, how, look, tries=5):
    """The firmware's way back (Two.new_link), again if the link goes away in the middle of it. Returns how often it was needed."""
    for n in range(1, tries + 1):
        try:
            ns, cause = await t.new_link(c, 1 if how == "link" else None)
            look(f"channel {c}: link up again after {ns:.0f} ns, cause {cause:#x}")
            await t.quiet()
            return n
        except AssertionError as e:
            look(f"channel {c}: attempt {n} has failed: {str(e)[:150]}")
            how = "link"
    raise AssertionError(f"channel {c}: the link does not come back in {tries} attempts")


async def lost(t, how="link", seed=0, times=1, gap=(0, 6000), second=False, retry_host=0, shift_pm=0, rber=0.0, both=False, other=False, wait=0, patience=120_000):
    """The link of one channel is lost `times` times while pages are under way, and repaired each time; nothing else is reset. The layers have to go on by
    themselves, with right sums. second: it is lost while pages are read a second time (the last first read of a page has just failed). gap: ns from the end of
    a repair to the next loss. both: both channels at the same moment. other: the next loss hits the other channel. wait: ns that the firmware takes before it reacts."""
    d, look = t.dut, Look(t)
    t.rng.seed(1000 + seed)
    c = t.rng.randrange(NCH)
    if second:
        d.f_shift_pm.value, d.f_rber.value = shift_pm or 400, int((rber or 1e-4) * 2**32)
    t.open_channel = functools.partial(Two.open_channel, t, retry_host=retry_host)
    await t.every(t.open_channel)
    await t.quiet()
    assert not t.get("irq"), "an interrupt without a cause"
    d.cfg_layers.value = t.n_layers

    async def all_layers():
        for i in range(t.n_layers):
            look(f"layer {i} done after {await t.layer(i, patience=patience):.0f} ns")
    task = cocotb.start_soon(all_layers())
    each = 256 * t.nf * sum(t.shape.pages)
    goal = t.rng.randrange(each // 4, t.n_layers * each - (each // 2 if times == 1 else each))
    under_way = lambda c: 64 * t.get("n_orders", c) - t.get("n_words", c)
    await t.until(lambda: t.get("n_words", c) >= goal and under_way(c), 100_000, "words from the lanes", 10)
    hits = 0
    for k in range(times):
        if second:                                          # until a first read has just failed on this channel
            u = t.get("n_uecc", c)
            await t.until(lambda: t.get("n_uecc", c) > u and under_way(c), 60_000, "a page that has to be read again", 5)
            await Timer(t.rng.randrange(20, 700), "ns")
        assert not task.done(), "the layers are done before the link was lost"
        look(f"channel {c}: loss number {k + 1} ({how}), {under_way(c)} words under way")
        hits += under_way(c) > 0
        struck = [c, 1 - c] if both else [c]
        for x in struck:
            await strike(t, x, how)
        for x in struck:
            s = await noticed(t, x)
        look(f"channel {c}: noticed, STAT {s:#x}")
        await Timer(wait or 10, "ns")
        for x in struck:
            await repair(t, x, how, look)
        if k + 1 < times:
            await Timer(t.rng.randrange(*gap), "ns")
            if other:
                c = 1 - c
    t0 = now()
    await task
    look(f"all layers done {now() - t0:.0f} ns after the last repair")
    t.check_words(t.n_layers)
    assert hits == times, f"only {hits} of {times} losses hit pages under way"
    t.log(f"RESULT {how} lost {times} times, seed {seed}, second reads {second}, by the {'lane' if retry_host else 'base die'}: the layers went on by themselves, all {t.sums} sums right, "
          f"{t.get('n_uecc')and [t.get('n_uecc', x) for x in t.all]} words not correctable at first")


async def second_half(t, share=0.01, both_ways=True):
    """Layers while the test itself damages one bit in the second half (bits 1,024 to 2,047) of one flit of a hundred, both ways, before the PHY takes it."""
    d, n = t.dut, {"n": 0, "d": 0}

    async def spoil(side):
        name, v, i, r = f"{side}_lp_data", f"{side}_lp_valid", f"{side}_lp_irdy", f"{side}_pl_trdy"
        while True:
            await Timer(t.rng.randrange(20, int(2 / share)), "ns")
            c = t.rng.randrange(NCH)
            for _ in range(500):                            # the next flit with something in it
                await Timer(1000, "ps")
                if t.get(v, c) and t.get(i, c) and t.get(r, c) and int(getattr(d, name).value) >> (2048 * c + 6) & 3 == 3:
                    break
            else:
                continue
            getattr(d, name).value = int(getattr(d, name).value) ^ 1 << 2048 * c + t.rng.randrange(1024, 2048)
            n[side] += 1
    tasks = [cocotb.start_soon(spoil(s)) for s in ("n", "d")[:1 + both_ways]]
    before = [await t.counters(c) for c in t.all]
    try:
        await t.run()
    finally:
        [x.cancel() for x in tasks]
        after = [await t.counters(c) for c in t.all]
        there = [[await t.rd(c, LINK + 4 * k, mmio=0) for k in range(8)] for c in t.all]
        t.log(f"flits damaged by the test {n}; wrong check sums at the compute die {[a['crc errors'] - b['crc errors'] for a, b in zip(after, before)]}, at the base die {[x[1] for x in there]}")


async def early(t, late=0, layers=None, patience=30_000, wait=0):
    """The compute die is reset (the base die ends its links first, as in Two.new_engine). late=0: the engine has its layers already when it comes out of its
    reset, as in the speed run; late=1: it gets them when the links are up and the channels open again, as in the small tests. The pages are in the flash."""
    d, look, n = t.dut, Look(t), layers or t.n_layers
    await t.every(lambda c: t.wr(c, BUCR, RESET_KEY | 1))
    d.cfg_layers.value, d.rst_n.value = 0, 0
    await Timer(500, "ns")
    d.cfg_layers.value = 0 if late else n
    await Timer(500, "ns")
    look(f"reset of the compute die ends, {'no layers yet' if late else f'{n} layers set'}")
    t0 = now()
    d.rst_n.value = 1
    first = None
    for _ in range(200):
        await Timer(1, "ns")
        if first is None and t.get("n_orders"):
            first = now() - t0
    look(f"first order for pages {first} ns after the reset")
    ups = await t.every(t.link_up)
    look(f"both links up (after {ups} ns more)")
    await t.every(t.ready_again)
    t.rewind()
    look("channels ready and open")
    if wait:
        await Timer(wait, "ns")
        look(f"{wait} ns later")
    d.cfg_layers.value = n
    try:
        for i in range(n):
            look(f"layer {i} done after {await t.layer(i, patience=patience):.0f} ns")
    except Stuck as e:
        look(f"STUCK: {e}")
        for c in t.all:
            t.log(f"channel {c}: STAT {await t.reg(c, STAT):#x} CTL {await t.reg(c, CTL):#x} compute die {await t.counters(c)}")
            t.log(f"channel {c}: link of the base die {[hex(await t.rd(c, LINK + 4 * k, mmio=0)) for k in range(8)]} pages sensed {t.get('senses', c)}")
        raise
    t.check_words(n)
    t.log(f"RESULT layers ordered {'late' if late else 'early'}: all {t.sums} sums right")


# ------------------------------------------------------------- the engineer's own scenes (test_two.py), with a new seed
async def eng_errors(t, seed=0):
    """From stage A: flash written and layers played with errors on the wires and in the flash. The one who repeats a read is chosen by cocotb.RANDOM_SEED there."""
    import test_two as tt
    t.rng.seed(2000 + seed)
    for name, value in WORN.items():
        getattr(t.dut, name).value = value
    t.dut.w_err.value = FLIPS
    await t.load()
    await tt.errors(t)


async def eng_lost(t, how="link", seed=0, warned=True, repaired=False):
    """From stage B: the engineer's scene of a lost link with the circuits as they are."""
    import test_two as tt
    t.rng.seed(3000 + seed)
    await tt.lost(t, how, warned, repaired)


async def lost_while_writing(t, seed=0, times=1):
    """From stage A: the link of a channel is lost while the experts are being written. What does the flash hold afterwards? The pages of the lost session get no answer; the
    writer of the bench cannot repeat them, so this asks only: does the base die come back, and does it take the same blocks again from their first page?"""
    raise NotImplementedError


async def lost_at(t, at="start", how="link", seed=0, both=False, retry_host=0, wait=0, patience=120_000):
    """As `lost`, once and at a chosen moment. start: pages have been ordered, none of their words has come back. edge: the last words of a layer leave the lanes while pages of
    the next one are under way. sums: all sums of a layer are out and the next layer is started while the link is down."""
    d, look = t.dut, Look(t)
    t.rng.seed(5000 + seed)
    c = t.rng.randrange(NCH)
    struck = [c, 1 - c] if both else [c]
    t.open_channel = functools.partial(Two.open_channel, t, retry_host=retry_host)
    await t.every(t.open_channel)
    await t.quiet()
    each, k = 256 * t.nf * sum(t.shape.pages), t.rng.randrange(1, t.n_layers)
    words, orders = (lambda x: t.get("n_words", x)), (lambda x: 64 * t.get("n_orders", x))
    seen = {}

    async def hit():
        for x in struck:
            seen[x] = (words(x), orders(x))
            await strike(t, x, how)
        look(f"channel(s) {struck}: loss ({how}) at '{at}', " + "; ".join(f"channel {x}: {o - w} words under way, {w - k * each} words behind the end of layer {k - 1}, {o - k * each} ordered behind it"
                                                                             for x, (w, o) in seen.items()))
    d.cfg_layers.value = t.n_layers

    async def all_layers():
        for i in range(t.n_layers):
            look(f"layer {i} done after {await t.layer(i, patience=patience):.0f} ns")
            if at == "sums" and i == k - 1:
                await hit()
    task = cocotb.start_soon(all_layers())
    if at == "start":
        await t.until(lambda: orders(c), 20_000, "the first order for a page", 1)
        await Timer(t.rng.randrange(0, 150), "ns")
        assert not words(c), "too late: words have come back"
        await hit()
    elif at == "edge":
        near = t.rng.randrange(0, 512)
        await t.until(lambda: words(c) >= k * each - near, 200_000, "the end of a layer in the lanes", 1)
        await hit()
    else:
        await t.until(lambda: seen, 200_000, "the sums of a layer", 20)
    for x in struck:
        s = await noticed(t, x)
        look(f"channel {x}: noticed, STAT {s:#x}")
    await Timer(wait or 10, "ns")
    for x in struck:
        await repair(t, x, how, look)
    t0 = now()
    await task
    look(f"all layers done {now() - t0:.0f} ns after the repair")
    t.check_words(t.n_layers)
    assert all(o > w for w, o in seen.values()), f"nothing was under way: {seen}"
    t.log(f"RESULT {how} lost at '{at}', seed {seed}, channels {struck}, words under way {[o - w for w, o in seen.values()]}: the layers went on by themselves, all {t.sums} sums right")


async def short_ctl(t, ds=((16, 20), (24, 28)), seed=0, hold=15_000, patience=200_000):
    """The program resets only its own end of the link, for d cycles, and tells the base die nothing (two writes to CTL, d cycles apart; ds: per loss the d of
    channel 0 and of channel 1). Does the link come back by itself, and is any word wrong then? If it does not come back, the instruction with BUCR 01 follows."""
    d, look = t.dut, Look(t)
    t.rng.seed(2000 + seed)
    await t.every(t.open_channel)
    await t.quiet()
    d.cfg_layers.value = t.n_layers

    async def all_layers():
        for i in range(t.n_layers):
            look(f"layer {i} done after {await t.layer(i, patience=patience):.0f} ns")
    task = cocotb.start_soon(all_layers())
    under_way = lambda c: 64 * t.get("n_orders", c) - t.get("n_words", c)
    goal = t.rng.randrange(1000, 4000)
    await t.until(lambda: all(t.get("n_words", c) >= goal and under_way(c) for c in t.all), 100_000, "words from the lanes", 10)
    hits, back_by_itself = 0, 0
    for k, pair in enumerate(ds):
        if task.done():
            look(f"loss number {k + 1}: too late, the layers are done")
            break
        plan, used = [], set()
        for c, n in enumerate(pair):
            at = 2 * c
            while at in used or at + n in used:
                at += 1
            used |= {at, at + n}
            plan += [(at, c, 0x100), (at + n, c, 0x103)]
        look(f"loss number {k + 1}: own ends in reset for {pair} cycles, {[under_way(c) for c in t.all]} words under way")
        hits += any(under_way(c) for c in t.all)
        async with t.chain:
            old, t0 = t.get("n_ca"), 0
            for at, c, v in sorted(plan):
                await Timer(at - t0, "ns") if at > t0 else None
                t0 = at
                d.cs.value = c << 49 | 1 << 48 | CTL << 32 | v
                t.turn("cs_go")
            await Timer(100, "ns")
        seen, t0 = {c: [] for c in t.all}, now()
        while now() - t0 < hold:
            for c in t.all:
                s = await t.reg(c, STAT) & (READY | DOWN | ERROR)
                if not seen[c] or seen[c][-1][1] != s:
                    seen[c].append((round(now() - t0), s))
            await Timer(200, "ns")
        look(f"STAT afterwards (READY {READY:#x}, DOWN {DOWN:#x}, ERROR {ERROR:#x}): " + "; ".join(f"channel {c}: " + ", ".join(f"{a} ns {s:#x}" for a, s in seen[c]) for c in t.all))
        for c in t.all:
            if seen[c][-1][1] == READY:
                back_by_itself += 1
                look(f"channel {c}: the link is there again without BUCR, base die: cause {await t.rd(c, CAUSE, mmio=0):#x}")
            else:
                await repair(t, c, "link", look)
    await task
    look("all layers done")
    t.check_words(t.n_layers)
    t.log(f"RESULT own ends in reset for {ds} cycles: {hits} losses, {back_by_itself} links came back without BUCR; all {t.sums} sums right, wrong words {t.get('n_wrong')}, lost pages {t.get('n_lost')}")
