"""The block management against its table of states."""
import json

import cocotb

from bench import *


@cocotb.test()
async def first_steps(dut):
    """One block from its first page to a rewrite, without and with KEEP."""
    t = await Bench(dut).start()
    m = t.m
    await t.read_all([0, 1])
    await t.fill(2, 0)
    await t.fill(3, 1, 3)
    need(await t.write(3, 1, 5) == 6, "a page was left out")
    need(await t.write(3, 1, 1) == 6, "a page twice")
    await t.read_all([0, 1])
    await t.fill(2, 0, 4)
    t.settings(keep=1)
    await t.fill(2, 0, 4)
    await t.read_all([0])
    await t.write(2, 0, 4, fail=1)
    need(await t.write(2, 0, 5) == 6, "a page behind a failed one")
    await t.read_all([0])
    await t.fill(2, 0)
    await t.read_all([0])
    await t.rest()
    dut._log.info("%s", m.count)


class Traffic:
    """Everything at random, within the rules that the write path has to keep to."""
    def __init__(self, t, write=0.08, look=0.5, ev=0.3, lost=0.004, fail=0.03, erfail=0.05, jobs=0.0004, regs=0.002, wrong=0.05, slow=0.3, hot=0.5):
        self.t, self.r = t, t.rng
        self.write, self.look, self.ev, self.lost, self.fail, self.erfail = write, look, ev, lost, fail, erfail
        self.jobs, self.regs, self.wrong, self.slow, self.hot = jobs, regs, wrong, slow, hot
        self.on = True
        self.clear()
        t.er_take = t.ib_take = t.lv_take = lambda: self.r.random() >= self.slow
        t.er_go = self.er_go
        t.answered = self.answered
        self.few = [(self.r.randrange(NB), self.r.randrange(NP)) for _ in range(6)]     # these are read more often

    def clear(self):
        self.unit = {}                      # {(b, p): [phase, page, cycle]}
        self.zero = {}                      # {p: block whose page 0 is on its way}
        self.tokens = [8, 8]                # lost pages that the design has to be able to take

    def er_go(self, p, n):
        t, r = self.t, self.r
        t.ed_todo.append((t.k + WAIT_EV + r.randrange(120), p, int(r.random() < self.erfail)))
        t.ed_todo = deque(sorted(t.ed_todo))

    def answered(self, b, p, g, n):
        if not self.t.m.e[b, p].blank and self.r.random() < self.ev and len(self.t.evq[p & 1]) < 3:
            self.t.evq[p & 1].append((b, p, n))

    def block(self):
        r = self.r
        return r.choice(self.few) if r.random() < self.hot else (r.randrange(NB), r.randrange(NP))

    # ---------------------------------------------------------------- write path
    def start(self):
        t, m, r = self.t, self.t.m, self.r
        b, p = self.block()
        if (b, p) in self.unit:
            return
        e = m.e[b, p]
        g = 0 if e.failed or e.blank or e.next == PAGES else e.next
        if r.random() < self.wrong:
            g = r.choice((0, r.randrange(PAGES)))
        if r.random() < 0.1:
            t.ask(ASK, b, p, g)
        if g == 0:
            if p in self.zero:
                return
            self.zero[p] = b
        self.unit[b, p] = u = ["open", g, 0]
        t.ask(OPEN, b, p, g, lambda *a: self.opened(b, p, u, a))

    def opened(self, b, p, u, a):
        if a[0] == 0:
            u[0], u[2] = "prog", self.t.k + WAIT_EV + self.r.randrange(60)
        else:
            self.over(b, p, u)

    def over(self, b, p, u):
        del self.unit[b, p]
        if u[1] == 0:
            del self.zero[p]

    def report(self):
        t, r = self.t, self.r
        for (b, p), u in list(self.unit.items()):
            if u[0] == "prog" and t.k >= u[2]:
                g = u[1]
                u[0] = "report"
                if g == 0 and r.random() < self.erfail:
                    t.ask(ERFAIL, b, p, 0, lambda *a, b=b, p=p, u=u: self.opened(b, p, u, a))
                else:
                    t.ask(FAIL if r.random() < self.fail else DONE, b, p, g, lambda *a, b=b, p=p, u=u: self.over(b, p, u))

    # ---------------------------------------------------------------- all the others
    def tick(self):
        t, m, r = self.t, self.t.m, self.r
        if self.unit:
            self.report()
        if not self.on:
            return
        if r.random() < self.write and len(t.wq) < 4:
            self.start()
        if r.random() < self.look:
            b, p = self.block()
            t.lk_q.append((r.choice((b, b, b, b, NB + r.randrange(NB))), p))
        for c in range(2):
            if r.random() < self.look:
                b, p = self.block()
                t.mp_q[c].append((b, p & ~1 | c, r.randrange(PAGES)))
            self.tokens[c] = min(8, self.tokens[c] + 1 / 16)
            if self.tokens[c] >= 1 and r.random() < self.lost:
                self.tokens[c] -= 1
                b, p = self.block()
                t.ue_q[c].append((r.choice((b,) * 9 + (NB + r.randrange(NB),)), p & ~1 | c, r.randrange(PAGES)))
        if r.random() < self.jobs and t.job is None:
            self.job()
        if t.stop:
            if r.random() < 0.01:
                t.stop = 0
        elif m.job_e and not m.job_e["todo"] and r.random() < 0.0003:
            t.stop = 1
        if r.random() < self.regs:
            what = r.randrange(3)
            if what == 0 and t.bm_new is None:
                t.bm_new = r.randrange(3)
            elif what == 1 and t.bq_new is None:
                t.bq_new = self.block()
            elif len(t.tb) < 3:
                sel = r.randrange(2)
                t.tb.append((0, sel, r.randrange(NX + 1 if sel else NB), r.randrange(NP), t.check_tb))

    def job(self):
        t, m, r = self.t, self.t.m, self.r
        op = r.choice((SWAP, SWAP, ERASE, CLEAR, LETGO))
        if op == ERASE and (m.job_e or m.job_s or t.stop):
            return
        if m.job_s:
            return
        zones = r.choice((1 << r.randrange(ZONES), r.getrandbits(ZONES), (1 << ZONES) - 1, 0, 1 << r.randrange(32)))
        a, b = r.randrange(ZONES), r.randrange(ZONES)
        if r.random() < 0.1:
            a = r.randrange(32)
        t.job = (op, a, b, zones)

    async def run(self, cycles):
        for _ in range(cycles):
            await self.t.cycle()
            self.tick()

    async def rest(self):
        self.on, self.t.stop = False, 0
        while self.unit or self.t.wq or self.t.asked:
            await self.t.cycle()
            self.tick()
        await self.t.rest()
        self.on = True


def tables(t, bad=0.1, pec=6, lost=0.1):
    """A device that has been in use for a while: everything blank, wear and factory marks at random."""
    m, r = t.m, t.rng
    for p in range(NP):
        for n in range(NX):
            x = m.f[p][n]
            x.pec, x.lost = r.randrange(pec + 1), int(r.random() < lost)
            if r.random() < bad:
                x.state, x.pec, x.lost = BAD, 0, 0
        good = [n for n in range(NX) if m.f[p][n].state != BAD]
        r.shuffle(good)
        for b in range(NB):
            e = m.e[b, p]
            e.phys = good.pop() if good else NONE


def said(t):
    """How often every transition came about; run.py adds up the tests."""
    t.d._log.info("%d cycles; %s", t.k, "; ".join(f"{k}: {v}" for k, v in sorted(t.m.count.items())))
    with open(Path(os.environ["WORK"]) / "count.txt", "a") as f:
        f.write(json.dumps(t.m.count) + "\n")


def anything(r):
    return dict(wls=r.choice((1, 2)), keep=r.randrange(2), rd_limit=r.choice((10, 50, 200)), lost_limit=r.randrange(4))


def plane(t, p, spares):
    """Blocks 0 .. NB-1 of the host in physical blocks 0 .. NB-1, `spares` free ones behind them, the others bad from the factory."""
    for n in range(NB, NX):
        t.m.f[p][n].state = FREE if n < NB + spares else BAD


def lose(t, b, p, g):
    t.ue_q[p & 1].append((b, p, g))


async def lost(t, b, p, g, told):
    """A lost page. Is the host told that the block is gone?"""
    t.told[p & 1].clear()
    lose(t, b, p, g)
    await t.cycle(30)
    need(list(t.told[p & 1]) == [told], f"ue_retire = {list(t.told[p & 1])} instead of {told}")


def expect(got, want, what):
    need(got == want, f"{what}: {got} instead of {want}")


@cocotb.test()
async def spare_blocks(dut):
    """What page 0 does when free blocks run out: KEEP goes first, a healthy block is never retired."""
    t = Bench(dut, wls=1, keep=1, lost_limit=2)
    m = t.m
    for p in range(NP):
        plane(t, p, (0, 0, 1, 0, 1, 2)[p] if p < 6 else SPARES)
    await t.start()

    # plane 0: no spare block at all. A rewrite happens in place, although KEEP is on; the event says so
    await t.fill(0, 0)
    expect(await t.write(0, 0, 0), 0, "rewrite without a spare block")
    expect(m.count.get("in place, no free block, KEEP"), 1, "in place")
    await t.read_all([0])

    # plane 1: the same, then its block goes bad, and the host loses one block of its capacity
    await t.fill(1, 1)
    expect(await t.write(1, 1, 0, fail=1), 7, "failed program")
    expect(await t.write(1, 1, 3), 6, "page behind a failure")
    expect(await t.write(1, 1, 0), 8, "no block left")
    for op in (ASK, OPEN):
        for g in (0, 3):
            expect((await t.question(op, 1, 1, g))[:2], (1, 0), "retired block")
    await t.read_all([1])

    # plane 2: one spare block, held by the rewrite of block 0. Block 1 goes bad: it has to wait, and is not retired
    for b in (0, 1):
        await t.fill(b, 2)
    for g in range(3):
        expect(await t.write(0, 2, g), 0, "rewrite with KEEP")
    expect(await t.write(1, 2, 0, fail=1), 7, "failed program")
    for _ in range(3):
        expect(await t.write(1, 2, 0), 4, "later again")
    await t.read_all([2])
    for g in range(3, PAGES):
        expect(await t.write(0, 2, g), 0, "rewrite goes on")
    await t.fill(1, 2)
    await t.read_all([2])

    # plane 3: no spare block, two lost pages: the second one costs the block
    await t.fill(2, 3)
    await lost(t, 2, 3, 1, 0)
    await lost(t, 2, 3, 1, 1)
    await lost(t, 2, 3, 1, 0)
    expect((await t.question(OPEN, 2, 3, 0))[0], 1, "block given up by a read")
    await t.read_all([3])

    # plane 4: a rewrite with KEEP fails in the middle, there is no other block: it goes back to the old one
    await t.fill(3, 4)
    for g in range(4):
        expect(await t.write(3, 4, g), 0, "rewrite with KEEP")
    expect(await t.write(3, 4, 4, fail=1), 7, "failed program")
    await t.read_all([4])                                   # new pages 0..3, old ones from 4 on
    await t.fill(3, 4)
    expect(m.count.get("moves to its own old block"), 1, "own old block")
    await t.read_all([4])

    # plane 5: two spare blocks. Lost pages count for the block they were read from; a weak one is not used again
    await t.fill(5, 5)
    for g in range(3):
        expect(await t.write(5, 5, g), 0, "rewrite with KEEP")
    e = m.e[5, 5]
    await lost(t, 5, 5, 1, 0)                               # in the new block
    expect((m.f[5][e.phys].lost, m.f[5][e.old].lost), (1, 0), "lost pages of the new and the old block")
    for _ in range(2):
        await lost(t, 5, 5, 6, 0)                           # in the old one
    expect((m.f[5][e.phys].lost, m.f[5][e.old].lost), (1, 2), "lost pages of the new and the old block")
    old = e.old
    for g in range(3, PAGES):
        expect(await t.write(5, 5, g), 0, "rewrite goes on")
    expect(m.f[5][old].state, BAD, "state of a weak block after its release")

    # plane 6: every erase fails, one block after the other
    await t.fill(0, 6)
    expect(await t.write(0, 6, 0, erfail=SPARES + 2), 8, "every erase fails")
    await t.read_all([6])

    # plane 7: the same with success at the last block
    await t.fill(0, 7)
    expect(await t.write(0, 7, 0, erfail=SPARES), 0, "all but the last erase fail")
    await t.read_all([7])
    await t.rest()
    said(t)


@cocotb.test()
async def host_levels(dut):
    """WLS = 10b: the block stays where it is, as long as it is good and KEEP is off."""
    t = await Bench(dut, wls=2, keep=0).start()
    m = t.m
    for _ in range(5):
        await t.fill(3, 2)
        expect(m.e[3, 2].phys, 3, "physical block")
    expect(m.f[2][3].pec, 5, "erase cycles")
    expect(await t.write(3, 2, 0, fail=1), 7, "failed program")
    expect(t.m.flags(3, 2), (0, 0, 1), "flags of a block whose first page has failed")
    await t.fill(3, 2)
    need(m.e[3, 2].phys >= NB, "a bad block is left")
    await t.read_all([2])
    await t.rest()


@cocotb.test()
async def jobs(dut):
    """Secure Erase, zone swap, clear and the end of rewrites, one after the other, each with a look at every page."""
    t = Bench(dut, wls=1, keep=1, lost_limit=2)
    m, r = t.m, t.rng
    m.f[0][NB].state = BAD                                  # one bad block from the factory, must never be erased
    await t.start()
    for p in range(0, NP, 3):
        for b in range(NB):
            await t.fill(b, p, r.randrange(1, PAGES + 1))
    for p in range(0, NP, 3):                               # rewrites that have not come to their end, and one that has failed
        for g in range(3):
            expect(await t.write(1, p, g), 0, "rewrite")
    expect(await t.write(1, 3, 3, fail=1), 7, "failed program")
    await lost(t, 2, 6, 0, 0)

    # zones 0 and 1 change places: both are empty afterwards
    expect(await t.job_done(SWAP, 0, 1), 0, "swap")
    for p in range(NP):
        need(all(m.e[b, p].blank for b in range(2 << ZB)), "swapped zones are not empty")
        need(p % 3 == 0 or [m.e[b, p].phys for b in range(4)] == [2, 3, 0, 1], "physical blocks of swapped zones")
    await t.read_all()
    for a, b in ((0, 0), (0, ZONES), (31, 1)):
        expect(await t.job_done(SWAP, a, b), 1, "swap of zones that do not exist")
    await t.fill(0, 0)
    # a rewrite is given up by the host: the old block is free again
    await t.fill(4, 1)
    for g in range(2):
        expect(await t.write(4, 1, g), 0, "rewrite")
    free = sum(x.state == FREE for x in m.f[1])
    expect(await t.job_done(LETGO, zones=1 << (4 >> ZB)), 0, "end of rewrites")
    expect(sum(x.state == FREE for x in m.f[1]), free + 1, "free blocks")
    await t.read_all()
    expect(await t.write(4, 1, 2), 0, "the block goes on from there")
    # lost pages forgotten
    need(any(x.lost for f in m.f for x in f), "no lost page to be forgotten")
    expect(await t.job_done(CLEAR, zones=(1 << ZONES) - 1), 0, "clear")
    need(not any(m.f[p][m.e[b, p].phys].lost for b, p in m.e), "lost pages not forgotten")
    # one zone is erased, its neighbours stay
    await t.fill(6, 0)
    await t.fill(6, 1)
    await t.fill(4, 0)
    expect(await t.job_done(ERASE, zones=1 << (6 >> ZB)), 0, "Secure Erase of a zone")
    need(m.e[6, 0].blank and m.e[6, 1].blank and not m.e[4, 0].blank, "wrong zone erased")
    await t.read_all()
    expect(await t.job_done(ERASE, zones=1 << ZONES), 1, "Secure Erase of a zone that does not exist")
    # everything is erased. Meanwhile other jobs go on
    for p in range(NP):
        for b in (0, 5):
            await t.fill(b, p)
    await t.job_done(ERASE, zones=(1 << ZONES) - 1, wait=False)
    await t.until(lambda: m.job_e and not m.job_e["todo"], "end of the first part")
    expect(await t.job_done(SWAP, 1, 2), 0, "swap during a Secure Erase")
    expect(await t.job_done(CLEAR, zones=1), 0, "clear during a Secure Erase")
    need(m.job_e is not None, "the Secure Erase was too short for this test")
    await t.until(lambda: ERASE in t.done, "end of the Secure Erase", 60000)
    expect(t.done[ERASE][0], 0, "Secure Erase of everything")
    need(all(m.e[k].blank for k in m.e), "not everything is empty")
    need(all(g is None for p in range(NP) for n in range(NX) if m.f[p][n].state != BAD for g in m.nand[p][n]), "not everything is erased")
    expect(m.f[0][NB].pec, 0, "erases of a block that is bad from the factory")
    # with failures: a good block, then only one that is bad anyway
    for bad, want in (({(3, 2)}, 2), ({(3, 2)}, 3), (set(), 0)):
        t.er_go = lambda p, n, bad=bad: t.ed_todo.append((t.k + 40, p, int((p, n) in bad)))
        expect(await t.job_done(ERASE, zones=1), want, "Secure Erase with failures")
    expect(m.f[3][2].state, BAD, "a block whose erase has failed")
    # an orderly stop ends it early
    await t.job_done(ERASE, zones=1, wait=False)
    await t.until(lambda: m.job_e and len(m.job_e["erased"]) >= 2 * NP, "half of the Secure Erase")
    t.stop = 1
    await t.until(lambda: ERASE in t.done, "end of a Secure Erase that is cut short", 1000)
    status, left = t.done[ERASE]
    need(status == 4 and 0 < left < NP * NX, f"Secure Erase cut short: status {status}, {left} blocks left")
    t.stop = 0
    expect(await t.job_done(ERASE, zones=1), 0, "Secure Erase after one that was cut short")
    await t.rest()
    said(t)


@cocotb.test()
async def bad_blocks_with_data(dut):
    """A block that has failed still holds the pages before the failure. A Secure Erase of other zones must leave them."""
    t = Bench(dut, wls=1, keep=0)
    m = t.m
    await t.start()
    await t.fill(0, 1)
    await t.fill(7, 1, 4)
    expect(await t.write(7, 1, 4, fail=1), 7, "failed program")
    n = m.e[7, 1].phys
    expect(await t.job_done(ERASE, zones=1), 0, "Secure Erase of zone 0")
    need((1, n) not in t.erased, "a bad block with data was erased")
    await t.read_all([1])
    await t.fill(7, 1)                                      # now nobody needs it any more
    t.erased.clear()
    expect(await t.job_done(ERASE, zones=1), 0, "Secure Erase of zone 0")
    need((1, n) in t.erased, "a bad block with old data was not erased")
    await t.rest()


@cocotb.test()
async def any_tables(dut):
    """The walk makes something consistent out of any contents of the tables."""
    t = Bench(dut)
    m, r = t.m, t.rng
    await t.start()
    for _ in range(6):
        for p in range(NP):
            for n in range(NX):
                m.f[p][n] = Phy(r.choice((FREE, USED, USED, BAD, TABLE)), r.randrange(4), r.getrandbits(16) if r.random() < 0.1 else r.randrange(20), r.getrandbits(20))
            for b in range(NB):
                pick = (lambda: b) if r.random() < 0.6 else (lambda: r.choice((r.randrange(NX), r.randrange(128), NONE)))
                m.e[b, p] = Entry(pick(), old=r.choice((r.randrange(NX), r.randrange(128))), next=r.randrange(PAGES + 1), over=r.randrange(2),
                                  **{k: int(r.random() < 0.2) for k in ("blank", "failed", "retired", "busy")}, keep=r.randrange(2))
        t.settings(**anything(r))
        t.inp["own"] = 1
        await t.cycle(3)
        t.load()
        await t.until(lambda: not t.tb, "writes of the tables")
        for f in m.f:                                       # the walk knows only good, used and bad
            for x in f[:NX]:
                x.state = FREE if x.state == TABLE else x.state
        await t.walk()
        await t.cycle(50)
    said(t)


@cocotb.test()
async def counters(dut):
    """Reads at full rate on both core-die channels, counted exactly; the limit; the largest value."""
    t = Bench(dut, rd_limit=100)
    m, r = t.m, t.rng
    full = 0xFFFFF
    m.f[4][2].reads, m.f[5][3].reads = full - 3, full
    await t.start()
    await t.fill(2, 4, 2)                                   # sets the count back to 0
    expect(m.f[4][2].reads, 0, "reads after an erase")
    await t.fill(1, 0, 1)
    await t.fill(1, 1, 1)
    # one read per cycle and channel, planes in turn, as the read path does it
    n, t0 = 8 * 30, t.k
    for i in range(n):
        for c in range(2):
            p = (2 * i + c) % NP
            t.evq[c].append((1, p, m.e[1, p].phys))
    await t.until(lambda: not any(t.evq), "ev_ready")
    need(t.k - t0 <= n + 3, f"{n} reads per channel took {t.k - t0} cycles")
    # reads of one and the same block: slower, but none is lost
    for i in range(50):
        t.evq[0].append((1, 2, m.e[1, 2].phys))
    await t.rest()
    # the limit: the read after the hundredth is reported, once
    b, p = 1, 0
    left = 101 - m.f[p][m.e[b, p].phys].reads
    for i in range(left):
        expect(m.e[b, p].over, 0, "over")
        t.evq[0].append((b, p, m.e[b, p].phys))
        await t.cycle(12)
    await t.cycle(20)
    expect(m.e[b, p].over, 1, "over after 101 reads")
    # a lower limit takes effect within 64 reads
    b, p = 1, 1
    await t.change(rd_limit=10)
    need(10 < m.f[p][m.e[b, p].phys].reads < 100 and not m.e[b, p].over, "preparation")
    for i in range(64):
        t.evq[1].append((b, p, m.e[b, p].phys))
    await t.until(lambda: m.e[b, p].over, "over with a lower limit", 1000)
    # the end of the scale (the count of a block in use, set by way of the tables)
    await t.rest()
    t.inp["own"] = 1
    await t.cycle(3)
    n = m.e[1, 6].phys
    m.f[6][n].reads = full - 3
    m.e[1, 6].blank, m.e[1, 6].next = 0, 1
    t.load()
    await t.until(lambda: not t.tb, "writes of the tables")
    await t.walk()
    for i in range(8):
        t.evq[0].append((1, 6, n))
    await t.until(lambda: not any(t.evq), "ev_ready")
    await t.rest()
    expect(m.f[6][n].reads, full, "reads at the end of the scale")


@cocotb.test()
async def full_rate_looks(dut):
    """Look-ups in every cycle, for flags and on both core-die channels, while the write path and the jobs change the tables."""
    t = Bench(dut)
    tables(t, bad=0.03)
    t.settings(wls=1, keep=1, rd_limit=1 << 19, lost_limit=2)
    await t.start()
    f = Traffic(t, write=0.3, look=1.0, ev=0.9, fail=0.01, erfail=0.02, jobs=0.002, slow=0)
    t.asked_for = 0
    await f.run(3000)
    need(len(t.lk_q) + sum(map(len, t.mp_q)) < 20, "look-ups had to wait")
    await f.rest()
    said(t)


@cocotb.test()
async def lost_at_any_moment(dut):
    """The last lost page of a block that has no spare, in every cycle around OPEN and DONE of its page 0 and its page 1."""
    for wls, keep in ((1, 0), (2, 0), (1, 1)):
        t = Bench(dut, wls=wls, keep=keep, lost_limit=1)
        m = t.m
        for p in range(NP):
            plane(t, p, 1)
        await t.start()
        d = 0
        for p in range(NP):
            m2 = [b for b in range(NB) if not m.e[b, p].retired]
            for b in m2[:4]:
                await t.fill(b, p, 1)
                if m.spare(p) > 0:                          # take the last spare block away
                    expect(await t.write(b, p, 1, fail=1), 7, "failed program")
                    await t.fill(b, p, 1)
                g = d & 1
                ans = []
                t.ask(OPEN, b, p, g, lambda *a: ans.append(a))
                for k in range(30):
                    if k == d // 2 % 30:
                        lose(t, b, p, 0)
                    await t.cycle()
                await t.until(lambda: ans, "wa_valid")
                if ans[0][0] == 0:
                    await t.cycle(WAIT_EV)
                    ans.clear()
                    t.ask(DONE, b, p, g, lambda *a: ans.append(a))
                    for k in range(30):
                        if k == d // 2 % 30:
                            lose(t, b, p, g)
                        await t.cycle()
                    await t.until(lambda: ans, "wa_valid")
                d += 1
        await t.read_all()
        await t.rest()
        said(t)


@cocotb.test()
async def random_traffic(dut):
    """Everything at once; now and then everything rests, all tables are compared and the settings change."""
    t = Bench(dut)
    tables(t)
    t.settings(**anything(t.rng))
    await t.start()
    f = Traffic(t)
    for _ in range(5):
        await f.run(4000)
        await f.rest()
        await t.change(**anything(t.rng))
    said(t)


@cocotb.test()
async def resets(dut):
    """A reset at any moment, then a warm start. What the host sees of every page is what it saw before, or what it wrote."""
    t = Bench(dut)
    tables(t, bad=0.05)
    t.settings(**anything(t.rng))
    await t.start()
    f = Traffic(t, write=0.15, jobs=0.002, fail=0.05, erfail=0.15)
    for _ in range(12):
        await f.run(t.rng.randrange(300, 1500))
        await t.reset()
        f.clear()
        await t.read_all()
        await t.change(**anything(t.rng))
    await f.run(2000)
    await f.rest()
    said(t)
