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
    for g, want in ((0, (0, 0)), (5, (6, 2))):
        expect((await t.question(ASK, 2, 0, g))[:2], want, "ASK for a block that has failed")
    await t.read_all([0])
    await t.fill(2, 0)
    await t.read_all([0])
    await t.rest()
    dut._log.info("%s", m.count)


class Traffic:
    """Everything at random, within the rules that the write path has to keep to."""
    def __init__(self, t, write=0.08, look=0.5, ev=0.3, lost=0.004, fail=0.03, erfail=0.05, jobs=0.0004, regs=0.002, wrong=0.05, slow=0.3, hot=0.5,
                 settings=0):
        self.t, self.r, self.settings = t, t.rng, settings
        self.write, self.look, self.ev, self.lost, self.fail, self.erfail = write, look, ev, lost, fail, erfail
        self.jobs, self.regs, self.wrong, self.slow, self.hot = jobs, regs, wrong, slow, hot
        self.on = True
        self.long = self.r.choice((120, 120, 1500))     # an erase takes up to so many cycles
        self.clear()
        t.er_take = t.ib_take = t.lv_take = lambda: self.r.random() >= self.slow
        t.er_go = self.er_go
        t.answered = self.answered
        self.few = [(self.r.randrange(NB), self.r.randrange(NP)) for _ in range(6)]     # these are read more often

    def clear(self):
        self.unit = {}                      # {(b, p): [phase, page, cycle]}
        self.zero = {}                      # {p: block whose page 0 is on its way}
        self.tokens = [8, 8]                # lost pages that the design has to be able to take
        self.again = [None, None]           # the last one

    def er_go(self, p, n):
        t, r = self.t, self.r
        t.ed_todo.append((t.k + WAIT_EV + r.randrange(self.long), p, int(r.random() < self.erfail)))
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
        if self.settings and r.random() < (0.6 if t.last["st"] != "IDLE" else self.settings):
            t.settings(**anything(r))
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
                if self.again[c] is None or r.random() < 0.7:
                    self.again[c] = r.choice((b,) * 9 + (NB + r.randrange(NB),)), p & ~1 | c, r.randrange(PAGES)
                t.ue_q[c].append(self.again[c])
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

    async def run(self, cycles, until=lambda: False):
        for _ in range(cycles):
            await self.t.cycle()
            self.tick()
            if until():
                break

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


async def lost(t, b, p, *pages):
    """Pages that are lost, one after the other."""
    for g in pages:
        lose(t, b, p, g)
        await t.cycle(30)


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

    # plane 3: no spare block, two lost pages. All others can be read until the next page 0; that is when the block is lost
    await t.fill(2, 3)
    await lost(t, 2, 3, 1, 1, 1)
    expect(m.f[3][2].lost, 1, "one page that is lost, read three times")
    await lost(t, 2, 3, 4)
    expect((m.f[3][2].lost, m.f[3][2].state, m.flags(2, 3)), (2, USED, (0, 0, 0)), "lost pages, state and flags of a weak block")
    await t.read_all([3])
    expect(await t.write(2, 3, 0), 8, "page 0 of a weak block, and there is no other one")
    expect((await t.question(OPEN, 2, 3, 0))[0], 1, "retired block")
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
    await lost(t, 5, 5, 1)                                  # in the new block
    expect((m.f[5][e.phys].lost, m.f[5][e.old].lost), (1, 0), "lost pages of the new and the old block")
    await lost(t, 5, 5, 6, 7)                               # in the old one
    expect((m.f[5][e.phys].lost, m.f[5][e.old].lost), (1, 2), "lost pages of the new and the old block")
    old = e.old
    for g in range(3, PAGES):
        expect(await t.write(5, 5, g), 0, "rewrite goes on")
    await t.cycle(4)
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
async def both_blocks_weak(dut):
    """The new and the old block of a rewrite with KEEP have both lost too many pages, and no block is free: page 0 gives both up. The host
    loses the block, or has to wait if another rewrite will set one free."""
    t = Bench(dut, wls=1, keep=1, lost_limit=1)
    m = t.m
    plane(t, 2, 1)
    await t.start()
    for p, answer in ((2, 8), (3, 4)):                      # plane 3 has two spare blocks, block 1 holds one of them
        for b in (0, 1)[:p - 1]:
            await t.fill(b, p)
            for g in range(2):
                expect(await t.write(b, p, g), 0, "rewrite with KEEP")
        two = m.e[0, p].phys, m.e[0, p].old
        await lost(t, 0, p, 1, 5)
        expect([m.f[p][n].lost for n in two], [1, 1], "lost pages of the new and the old block")
        await t.read_all([p])
        expect(await t.write(0, p, 0), answer, "page 0, and both blocks have lost too much")
        await t.cycle(10)
        expect([m.f[p][n].state for n in two], [BAD, BAD], "states of the two blocks")
        await t.read_all([p])
    for g in range(2, PAGES):
        expect(await t.write(1, 3, g), 0, "the other rewrite goes on")
    await t.fill(0, 3)
    await t.read_all([2, 3])
    await t.rest()
    said(t)


@cocotb.test()
async def tables_that_disagree(dut):
    """The entry says that a block is filled, the state of its physical block says bad. hbf_boot never leaves that behind (contents are believed
    only after an orderly stop), but no harm comes of it: the block is read, one more failure does not count it twice, page 0 leaves it for good."""
    t = Bench(dut, wls=1)
    m, p = t.m, 4
    await t.start()
    for b in (1, 2):
        await t.fill(b, p, 3)
    await t.rest()
    t.inp["own"] = 1
    await t.cycle(3)
    two = [m.e[b, p].phys for b in (1, 2)]
    for n in two:
        m.f[p][n].state = BAD
    t.load()
    await t.until(lambda: not t.tb, "writes of the tables")
    await t.walk()
    await t.read_all([p])
    expect((await t.write(1, p, 3, fail=1), await t.write(2, p, 3)), (7, 0), "page 3, with and without a failure")
    await t.read_all([p])
    await t.rest()                                          # among others the number of bad blocks
    for b in (1, 2):
        await t.fill(b, p)
    await t.read_all([p])
    await t.rest()
    expect([m.f[p][n].state for n in two], [BAD, BAD], "states of the two blocks")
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
    t.settings(keep=1)                                  # KEEP wins: a rewrite moves the block all the same
    n = m.e[3, 2].phys
    for g in range(PAGES - 1):
        expect(await t.write(3, 2, g), 0, "rewrite with KEEP")
        need(m.e[3, 2].phys != n and m.e[3, 2].old == n, "KEEP with WLS = 10b: the block has not moved")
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
    await lost(t, 2, 6, 0)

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
    # lost pages forgotten, also those of the old block of a rewrite. From then on they count again
    await t.fill(5, 4)
    expect(await t.write(5, 4, 0), 0, "rewrite")
    e = m.e[5, 4]
    for g, n in ((0, e.phys), (3, e.old)):
        for _ in range(2):
            await lost(t, 5, 4, g, g)
            expect(m.f[4][n].lost, 1, "lost pages of the block")
            await t.rest()                                  # a look into the tables, before the count is gone again
            expect(await t.job_done(CLEAR, zones=(1 << ZONES) - 1), 0, "clear")
            need(not any(m.f[p][n].lost for b, p in m.e for n in (m.e[b, p].phys, m.e[b, p].old)), "lost pages not forgotten")
    await lost(t, 5, 4, 4, 5)                               # two lost pages in the old block: a clear that only takes one off is seen
    expect(m.f[4][e.old].lost, 2, "two lost pages in the old block")
    await t.rest()
    expect(await t.job_done(CLEAR, zones=(1 << ZONES) - 1), 0, "clear")
    await t.rest()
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
    n = len(t.erased)
    expect(await t.job_done(ERASE, zones=(1 << ZONES) - 1), 0, "Secure Erase of nothing")
    expect(len(t.erased), n, "erases of blocks that are empty already")
    # with failures: a good block, then only one that is bad anyway
    await t.fill(1, 3, 2)
    n = m.e[1, 3].phys
    for bad, want in (({(3, n)}, 2), ({(3, n)}, 3), (set(), 0)):
        t.er_go = lambda p, n, bad=bad: t.ed_todo.append((t.k + 40, p, int((p, n) in bad)))
        expect(await t.job_done(ERASE, zones=1), want, "Secure Erase with failures")
    expect(m.f[3][n].state, BAD, "a block whose erase has failed")
    # an orderly stop ends it early
    for p in range(NP):
        for b in range(NB):
            await t.fill(b, p, 1)
    t.erased.clear()
    await t.job_done(ERASE, zones=(1 << ZONES) - 1, wait=False)
    await t.until(lambda: m.job_e and len(m.job_e["erased"]) >= 2 * NP, "half of the Secure Erase")
    t.stop = 1
    await t.until(lambda: ERASE in t.done, "end of a Secure Erase that is cut short", 1000)
    status, left = t.done[ERASE]
    need(status == 4 and 0 < left < NP * NX, f"Secure Erase cut short: status {status}, {left} blocks left")
    t.stop = 0
    expect(await t.job_done(ERASE, zones=(1 << ZONES) - 1), 0, "Secure Erase after one that was cut short")
    await t.rest()
    said(t)


@cocotb.test()
async def old_block_is_erased_meanwhile(dut):
    """Page 0 of a block without contents is on its way to another physical block when a Secure Erase takes the old one, in which nobody can
    read anything any more. Each end of page 0, before and after the end of that erase, which fails or not."""
    t = Bench(dut, wls=1, keep=0)
    m, held, b = t.m, set(), 2

    def er_go(p, n):
        held.add(p) if n == b else t.ed_todo.append((t.k + 20, p, 0))
    t.er_go = er_go
    for p in range(NP):
        plane(t, p, 1 if p % 4 == 3 else 2)
        m.f[p][b].pec = 100                                 # so page 0 goes to a free one
    await t.start()                                         # from here on every block may hold old data
    for p in range(NP):
        expect((await t.question(OPEN, b, p, 0))[0], 0, "OPEN of page 0")
        expect((m.e[b, p].phys, m.op[p]), (b, (b, NB)), "old block, block for page 0")
    await t.job_done(ERASE, zones=1, wait=False)            # of other blocks
    await t.until(lambda: len(held) == NP, "erases of the old blocks")

    async def erase_ends(p):
        t.ed_todo.append((t.k + 1, p, p >> 3 & 1))
        await t.until(lambda: m.fly[p] != b, "end of the erase")
    for p in range(NP):
        end, late, bad = p % 4, p >> 2 & 1, p >> 3 & 1
        if late:
            await erase_ends(p)
        await t.cycle(WAIT_EV)
        if end == 0:
            expect((await t.question(DONE, b, p, 0))[0], 0, "DONE of page 0")
            expect(m.e[b, p].phys, NB, "block of the new contents")
        elif end == 1:
            expect((await t.question(FAIL, b, p, 0))[0], 7, "FAIL of page 0")
            expect((m.e[b, p].phys, m.f[p][NB].state), (b, BAD), "block of the entry, state of the new one")
        else:                                               # the erase before page 0 has failed: is there another block?
            want = (0, NB + 1) if end == 2 else (4, None) if not late else (8, None) if bad else (0, b)
            a = await t.question(ERFAIL, b, p, 0)
            expect((a[0], None if a[0] else a[2]), want, "ERFAIL, other block for page 0")
            if a[0] == 0:
                await t.cycle(WAIT_EV)
                expect((await t.question(DONE, b, p, 0))[0], 0, "DONE of page 0")
        await t.read_all([p])
        if not late:
            await erase_ends(p)
        expect(m.f[p][b].state == BAD, bool(bad), "the old block is bad")
    await t.until(lambda: ERASE in t.done, "end of the Secure Erase", 60000)
    expect(t.done[ERASE][0], 2, "status: some erases have failed")
    for p in range(NP):
        if p & 11 == 11:                                    # one spare block, and that one and the old one are bad
            expect(await t.write(b, p, 0), 1 if p & 4 else 8, "page 0 without any block")
            continue
        for g in range(m.e[b, p].next, PAGES):
            expect(await t.write(b, p, g), 0, "the rest of the block")
    await t.read_all()
    await t.rest()
    said(t)


@cocotb.test()
async def erase_of_no_zone(dut):
    """A Secure Erase of a zone that does not exist, right after the start and after a Secure Erase that a reset has ended, with the engine
    busy when it comes. Nothing is erased for it. Three times in a row: the end of one lets the search of the next one go first."""
    t = Bench(dut)
    tables(t, bad=0)
    await t.start()
    for _ in range(6):
        n = len(t.erased)
        for _ in range(3):
            for _ in range(4):
                t.ask(ASK, 0, t.rng.randrange(NP), 0)
            await t.cycle(t.rng.randrange(8))
            expect(await t.job_done(ERASE, zones=1 << ZONES), 1, "Secure Erase of a zone that does not exist")
            await t.cycle(100)
            expect(len(t.erased), n, "erases")
        await t.job_done(ERASE, zones=(1 << ZONES) - 1, wait=False)
        await t.until(lambda: len(t.erased) > n + 3, "second part of a Secure Erase")
        await t.reset()


@cocotb.test()
async def jobs_meet_every_state(dut):
    """Zone jobs on blocks that are empty, half written, half rewritten, failed or retired. Some have a page under way,
    page 0 or another one: those are waited for."""
    t = Bench(dut, wls=1, lost_limit=3)
    m, r = t.m, t.rng
    for p in range(1, NP, 4):                               # no spare block here, and one block of the host is retired
        plane(t, p, 0)
        m.f[p][3].state = BAD
        m.e[3, p].empty(retired=1)
    await t.start()
    def page(b, p):
        e = m.e[b, p]
        return 0 if e.blank or e.failed or e.next == PAGES else e.next
    for op in (SWAP, CLEAR, LETGO, ERASE) * 2:
        planes, late = r.sample(range(NP), NP // 2), []
        t.settings(keep=0)
        for p in planes:
            for b in range(4):
                for _ in range(r.randrange(4)):
                    await t.write(b, p, page(b, p))
        t.settings(keep=1)
        for p in planes:
            for b in range(4):
                for g in range(r.choice((0, 0, 1, 2))):
                    await t.write(b, p, g)
                if r.random() < 0.1:
                    await t.write(b, p, page(b, p), fail=1)
            zero = False                                    # one page 0 in a plane
            for b in r.sample(range(4), 2):
                g = 0 if r.random() < 0.5 else page(b, p)
                if (g or not zero) and (await t.question(OPEN, b, p, g))[0] == 0:
                    late.append((b, p, g))
                    zero |= g == 0
        await t.job_done(op, 0, 1, 3, wait=False)
        r.shuffle(late)
        for b, p, g in late:
            await t.cycle(r.randrange(80))
            t.ask(FAIL if r.random() < 0.1 else DONE, b, p, g)
        await t.until(lambda: op in t.done, "ad_done", 60000)
        expect(t.done[op][0], 0, "status")
        await t.rest()
        await t.read_all(planes)
    said(t)


@cocotb.test()
async def bad_blocks_with_data(dut):
    """A block that has failed still holds the pages before the failure. A Secure Erase of other zones must leave them."""
    t = Bench(dut, wls=1, keep=0, lost_limit=3)
    m = t.m
    plane(t, 2, 0)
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
    # plane 2: a block with old data is given up at the page 0 of its new owner, because too many of its pages are lost
    await t.fill(0, 2, 2)
    await lost(t, 0, 2, 0, 1)
    expect(await t.job_done(SWAP, 0, 1), 0, "swap")
    expect(m.e[2, 2].phys, 0, "physical block")
    t.settings(lost_limit=2)
    expect(await t.write(2, 2, 0), 8, "no block left")
    expect(m.f[2][0].state, BAD, "the block that was given up")
    t.erased.clear()
    expect(await t.job_done(ERASE, zones=(1 << ZONES) - 1), 0, "Secure Erase")
    need((2, 0) in t.erased, "a block that was given up with old data was not erased")
    await t.rest()


@cocotb.test()
async def read_too_often_too_late(dut):
    """The report about a block that was read too often waits so long that the block has changed hands: nobody is marked for it."""
    t = Bench(dut, wls=1, keep=0, rd_limit=9)
    m = t.m
    await t.start()
    for b, p in ((0, 1), (0, 3), (1, 3), (0, 5), (1, 5), (0, 7)):
        await t.fill(b, p, 2)
    def read(b, p, times):
        t.evq[p & 1].extend([(b, p, m.e[b, p].phys)] * times)
    old = m.e[0, 1].phys
    expect((await t.question(OPEN, 0, 1, 0))[0], 0, "OPEN of page 0")
    t.lv_take = lambda: 0                                   # the log takes nothing: after three events the engine stands still
    for b, p in ((0, 3), (1, 3), (0, 5)):
        read(b, p, 10)
    await t.until(lambda: sum(e.over for e in m.e.values()) == 3, "three blocks that were read too often")
    read(0, 1, 10)
    await t.until(lambda: not any(t.evq), "reads")
    await t.cycle(WAIT_EV + 20)
    need(m.e[0, 1].phys == old and not m.e[0, 1].over, "the engine should stand still")
    t.ask(DONE, 0, 1, 0)
    await t.cycle(20)
    t.lv_take = lambda: 1
    await t.rest()
    need(m.e[0, 1].phys != old and m.f[1][old].reads == 10 and not m.e[0, 1].over, "block 0.1 has moved")
    expect(m.count.get("read too often, the block has moved on"), 1, "reports about a block that has moved on")
    said(t)


@cocotb.test()
async def page_0_beside_an_erase(dut):
    """The block that a Secure Erase has in hand is not taken for a page 0, whoever it belongs to."""
    t = Bench(dut, wls=1, keep=0)
    m, held, hold = t.m, [], {(1, NB), (2, 2), (3, 2)}

    def er_go(p, n):
        held.append((p, n)) if (p, n) in hold else t.ed_todo.append((t.k + 20, p, 0))
    t.er_go = er_go
    for p, spares in ((1, 2), (2, 0), (3, 1)):
        plane(t, p, spares)
    m.f[1][NB + 1].pec = 50
    await t.start()                                         # from here on every block may hold old data
    await t.fill(0, 1, 2)
    await t.fill(1, 3, 2)
    await t.job_done(ERASE, zones=2, wait=False)
    await t.until(lambda: len(held) == len(hold), "erases of these blocks")
    # plane 1: the free block with the fewest cycles is not there
    expect(await t.write(0, 1, 0), 0, "page 0")
    expect(m.e[0, 1].phys, NB + 1, "physical block")
    # plane 2: it is the block's own one, and there is no other
    expect(await t.write(2, 2, 0), 4, "page 0 of a block that is being erased")
    # plane 3: the same with a spare block. The one that is being erased is free then, but still not to be had
    await t.fill(2, 3, 2)
    expect((m.e[2, 3].phys, m.f[3][2].state), (NB, FREE), "new block, state of the old one")
    expect(await t.write(1, 3, 0), 0, "page 0")
    expect(m.e[1, 3].phys, 1, "physical block")
    t.ed_todo.extend((t.k + 1 + p, p, 0) for p, _ in held)
    hold.clear()
    await t.until(lambda: ERASE in t.done, "end of the Secure Erase", 60000)
    expect(t.done[ERASE][0], 0, "Secure Erase")
    await t.fill(2, 2, 2)
    await t.read_all([1, 2, 3])
    await t.rest()
    said(t)


@cocotb.test()
async def write_path_out_of_order(dut):
    """Mistakes of the write path. They get their answer and do no harm to the tables, nor to the pages that are under way."""
    t = Bench(dut, wls=1, keep=1)
    m = t.m
    await t.start()
    await t.fill(0, 1, 3)
    await t.fill(1, 1, 2)
    await t.fill(2, 1, 2)
    dut.misuse.value, m.strict = 1, False
    for op, g in ((DONE, 3), (DONE, 0), (FAIL, 3), (ERFAIL, 0)):
        expect((await t.question(op, 0, 1, g))[:2], (6, 1), "report without a page")
    expect((await t.question(OPEN, 0, 1, 3))[0], 0, "OPEN of page 3")
    expect((await t.question(OPEN, 0, 1, 3))[:2], (6, 1), "OPEN of page 3 for the second time")
    expect((await t.question(OPEN, 0, 1, 0))[:2], (6, 1), "OPEN of page 0 while page 3 is under way")
    expect((await t.question(DONE, 0, 1, 3))[0], 0, "DONE of page 3")
    expect((await t.question(OPEN, 1, 1, 0))[0], 0, "OPEN of page 0")
    expect((await t.question(OPEN, 2, 1, 0))[:2], (4, 0), "OPEN of another page 0 in the same plane")
    await t.read_all([1])
    expect((await t.question(DONE, 1, 1, 0))[0], 0, "DONE of page 0")
    expect((await t.question(OPEN, 2, 1, 2))[:2], (6, 2), "OPEN of page 2 behind a page 0 that was refused")
    dut.misuse.value, m.strict = 0, True
    await t.fill(2, 1)
    await t.read_all([1])
    await t.rest()
    said(t)


@cocotb.test()
async def page_0_refused(dut):
    """Page 0 is refused with 0x4: another page 0 of the plane is under way, or no block is free for a while. The old contents have one page,
    so page 1 of the refused contents would fit behind it. It is refused until page 0 comes again. What was there before stays readable."""
    t = Bench(dut)
    m = t.m
    for p in (6, 7):
        plane(t, p, 1)
    await t.start()

    async def next_page(b, p):
        for op in (ASK, OPEN):
            expect((await t.question(op, b, p, 1))[:2], (6, 2), "page 1 behind a page 0 that was refused")
    for p, (wls, keep) in enumerate(((1, 0), (1, 1), (2, 1))):
        t.settings(wls=wls, keep=keep, lost_limit=2)
        await t.fill(1, p, 2)
        await t.fill(2, p, 1)
        dut.misuse.value, m.strict = 1, False
        expect((await t.question(OPEN, 1, p, 0))[0], 0, "OPEN of page 0")
        expect((await t.question(OPEN, 2, p, 0))[:2], (4, 0), "OPEN of another page 0 in the same plane")
        await t.read_all([p])
        await next_page(2, p)
        await lost(t, 2, p, 0)
        expect(m.f[p][m.e[2, p].phys].lost, 1, "lost pages of the block that waits for its page 0")
        expect((await t.question(DONE, 1, p, 0))[0], 0, "DONE of page 0")
        await next_page(2, p)
        dut.misuse.value, m.strict = 0, True
        await t.fill(2, p)
        await t.read_all([p])
    for p, wls in ((6, 1), (7, 2)):                         # block 0 holds the only spare block, block 1 is weak
        t.settings(wls=wls, keep=1, lost_limit=1)
        await t.fill(0, p, 3)
        await t.fill(1, p, 1)
        for g in range(2):
            expect(await t.write(0, p, g), 0, "rewrite with KEEP")
        await lost(t, 1, p, 0)
        for _ in range(2):
            expect(await t.write(1, p, 0), 4, "page 0 without a free block")
            await next_page(1, p)
        await t.read_all([p])
        for g in range(2, PAGES):
            expect(await t.write(0, p, g), 0, "rewrite goes on")
        await next_page(1, p)
        await t.fill(1, p)
        await t.read_all([p])
    await t.rest()
    said(t)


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
    full = FULL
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
    t.settings(rd_limit=10)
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
    expect(m.f[6][n].reads, full - 63 + 4, "reads behind the end of the scale")


@cocotb.test()
async def limit_lowered(dut):
    """The limit falls to 1, far below the count of a block: it is reported with the next count that 64 divides, so within 64 reads.
    A report that finds the list full is made up for within 64 reads, too."""
    t = Bench(dut, rd_limit=1 << 19)
    m = t.m
    await t.start()

    async def read(b, p, times):
        t.evq[p & 1].extend([(b, p, m.e[b, p].phys)] * times)
        await t.until(lambda: not any(t.evq), "ev_ready")
        await t.cycle(20)
    for p, count in enumerate((5, 63, 64, 65, 200)):
        t.settings(rd_limit=1 << 19)
        await t.fill(1, p, 1)
        await read(1, p, count)
        t.settings(rd_limit=1)
        await t.cycle(4)
        n = 0
        while not m.e[1, p].over and n < 70:
            await read(1, p, 1)
            n += 1
        expect((m.f[p][m.e[1, p].phys].reads, n), (count + n, -count % 64 + 1), "count and reads until the report")
    # nobody takes the events: the engine stops, and the lists in front of it are full
    t.settings(rd_limit=10)
    hot = [(b, p) for p in (6, 7) for b in range(NB)]
    for b, p in hot:
        await t.fill(b, p, 1)
    t.lv_take = lambda: 0
    for b, p in hot:
        t.evq[p & 1].extend([(b, p, m.e[b, p].phys)] * 11)
    await t.until(lambda: not any(t.evq), "ev_ready")
    await t.cycle(100)
    t.lv_take = lambda: 1
    await t.rest()
    told = sum(m.e[x].over for x in hot)
    need(0 < told < len(hot), f"{told} of {len(hot)} reports have arrived: the lists were never full")
    for b, p in hot:
        await read(b, p, 64)
    expect(sum(m.e[x].over for x in hot), len(hot), "blocks that were read too often, after 64 more reads of each")
    await t.rest()
    said(t)


@cocotb.test()
async def reported_at_the_end_of_the_scale(dut):
    """A block is written again with KEEP while the host reads it all the time, and that takes long: the new physical block has
    been read more than 2**20 times before its last page is there. The host still has to hear that it wants a refresh."""
    t = Bench(dut, keep=1, rd_limit=1 << 19)
    m, (b, p) = t.m, (1, 6)
    await t.start()
    await t.fill(b, p)
    for g in range(3):
        expect(await t.write(b, p, g), 0, "rewrite")
    await t.rest()                                          # two seconds of reads: by way of the tables
    t.inp["own"] = 1
    await t.cycle(3)
    n = m.e[b, p].phys
    m.f[p][n].reads = FULL - 65
    t.load()
    await t.until(lambda: not t.tb, "writes of the tables")
    await t.walk()

    async def read(times):
        t.evq[0].extend([(b, p, n)] * times)
        await t.until(lambda: not any(t.evq), "ev_ready")
        await t.rest()
    await read(100)
    expect(m.e[b, p].over, 1, "reported during the rewrite")
    for g in range(3, PAGES):
        expect(await t.write(b, p, g), 0, "rewrite")
    expect((m.e[b, p].phys, m.e[b, p].keep, m.e[b, p].over), (n, 0, 0), "the rewrite is complete")
    await read(64)
    expect(m.e[b, p].over, 1, f"over, after {m.f[p][n].reads} reads and more")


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
async def lost_once_more(dut):
    """Whoever reads a lost page again does not make the block any worse. With new contents in it the same page counts again."""
    t = Bench(dut, wls=2, keep=0, lost_limit=3)             # rewrites stay in place
    m = t.m
    await t.start()
    for b, p in ((1, 2), (4, 2), (1, 3)):
        await t.fill(b, p)
    count = lambda b, p: m.f[p][m.e[b, p].phys].lost
    await lost(t, 1, 2, 5, 5, 5)
    expect(count(1, 2), 1, "one page, read three times")
    await lost(t, 1, 3, 5)
    await lost(t, 1, 2, 5)
    expect((count(1, 3), count(1, 2)), (1, 1), "a page of another plane, and the first one again")
    await lost(t, 4, 2, 5)
    expect(count(4, 2), 1, "the same page of another block")
    await lost(t, 1, 2, 6)
    expect(count(1, 2), 2, "another page of the block")
    await t.fill(4, 2)
    await lost(t, 1, 2, 6)
    expect(count(1, 2), 2, "once more, behind a rewrite of another block")
    await t.fill(1, 2)
    await lost(t, 1, 2, 6)
    expect(count(1, 2), 3, "the same page of the new contents")
    await t.rest()
    await t.read_all([2, 3])


@cocotb.test()
async def two_lost_pages(dut):
    """Two pages of a block are lost 1 to 4 cycles apart, in both core-die channels at once. Both count, whatever the block has lost before,
    and it is read as before. With the limit reached its next page 0 gives it up, once."""
    for limit in (1, 2, 3):
        t = Bench(dut, wls=2, lost_limit=limit)             # page 0 leaves a block only if it is weak
        m = t.m
        await t.start()
        bad = lambda: sum(x.state == BAD for f in m.f for x in f[:NX])
        cases = [(first, gap) for first in (limit - 2, limit - 1) if first >= 0 for gap in range(1, 5)]
        for i, (first, gap) in enumerate(cases):
            b, two = i % NB, (2 * i, 2 * i + 1)
            for p in two:
                await t.fill(b, p, 4)
                await lost(t, b, p, *range(first))
            for g in (2, 3):
                for p in two:
                    lose(t, b, p, g)
                await t.cycle(gap)
            await t.cycle(60)
            was, there = bad(), [m.e[b, p].phys for p in two]
            for p, n in zip(two, there):
                expect((m.f[p][n].lost, m.f[p][n].state, m.flags(b, p)), (min(3, first + 2), USED, (0, 0, 0)),
                       f"lost pages, state and flags with {first} lost before, {gap} cycles apart")
            await t.read_all(two)
            for _ in range(2):
                for p, n in zip(two, there):
                    await t.fill(b, p, 1)
                    need(m.e[b, p].phys != n, "page 0 in a block that has lost too much")
                await t.cycle(10)                           # a block is released right after the answer
                expect(bad(), was + 2, "bad blocks")
        await t.rest()
        said(t)


@cocotb.test()
async def lost_pages_all_at_once(dut):
    """More of them than the list to the engine holds. Some are not counted then, no block is harmed."""
    t = Bench(dut, wls=1, lost_limit=1)
    m = t.m
    await t.start()
    for p in range(NP):
        for b in range(NB):
            await t.fill(b, p, 1)
    for b in range(NB):
        for p in range(NP):
            lose(t, b, p, 0)
    await t.until(lambda: not any(t.ue_q), "lost pages")
    await t.rest()
    n = sum(x.lost for f in m.f for x in f[:NX])
    need(16 < n < NB * NP, f"{n} of {NB * NP} lost pages counted: the list was never full")
    await t.read_all()
    said(t)


@cocotb.test()
async def lost_at_any_moment(dut):
    """A block becomes weak (limit: one lost page) in every cycle around OPEN and the report of its page 0 and its page 1; no spare block."""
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
                    op = t.rng.choice((DONE, DONE, FAIL, FAIL if g else ERFAIL))
                    t.ask(op, b, p, g, lambda *a: ans.append(a))
                    for k in range(30):
                        if k == d // 2 % 30:
                            lose(t, b, p, g)
                        await t.cycle()
                    await t.until(lambda: ans, "wa_valid")
                    if op == ERFAIL and ans[0][0] == 0:     # there is another block for it
                        await t.question(DONE, b, p, 0)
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
        t.settings(**anything(t.rng))
    said(t)


@cocotb.test()
async def any_mix(dut):
    """The traffic itself at random: how often each thing happens, from hardly ever to all the time, how slow the others answer, how many
    spare blocks there are. After each piece everything rests and is compared, or a reset ends it."""
    r = random.Random(cocotb.RANDOM_SEED)
    often = lambda low, high: low * (high / low) ** r.random()
    for _ in range(3):
        t = Bench(dut, seed=r.getrandbits(32))
        tables(t, bad=r.choice((0, 0.1, 0.2)), lost=r.choice((0, 0.1, 0.5)))
        t.settings(**anything(t.rng))
        await t.start()
        mix = dict(write=often(0.01, 0.3), look=r.random(), ev=r.random(), lost=often(0.0005, 0.05), fail=often(0.005, 0.3), erfail=often(0.01, 0.4),
                   jobs=often(0.0001, 0.03), regs=often(0.0005, 0.05), wrong=often(0.01, 0.3), slow=r.choice((0, 0.3, 0.9)), hot=r.random(),
                   settings=r.choice((0, 0.001, 0.02)))
        dut._log.info("mix: %s", {k: round(v, 4) for k, v in mix.items()})
        f = Traffic(t, **mix)
        for _ in range(4):
            await f.run(r.randrange(500, 3000))
            if r.random() < 0.5:
                await t.reset()
                f.clear()
                await t.read_all()
            else:
                await f.rest()
        await f.rest()
        said(t)


@cocotb.test()
async def settings_at_any_moment(dut):
    """The host changes WLS, KEEP and both limits while everything goes on: while reads are on their way to the counters, and most of all
    in the middle of a step of the engine. Each decision has to be right by what stands there in its own cycle, whatever the last one was."""
    between = dict.fromkeys(("a choice and its entry", "an entry and a release"), 0)
    for k in range(8):
        t = Bench(dut, seed=cocotb.RANDOM_SEED + k, **anything(random.Random(cocotb.RANDOM_SEED + k)))
        tables(t, lost=0.2)
        await t.start()
        f = Traffic(t, write=0.3, ev=0.5, lost=0.01, erfail=0.1, wrong=0.3, jobs=k // 2 % 2 * 0.001, settings=(0.02, 0.4)[k % 2])
        f.long = 20                             # many rewrites in a short time
        await f.run(2000)
        await f.rest()
        for what in between:
            between[what] += t.m.count.get(f"settings change between {what}", 0)
        said(t)
    need(min(between.values()) > 0, "settings never changed between", between)


@cocotb.test()
async def settings_in_the_middle_of_a_step(dut):
    """A block in the middle of a rewrite with KEEP, the only one that holds two others, gets a new page 0. From the question to the last
    block that is released the settings are others in every cycle."""
    t = Bench(dut)
    m, r = t.m, t.rng
    tables(t, bad=0, lost=0.3)
    await t.start()

    async def ask(op, b, p):
        got = []
        t.ask(op, b, p, 0, lambda *a: got.append(a))
        while not got or t.last["st"] != "IDLE":
            t.settings(**anything(r))
            await t.cycle()
        return got[0][0]
    for k in range(6 * NP):
        b, p = r.randrange(NB), k % NP
        t.settings(wls=1, keep=1, lost_limit=0)
        await t.cycle(2)
        for _ in range(2):                      # contents, then the same once more: page 0 of the new block, the rest still in the old one
            if not m.e[b, p].keep and not m.e[b, p].retired:
                await t.write(b, p, 0)
        if await ask(OPEN, b, p) == 0:
            await t.cycle(WAIT_EV)
            await ask(DONE, b, p)
    await t.read_all()
    await t.rest()
    said(t)


@cocotb.test()
async def resets(dut):
    """A reset at any moment, then a warm start. What the host sees of every page is what it saw before, or what it wrote."""
    t = Bench(dut)
    tables(t, bad=0.05)
    t.settings(**anything(t.rng))
    await t.start()
    f = Traffic(t, write=0.15, jobs=0.002, fail=0.05, erfail=0.15)
    steps = [s for s in STEPS if s[:2] != "W_"]             # all but those of the walk
    for _ in range(12):
        await f.run(t.rng.randrange(200, 800))
        step = t.rng.choice(steps)                          # the reset comes right behind this step, if it comes about
        await f.run(1000, until=lambda: STEPS[t.out("st")] == step)
        await t.reset()
        f.clear()
        await t.read_all()
        t.settings(**anything(t.rng))
    await f.run(2000)
    await f.rest()
    said(t)
