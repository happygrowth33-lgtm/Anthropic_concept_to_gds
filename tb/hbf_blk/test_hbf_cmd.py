"""The command bus of a channel with its three users at work and a core-die model at the other end.

The users are small programs, one per plane: read pages (read path; hbf_boot while own = 1), erase and program (write
path; hbf_boot at any time). What a page holds is known here, so every beat that comes back is compared, and the
core-die model stops the simulation when a command breaks its rules. On top of that every command, report and beat is
followed from the pins of its user to the pins of the core dies.
"""
import os
import random
from collections import deque

import cocotb
from cocotb.triggers import FallingEdge

import fields
from model import Wrong, need
from start import power_up

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["BLK_PARAMS"].split(","))}
PL_LG, BLK_LG, LB_W, STAGES, MR_LAT, TDL = P["PL_LG"], P["BLK_LG"], P["LB_W"], P["STAGES"], P["MR_LAT"], 8
NP, NB, PAGES, W_WAIT = 1 << PL_LG, 1 << LB_W, 1 << BLK_LG, 16
SENSE, PROG, ERASE, DROP, RESET = range(5)
INTO, OUT = fields.cmd(PL_LG, BLK_LG, LB_W)
AT_I, AT_O = fields.places(INTO), fields.places(OUT)
ONES = 0xFFFFFFFF
BLOCKS = (0, 5, 70, 127)                    # physical blocks that are used here
CELLS = [{n: [] for n in BLOCKS} for _ in range(NP)]    # {block: what made its pages}, None = not known; it outlives a test


def word(p, n, g, salt, beat):
    return (p * 0x9E3779B1 ^ n * 0x85EBCA77 ^ g * 0xC2B2AE3D ^ salt * 0x27D4EB2F ^ (beat + 1) * 0x165667B1) & ONES


class Cmd:
    def __init__(self, user, op, p, n=0, g=0, blk=0, lvl=0):
        self.user, self.op, self.p, self.n, self.g, self.blk, self.lvl = user, op, p, n, g, blk, lvl
        self.taken = self.sent = self.done = None           # cycle numbers
        self.passed = 0                                     # reads that went before it while it was next

    def __repr__(self):
        return f"{self.user} op {self.op} plane {self.p} block {self.n} page {self.g} (taken {self.taken})"


def wait(cond):
    while not cond():
        yield


class Bench:
    def __init__(self, dut, ev=1.0, gaps=0.0, **cfg):
        self.d, self.rng, self.k = dut, random.Random(cocotb.RANDOM_SEED), 0
        self.ev, self.gaps, self.old = ev, gaps, 0
        self.inp = dict(own=1, cfg_stall_pm=0, cfg_tr=60, cfg_tprog=100, cfg_ters=150, cfg_trst=30) | cfg
        self.cells = CELLS
        self.drops = 0.3                                    # pages that are thrown away instead of read
        self.count = dict.fromkeys(("reads", "programs", "erases", "beats out", "beats in", "own switched", "resets", "sent while own = 0 by hbf_boot",
                                    "same beat to both channels"), 0)
        self.most = 0
        self.log = []                                       # commands at the pins, for the tests of speed
        self.forget()

    def forget(self):
        self.q = {u: [deque(), deque()] for u in ("rc", "wc", "bc")}
        self.din = {u: [deque(), deque()] for u in ("wi", "bi")}
        self.dout = {u: [deque(), deque()] for u in ("rd", "bd")}
        self.reads, self.others = [deque(), deque()], [deque(), deque()]        # taken, not at the pins yet
        self.new = [None, None]                             # read that was taken in the cycle before
        self.mr = [deque([None] * (MR_LAT - 1)) for _ in range(2)]
        self.evs = [deque(), deque()]
        self.back = [deque(), deque()]                      # beats on their way back
        self.plane = ["idle"] * NP
        self.open = []                                      # commands that hbf_cmd still has to do with
        self.last_o = None
        self.last_nd, self.last_ni = [None, None], [None, None]
        self.work = {}                                      # plane -> the program that uses it
        self.np_idle_o = self.np_data = 0
        for k in ("rc_valid", "wc_valid", "bc_valid", "rd_valid", "bd_valid", "wi_valid", "bi_valid"):
            self.inp[k] = 0
        self.inp["ev_ready"] = 3

    async def start(self):
        await power_up(self.d.clk, self.d.rst_n, self.d.power)
        await FallingEdge(self.d.clk)
        self.drive()
        self.d.rst_n.value = self.d.power.value = 1
        await self.dies_ready()
        return self

    async def dies_ready(self):
        """What hbf_boot does first: OP_RESET on both channels, then wait."""
        for c in range(2):
            self.send(Cmd("bc", RESET, self.rng.randrange(NP)), c)
        await self.cycle(20 + 4 * STAGES + self.inp["cfg_trst"])
        await self.until(lambda: self.nr_ready == 3 and self.idle, "the core dies")

    # ---------------------------------------------------------------- one cycle
    async def cycle(self, n=1):
        for _ in range(n):
            await FallingEdge(self.d.clk)
            vi, vo = int(self.d.mon_i.value), int(self.d.mon_o.value)
            try:
                self.sample(lambda k: vi >> AT_I[k][0] & AT_I[k][1], lambda k: vo >> AT_O[k][0] & AT_O[k][1])
            except Wrong as e:
                raise Wrong(f"cycle {self.k}: {e}") from None
            for p in list(self.work):
                if next(self.work[p], "end") == "end":
                    del self.work[p]
            self.put()
            self.drive()

    async def until(self, cond, what, limit=20000):
        for _ in range(limit):
            if cond():
                return
            await self.cycle()
        raise Wrong(f"cycle {self.k}: waited too long for {what}")

    def drive(self):
        v = 0
        for k, x in self.inp.items():
            pos, mask = AT_I[k]
            v |= (x & mask) << pos
        self.d.drv.value = v

    def sample(self, i, o):
        self.k += 1
        two = lambda v, k, c, w: v(k) >> c * w & (1 << w) - 1
        own = i("own")
        self.np_data, self.np_idle_o, self.idle, self.nr_ready = o("np_data"), o("np_idle_o"), o("idle"), o("nr_ready")
        need(o("np_fail") == 0, "np_fail")
        self.planes(o("np_idle"), o("np_idle_o"))
        need(not own or not (o("rc_ready") or o("wc_ready")), "own = 1 and somebody else is let in")
        need(not own or o("bi_ready") == 3, "own = 1 and bi_ready = 0")
        for c in range(2):
            bit = lambda v, k: v(k) >> c & 1
            # ---------------- look-up, one cycle after a read was taken; the answer has to be there MR_LAT cycles later
            x, self.new[c] = self.new[c], None
            need(bit(o, "mp_valid") == (x is not None), f"mp_valid[{c}]")
            if x:
                need((two(o, "mp_block", c, LB_W + PL_LG), two(o, "mp_page", c, BLK_LG)) == (x.blk << PL_LG | x.p, x.g), "look-up of", x)
            self.mr[c].append(x)
            y = self.mr[c].popleft()
            self.inp["mr_phys"] = self.inp.get("mr_phys", 0) & ~(127 << 7 * c) | (y.n if y else self.rng.randrange(128)) << 7 * c
            # ---------------- commands that are taken
            for u in ("rc", "wc", "bc"):
                if bit(i, u + "_valid") and bit(o, u + "_ready"):
                    x = self.q[u][c].popleft()
                    x.taken = self.k
                    if x.op in (SENSE, PROG, ERASE):
                        self.plane[x.p] = "taken"
                    self.open.append(x)
                    if u == "rc":
                        self.new[c] = x
                        self.reads[c].append(x)
                        if x.op == SENSE:
                            self.evs[c].append(x)
                    else:
                        self.others[c].append(x)
                        self.count["sent while own = 0 by hbf_boot"] += u == "bc" and not own
            # ---------------- commands at the pins
            now = tuple(two(o, "nc_" + k, c, w) for k, w in (("op", 3), ("plane", PL_LG), ("row", 7 + BLK_LG), ("lvl", 3))) if bit(o, "nc_valid") else None
            if self.last_o and self.last_o[c]:
                need(now == self.last_o[c], f"command {self.last_o[c]} taken away, now {now}")
            if now and bit(o, "nc_ready"):
                self.at_pins(c, *now)
            if self.last_o is None:
                self.last_o = [None, None]
            self.last_o[c] = now if now and not bit(o, "nc_ready") else None
            # ---------------- reports of reads
            if bit(o, "ev_valid") and bit(i, "ev_ready"):
                need(self.evs[c], "a report without a sense")
                x = self.evs[c].popleft()
                need((two(o, "ev_block", c, LB_W + PL_LG), two(o, "ev_phys", c, 7)) == (x.blk << PL_LG | x.p, x.n), "report of", x)
            # ---------------- data: one register
            nd = (two(o, "nd_plane", c, PL_LG), two(o, "nd_beat", c, 5), bit(o, "nd_free")) if bit(o, "nd_valid") else None
            need(nd == self.last_nd[c], f"nd_* {nd} instead of {self.last_nd[c]}")
            u = "bd" if own else "rd"
            self.last_nd[c] = (two(i, u + "_plane", c, PL_LG), two(i, u + "_beat", c, 5), bit(i, u + "_free")) if bit(i, u + "_valid") else None
            if bit(i, u + "_valid"):
                _, beat, _, page, _ = self.dout[u][c].popleft()
                self.back[c].append((self.k + 1 + TDL + 2 * STAGES, page, beat))
            ni = (two(o, "ni_plane", c, PL_LG), two(o, "ni_beat", c, 5), two(o, "ni_word", c, 32)) if bit(o, "ni_valid") else None
            need(ni == self.last_ni[c] and (ni is None or bit(o, "ni_same")), f"ni_* {ni} instead of {self.last_ni[c]}")
            self.last_ni[c] = None
            for u in ("bi", "wi"):
                if bit(i, u + "_valid") and (u == "bi" and bit(o, "bi_ready") or u == "wi" and not own):
                    need(self.last_ni[c] is None, "two beats at once")
                    self.last_ni[c] = (two(i, u + "_plane", c, PL_LG), two(i, u + "_beat", c, 5), two(i, u + "_word", c, 32))
                    x = self.din[u][c].popleft()[3]
                    self.count["beats in"] += 1
                    if x and x.taken is None and x not in self.q[x.user][c]:
                        self.send(x)
            # ---------------- data that come back, exactly on time
            due = bool(self.back[c]) and self.back[c][0][0] == self.k
            need(bit(o, "nq_valid") == due or self.k < self.old, f"nq_valid[{c}] = {bit(o, 'nq_valid')}")
            if due:
                _, (p, n, g, salt), beat = self.back[c].popleft()
                want = (ONES, 0) if salt is None else (word(p, n, g, salt, beat), 1)
                got = two(o, "nq_word", c, 32), bit(o, "nq_same")
                need(got == want, f"beat {beat} of page {g} of block {n}.{p}: {got[0]:08x} instead of {want[0]:08x}")
                self.count["beats out"] += 1
        for x in self.open:
            need(not self.idle or x.taken > self.k - 2, "idle, but not finished:", x)
        for x in (x for q in self.evs for x in q):
            need(not self.idle or x.taken > self.k - 2, "idle, but not reported yet:", x)
        self.open = [x for x in self.open if x.sent is None or (x.op in (SENSE, PROG, ERASE) and self.plane[x.p] == "taken")]

    def planes(self, idle, idle_o):
        """np_idle_o: high only when the last command of the plane is through."""
        for p in range(NP):
            pin, s = idle >> p & 1, self.plane[p]
            if s == "taken" and not pin:
                self.plane[p] = "busy"
            elif s == "busy" and pin:
                self.plane[p] = "idle"
            need((idle_o >> p & 1) == (self.plane[p] == "idle" and pin), f"np_idle_o of plane {p} = {idle_o >> p & 1}, it is {self.plane[p]}")

    def at_pins(self, c, op, p, row, lvl):
        w, r = self.others[c], self.reads[c]
        x = next((q[0] for q in (w, r) if q and q[0].op == op and (op == RESET or q[0].p == p)), None)
        need(x, f"command {op} to plane {p} does not belong here; next of the read path: {r[0] if r else None}, of the others: {w[0] if w else None}")
        need(op in (RESET, DROP) or row == x.n << BLK_LG | x.g, f"row {row:x} at the pins,", x)
        need(op != SENSE or lvl == x.lvl, f"level {lvl} at the pins,", x)
        x.sent = self.k
        self.log.append(x)
        if x.user == "rc":
            r.popleft()
            if w and w[0].taken < self.k:
                w[0].passed += 1
                self.most = max(self.most, w[0].passed)
                need(w[0].passed <= W_WAIT + 1, f"{w[0].passed} reads went before", w[0])
        else:
            w.popleft()
        if op == RESET:
            for q in range(c, NP, 2):
                self.plane[q] = "idle" if self.plane[q] == "taken" else self.plane[q]
        for name, o in (("reads", SENSE), ("programs", PROG), ("erases", ERASE), ("resets", RESET)):
            self.count[name] += op == o

    def put(self):
        """The inputs of the next cycle. Data first: a program may come together with the last beat of its page."""
        x, rng = self.inp, self.rng
        x["ev_ready"] = sum((rng.random() < self.ev) << c for c in range(2))
        own = x["own"]
        go = lambda: not self.gaps or rng.random() >= self.gaps
        def port(u, what, *names):
            v = 0
            for c in range(2):
                e = what(c)
                if e is None:
                    e = [rng.getrandbits(w) for _, w in names]
                else:
                    v |= 1 << c
                for (n, w), y in zip(names, e):
                    k = f"{u}_{n}"
                    x[k] = x.get(k, 0) & ~((1 << w) - 1 << c * w) | (y & (1 << w) - 1) << c * w
            x[u + "_valid"] = v

        def beat(u, c):
            """bi_* stands until it is taken; the program of a page may come together with the last beat, if that is sure to be taken"""
            q = self.din[u][c]
            if not q or (u == "wi" and own) or not (go() or (u == "bi" and x["bi_valid"] >> c & 1 and self.kept.get((u, c)) is q[0])):
                return None
            self.kept[u, c] = q[0]
            if q[0][3] and (u == "wi" or own) and q[0][3] not in self.q[q[0][3].user][c]:
                self.send(q[0][3])
            return q[0][:3]

        def out(u, c):
            q = self.dout[u][c]
            return q[0][:3] if q and own == (u == "bd") and go() else None

        def command(u, c):
            q = self.q[u][c]
            if not q or not (x[u + "_valid"] >> c & 1 and self.kept.get((u, c)) is q[0] or go()):
                return None
            y = self.kept[u, c] = q[0]
            if u == "rc":
                return y.op, y.p, y.blk << BLK_LG | y.g, y.lvl
            return y.op, y.p, y.n << BLK_LG | y.g, y.lvl

        for u in ("wi", "bi"):                              # one bus: a beat goes to one channel, the same one to both
            first = next((c for c in range(2) if u == "bi" and x["bi_valid"] >> c & 1 and self.din[u][c] and self.kept.get((u, c)) is self.din[u][c][0]),
                         rng.randrange(2))
            e = [None, None]
            for c in (first, 1 - first):
                q = self.din[u][c]
                if not e[1 - c] or (q and q[0][2] == e[1 - c][2]):
                    e[c] = beat(u, c)
            port(u, lambda c: e[c], ("plane", PL_LG), ("beat", 5), ("word", 32))
            self.count["same beat to both channels"] += bool(e[0] and e[1])
        for u in ("rd", "bd"):
            port(u, lambda c: out(u, c), ("plane", PL_LG), ("beat", 5), ("free", 1))
        port("rc", lambda c: command("rc", c), ("op", 3), ("plane", PL_LG), ("row", 23 - PL_LG), ("lvl", 3))
        port("wc", lambda c: command("wc", c), ("op", 3), ("plane", PL_LG), ("row", 7 + BLK_LG))
        port("bc", lambda c: command("bc", c), ("op", 3), ("plane", PL_LG), ("row", 7 + BLK_LG), ("lvl", 3))

    kept = {}

    def send(self, x, c=None):
        self.q[x.user][x.p & 1 if c is None else c].append(x)
        return x

    # ---------------------------------------------------------------- programs of the users, one step per cycle
    def ready(self, p):
        return self.np_idle_o >> p & 1

    def order(self, x):
        """Send a command that needs the array, until it is taken."""
        yield from wait(lambda: self.ready(x.p))
        self.send(x)
        yield from wait(lambda: x.taken)
        yield

    def sense(self, p, user):
        r = self.rng
        n = r.choice([n for n in BLOCKS if self.cells[p][n] is not None])
        g = r.randrange(PAGES)
        have = self.cells[p][n]
        yield from self.order(Cmd(user, SENSE, p, n, g, r.randrange(NB), r.randrange(8)))
        return p, n, g, have[g] if g < len(have) else None

    def reader(self, p, user="rc", pages=None):
        r, c = self.rng, p & 1
        if all(x is None for x in self.cells[p].values()):
            return
        pages = pages or r.randrange(1, 5)
        page = yield from self.sense(p, user)
        while page:
            pages, following = pages - 1, None
            yield from wait(lambda: self.np_data >> p & 1)
            if pages and r.random() < 0.7:                  # the next page is sensed while this one goes out
                following = yield from self.sense(p, user)
            if r.random() < self.drops:
                x = self.send(Cmd(user, DROP, p))
                yield from wait(lambda: x.sent)
            else:
                beats = [(p, b, b == 31, page, None) for b in range(32)]
                q = self.dout["bd" if user == "bc" else "rd"][c]
                q.extend(beats)
                yield from wait(lambda: not any(b[0] == p for b in q))
            yield from wait(lambda: not self.np_data >> p & 1)
            if pages and not following:
                following = yield from self.sense(p, user)
            page = following
        yield from wait(lambda: self.ready(p) and not any(b[1][0] == p for b in self.back[c]))

    def writer(self, p, user, pages=None):
        r, c, cells = self.rng, p & 1, self.cells[p]
        n = r.choice(BLOCKS)
        have = cells[n]
        if have is None or len(have) == PAGES or r.random() < 0.3:
            cells[n] = None
            yield from self.order(Cmd(user, ERASE, p, n, r.randrange(PAGES)))
            yield from wait(lambda: self.ready(p))
            cells[n] = have = []
        for _ in range(pages or r.randrange(1, 4)):
            if len(have) == PAGES:
                break
            yield from wait(lambda: self.ready(p))
            g, salt, order = len(have), r.getrandbits(16), list(range(32))
            if r.random() < 0.5:
                r.shuffle(order)
            x = Cmd(user, PROG, p, n, g)
            cells[n] = None
            self.din["bi" if user == "bc" else "wi"][c].extend((p, b, word(p, n, g, salt, b), x if b == order[-1] else None) for b in order)
            yield from wait(lambda: x.taken)
            yield
            yield from wait(lambda: self.ready(p))
            have.append(salt)
            cells[n] = have

    async def rest(self):
        await self.until(lambda: not self.work and self.idle and not any(self.back), "the end of all work")
        await self.cycle(4)
        for c in range(2):
            need(not self.reads[c] and not self.others[c] and not self.evs[c], "lost on the way:", self.reads[c], self.others[c], self.evs[c])

    async def switch(self, own):
        await self.rest()
        need(self.idle, "not idle at a switch")
        self.inp["own"] = own
        self.count["own switched"] += 1
        await self.cycle(2)

    async def traffic(self, cycles, mix):
        """mix: {name of a user: share}; hbf_boot reads only while own = 1"""
        r = self.rng
        names, weights = zip(*mix.items())
        for _ in range(cycles):
            for p in range(NP):
                if p not in self.work and r.random() < 0.05:
                    who = r.choices(names, weights)[0]
                    self.work[p] = self.reader(p, who[:2]) if who in ("rc", "bc reads") else self.writer(p, who)
            await self.cycle()


@cocotb.test()
async def one_by_one(dut):
    """One command at a time: 3 + MR_LAT cycles from the read path to the pins, 2 for programs and erases."""
    t = await Bench(dut).start()
    p = 3
    async def took(x):
        t.send(x)
        await t.until(lambda: x.sent, "the pins", 100)
        return x.sent - x.taken
    need(await took(Cmd("bc", ERASE, p, 5)) == 2, "hbf_boot: not 2 cycles")
    await t.until(lambda: t.ready(p), "the erase")
    await t.switch(0)
    for op, user, cycles in ((ERASE, "wc", 2), (ERASE, "bc", 2), (SENSE, "rc", 3 + MR_LAT), (DROP, "rc", 3 + MR_LAT)):
        n = await took(Cmd(user, op, p, 5, 0, 1, 2))
        need(n == cycles, f"command {op} of {user} took {n} cycles")
        await t.until(lambda: t.np_data >> p & 1 if op == SENSE else t.ready(p), "the plane")
    t.drops = 0
    await t.cycle(4 * STAGES + 8)
    t.cells[p][5] = []                                      # erased above
    t.work[p] = t.writer(p, "wc", 2)
    await t.rest()
    t.work[p] = t.reader(p, "rc", 4)
    await t.rest()
    d = dut
    d._log.info("%d cycles; %s", t.k, t.count)


@cocotb.test()
async def every_cycle(dut):
    """A sense for every plane, one command per cycle on both channels, all reports without a gap."""
    t = await Bench(dut, cfg_tr=2 * NP + 40).start()
    await t.switch(0)
    del t.log[:]
    for p in range(NP):
        t.send(Cmd("rc", SENSE, p, 5, p % PAGES, p % NB, p % 8))
    await t.until(lambda: len(t.log) == NP, "all commands", 4 * NP)
    for c in range(2):
        mine = [x for x in t.log if x.p & 1 == c]
        need([x.p for x in mine] == list(range(c, NP, 2)), "order of the commands")
        need(mine[-1].sent - mine[0].sent == NP // 2 - 1 and all(x.sent - x.taken == 3 + MR_LAT for x in mine), "not one command per cycle")
    await t.cycle(2)
    need(not any(t.evs), "reports are late")
    await t.until(lambda: t.np_data == (1 << NP) - 1, "all pages")


@cocotb.test()
async def reads_first(dut):
    """An erase that comes into a stream of reads waits for its end, but not for more than W_WAIT of them."""
    t = await Bench(dut, cfg_tr=2 * NP + 200).start()
    await t.switch(0)
    reads = [t.send(Cmd("rc", SENSE, p, 5, p % PAGES, p % NB, p % 8)) for p in range(NP - 2)]
    await t.cycle(5 + MR_LAT)                               # the first ones are at the pins
    erases = [t.send(Cmd("wc", ERASE, p, 5)) for p in (NP - 2, NP - 1)]
    await t.until(lambda: all(x.sent for x in reads + erases), "all commands", 4 * NP)
    for c in range(2):
        behind = sum(x.sent > erases[c].taken for x in reads[c::2])
        need(behind > 2 and erases[c].passed in (min(behind, W_WAIT), min(behind, W_WAIT + 1)), f"{erases[c].passed} of {behind} reads went first")
        t.cells[NP - 2 + c][5] = []
    await t.until(lambda: t.np_data == (1 << NP - 2) - 1 and t.ready(NP - 2) and t.ready(NP - 1), "all planes")


@cocotb.test()
async def held_back(dut):
    """No report is taken for a while: one sense goes out, 2**Q_LG reads wait in here, the others at the door. None is lost."""
    t = await Bench(dut, cfg_tr=2 * NP + 200).start()
    await t.switch(0)
    t.ev = 0.0
    reads = [t.send(Cmd("rc", SENSE, p, 5, p % PAGES, p % NB, p % 8)) for p in range(NP)]
    await t.cycle(60)
    for c in range(2):
        n = sum(x.taken is not None for x in reads[c::2]), sum(x.sent is not None for x in reads[c::2])
        need(n == (min(1 + (1 << (MR_LAT + 2).bit_length()), NP // 2), 1), f"{n[0]} reads taken, {n[1]} at the pins while no report is taken")
    t.ev = 1.0
    await t.until(lambda: all(x.sent for x in reads), "all commands", 4 * NP)
    await t.until(lambda: t.np_data == (1 << NP) - 1, "all pages")
    need(not any(t.evs), "a report is missing")
    t.ev = 0.0                                              # a report that waits all by itself keeps `idle` low
    for c in range(2):
        t.send(Cmd("rc", DROP, c))
    await t.until(lambda: not t.np_data & 3, "two empty planes")
    for c in range(2):
        t.send(Cmd("rc", SENSE, c, 5, 1, 1, 1))
    await t.until(lambda: t.np_data & 3 == 3, "two pages")
    need(all(len(q) == 1 for q in t.evs), "a report too early")
    t.ev = 1.0
    await t.until(lambda: t.idle, "idle", 20)


@cocotb.test()
async def reset_of_the_core_dies(dut):
    """OP_RESET ends whatever is on its way to the planes of its channel. None of them may stay marked as busy,
    not even one that has never said that it is busy."""
    t = await Bench(dut).start()
    for k in range(2 * (12 + 4 * STAGES)):
        gap, planes = k // 2, [t.rng.randrange(NP) & ~1 | c for c in range(2)]
        t.inp["deaf"] = sum(1 << p for p in planes) if k & 1 else 0
        for c, p in enumerate(planes):
            x = t.send(Cmd("bc", SENSE, p, 5, 0))
            await t.until(lambda: x.taken, "the sense", 100)
            await t.cycle(gap)
            t.send(Cmd("bc", RESET, t.rng.randrange(NP)), c)
        await t.cycle(20 + 4 * STAGES + t.inp["cfg_trst"])
        await t.until(lambda: t.nr_ready == 3 and t.np_idle_o == (1 << NP) - 1 and t.idle, "planes that are free again", 200)


@cocotb.test()
async def never_shut_out(dut):
    """The read path has always something for the bus; programs and erases get through all the same."""
    t = await Bench(dut, cfg_tr=2, cfg_tprog=5, cfg_ters=5, cfg_stall_pm=0 if NP > 64 else 700).start()
    await t.switch(0)
    t.drops = 1.0
    for _ in range(3000 if NP < 64 else 600):
        for p in range(NP):
            if p not in t.work:
                t.work[p] = t.writer(p, "wc" if p & 4 else "bc", 1) if p < 8 else t.reader(p, "rc", 4)
        await t.cycle()
    await t.rest()
    dut._log.info("at most %d reads before a program or an erase; %d commands in %d cycles; %s", t.most, len(t.log), t.k, t.count)
    need(NP < 64 or t.most == W_WAIT + 1, f"the limit was not reached: {t.most}")       # few planes do not fill the bus


@cocotb.test()
async def traffic(dut):
    """All users at once, with stalls at the pins, slow reports and gaps; own changes hands at quiet moments."""
    for stall, ev, gaps in ((0, 1.0, 0.0), (300, 0.3, 0.2), (0, 0.15, 0.0), (700, 1.0, 0.5)):
        t = Bench(dut, ev=ev, gaps=gaps, cfg_stall_pm=stall, cfg_tr=random.Random(cocotb.RANDOM_SEED).choice((2, 30, 60)))
        await t.start()
        for _ in range(2):
            await t.traffic(600, {"bc": 1, "bc reads": 1})
            await t.rest()
            for p in range(NP):                             # they are at the door before own falls
                t.work[p] = t.reader(p) if p & 2 else t.writer(p, "wc")
            await t.cycle(30)
            need(not t.reads[0] and not t.others[0], "let in while own = 1")
            t.inp["own"] = 0
            t.count["own switched"] += 1
            await t.traffic(2500, {"rc": 4, "wc": 2, "bc": 1})
            await t.switch(1)
        dut._log.info("%d cycles, at most %d reads before a program; %s", t.k, t.most, t.count)


@cocotb.test()
async def resets(dut):
    """A reset at any moment; the core dies go on, until hbf_boot sends OP_RESET."""
    t = await Bench(dut, ev=0.6, cfg_tr=20).start()         # no stalls: the model does not like a command that is withdrawn by a reset
    for _ in range(10):
        await t.switch(0)
        await t.traffic(t.rng.randrange(50, 600), {"rc": 4, "wc": 2, "bc": 1})
        dut.rst_n.value = 0
        t.forget()
        t.old = t.k + TDL + 2 * STAGES + 2                  # beats that were on their way when the reset came
        t.inp["own"] = 1
        t.drive()
        await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        t.plane = ["reset"] * NP
        t.planes = lambda idle, idle_o: need(idle == idle_o, "np_idle_o after a reset")
        await t.dies_ready()
        del t.planes
        t.plane = ["idle"] * NP
        await t.traffic(500, {"bc": 1, "bc reads": 1})
    await t.rest()
    dut._log.info("%d cycles; %s", t.k, t.count)
