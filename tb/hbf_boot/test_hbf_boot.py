"""hbf_boot with the core dies: starts, stops, loss of power and resets at any moment, damaged pages, bad blocks, planes
that do not answer. What a start may find is worked out by class Life from the operations seen at the pins."""
import os
import random
import re
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer, ValueChange
from cocotb.utils import get_sim_time

import ref
import ref_boot as rb

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
SZ = rb.Sizes(P.get("PL_LG", 4), P.get("BLK_LG", 3), P.get("LB_W", 3), P.get("SPARES", 2), P.get("TP_LG", 3))
LIMIT, AGE_LG = P.get("LIMIT", 20000), P.get("AGE_LG", 40)
START = 100_000                                 # ns from power-up to run, with room: the tables are loaded page by page, 7 us each
SEED = int(os.environ.get("SEED", "1").split("-")[0])
LOOK, POKE, MARK, DEAD, KILL, NEED, WIPE, FORGET = range(8)
SENSE, PROG, ERASE, _, RESET = range(5)
OLDER, REBUILT, FOREIGN, BLOCK, UNSAVED, SILENT, GIVEN_UP = range(1, 8)
NEWDEV, LOST, KEPT, WARM, FROM_MARKS = range(1, 6)
LEAP = 4096                                     # the number of a copy leaves those behind that silent planes may hide
ONES = (1 << 576) - 1
CFG = dict(cfg_tr=100, cfg_tprog=300, cfg_ters=600, cfg_rber=0, cfg_trst_up=300, cfg_trst=50, cfg_shift_pm=0, cfg_shift_max=3, cfg_pfail_pm=0,
           cfg_stall_pm=0, cfg_fbad_pm=0, bk_valid=0, bk_op=0, bk_page=0, bk_beat=0, bk_data=0, cfg_mute=0, cfg_deaf=0, cfg_ram=0, cfg_slow=0,
           cfg_warm=0, stop_req=0, quiet=1, dirty=0, cfg_max_lvl=3, cfg_walk=20, cfg_ev_pm=0, cfg_wr_pm=0, cfg_rd_pm=0, cfg_hot=SZ.nt, cfg_lend=1,
           tj=80, cfg_sev=1)
renews = cocotb.test(skip=AGE_LG >= 30)         # copies are renewed all the time: only tests that do not count them
counts = cocotb.test(skip=AGE_LG < 30)


class Bench:
    def __init__(self, dut, seed=1, **cfg):
        self.d, self.rng, self.cfg, self.num = dut, random.Random(1000 * SEED + seed), {**CFG, **cfg}, 0

    async def start(self, power=True):
        d = self.d
        self.set(**self.cfg)
        d.rst_n.value, d.pwr_n.value = 0, 1
        self.clock = cocotb.start_soon(Clock(d.clk, 1, "ns").start())
        await Timer(2, "ns")
        await FallingEdge(d.clk)
        d.pwr_n.value = 0
        await self.tick(4)
        await self.fresh()
        self.e0, self.ev0 = [int(d.t_erases[j].value) for j in range(SZ.nt)], int(d.ev_n.value)
        if power:
            await self.power_on()
        return self

    # -------------------------------------------------------- time and wires
    def set(self, **cfg):
        for k, v in cfg.items():
            getattr(self.d, k).value = v

    async def tick(self, n=1):
        if n > 3:                               # most of the way in one step, then to the edge
            await Timer(1000 * int(n) - 750, "ps")
            n = 1
        for _ in range(n):
            await FallingEdge(self.d.clk)

    async def until(self, sig, value=1, limit=100 * LIMIT):           # hbf_boot needs 7 us for a page, and reads one up to 8 times
        s, t = getattr(self.d, sig), get_sim_time("ns")
        end = Timer(limit, "ns")
        while int(s.value) != value:
            assert sig == "fatal" or not int(self.d.fatal.value), "fatal"
            r = await First(ValueChange(s), end, *([] if sig == "fatal" else [RisingEdge(self.d.fatal)]))
            assert r is not end, f"{sig} does not become {value}"
        await self.tick()
        return get_sim_time("ns") - t

    async def ops(self, n, limit=400_000):
        """Until n more erases and programs of table blocks have been taken; False if they do not come."""
        d, end = self.d, Timer(limit, "ns")
        last = int(d.n_erase.value) + int(d.n_prog.value) + n
        while int(d.n_erase.value) + int(d.n_prog.value) < last:
            if await First(ValueChange(d.n_erase), ValueChange(d.n_prog), end) is end:
                await self.tick()               # the timer may end in the same time step as an edge of the clock
                return False
        await self.tick()
        return True

    async def waiting(self, op, last=False, limit=START):
        """Until such a command for a table block has to wait at the core dies; `last`: only one for the last page of a copy."""
        d, end = self.d, Timer(limit, "ns")
        while await First(ValueChange(d.w_valid), end) is not end:
            await Timer(100, "ps")
            for c in range(2):
                if int(d.w_valid.value) >> c & 1 and int(d.w_op.value) >> 3 * c & 7 == op and (op == RESET or int(d.w_table.value) >> c & 1):
                    if not last or int(d.w_row[c].value) % (1 << SZ.blk_lg) == SZ.d:
                        return True
        await self.tick()
        return False

    def events(self):
        """[(code, page)] since the last call."""
        d, n = self.d, int(self.d.ev_n.value)
        assert n - self.ev0 <= 256
        out = []
        for i in range(self.ev0, n):
            e = int(d.ev_q[i % 256].value)
            code, page = e >> 36 & 15, e & 0x7FFFFF
            assert e >> 40 == 9 and e >> 30 & 0x3F == 0 and e >> 23 & 127 == (SZ.t if code == BLOCK else 0), hex(e)
            out.append((code, page))
        self.ev0 = n
        return out

    # -------------------------------------------------------- the array, by the back door of the core dies
    async def bk(self, op, page, data=0, beat=0):
        d = self.d
        d.bk_valid.value, d.bk_op.value, d.bk_page.value, d.bk_beat.value, d.bk_data.value = 1, op, page, beat, data
        await self.tick()
        d.bk_valid.value = 0
        return int(d.bk_q.value), int(d.bk_next.value)

    async def fresh(self):
        """As delivered. The back door works while the dies have power and the base die is in reset."""
        self.d.pwr_n.value = 1
        await self.tick(2)
        for p in range(SZ.np):
            for b in range(SZ.t + 1):
                for op in (FORGET, MARK, DEAD):
                    await self.bk(op, SZ.page(b, 0, p))
        for j in range(SZ.nt):
            for pg in range(1 << SZ.blk_lg):
                await self.bk(KILL, SZ.page(SZ.t, pg, j))
                await self.bk(NEED, SZ.page(SZ.t, pg, j))
        self.d.pwr_n.value = 0
        await self.tick(3)

    async def factory(self, share):
        """Marks blocks at random; then the base die starts."""
        self.d.rst_n.value, self.d.pwr_n.value = 0, 1
        await self.tick(2)
        marks = {p: {b for b in range(SZ.t + 1) if self.rng.random() < share} for p in range(SZ.np)}
        for p, bad in marks.items():
            for b in bad:
                await self.bk(MARK, SZ.page(b, 0, p), 1)
        self.d.rst_n.value = 1
        return marks

    async def page_cells(self, page, words=64):
        out = []
        for k in range((words + 1) // 2):
            q, _ = await self.bk(LOOK, page, beat=k)
            out += [q & ONES, q >> 576]
        return out[:words]

    async def copies(self):
        """{plane: (number, stopped)} for all blocks whose page D begins with a clean mark."""
        out = {}
        for j in range(SZ.nt):
            c, = await self.page_cells(SZ.page(SZ.t, SZ.d, j), 1)
            m = (c ^ rb.pattern(SZ.d, 0)) & (1 << 512) - 1
            num, stopped = m >> 416 & 0xFFFFFFFF, m >> 448 & 1
            if m == SZ.mark(num, stopped, m >> 384 & 0xFFFFFFFF):
                out[j] = (num, stopped)
        return out

    async def check_copy(self, plane, tables, num, stopped):
        """The copy cell by cell; `tables` without the entries of the table blocks, their erases are counted at the pins."""
        t = {p: (m, list(y)) for p, (m, y) in tables.items()}
        for j in range(SZ.nt):
            y = self.table_block(j, tables)
            if y["state"] == rb.TABLE:
                t[j][1][SZ.t] = rb.pack({**y, "pec": self.erases(j)}, rb.PHY)
        want = rb.cells_of(SZ, rb.entries_of(SZ, t), num, stopped)
        for pg in range(SZ.d + 1):
            assert await self.page_cells(SZ.page(SZ.t, pg, plane)) == want[64 * pg:64 * pg + 64], f"page {pg} of the copy on plane {plane}"

    def erases(self, plane):
        return int(self.d.t_erases[plane].value) - self.e0[plane]

    # -------------------------------------------------------- power, reset, stop
    async def power_on(self):
        self.d.pwr_n.value = 1
        self.d.rst_n.value = 1
        await self.tick()

    async def power_off(self, n=10):
        self.d.pwr_n.value = 0
        self.d.rst_n.value = 0
        self.d.stop_req.value = 0
        await self.tick(n)

    async def reset(self, n=5):
        """Of the base die alone."""
        self.d.rst_n.value = 0
        self.d.stop_req.value = 0
        await self.tick(n)
        self.d.rst_n.value = 1
        await self.tick()

    async def cycle(self):
        """Loss of power and a start; how it went."""
        await self.power_off()
        await self.power_on()
        await self.until("run")
        return int(self.d.st_start.value)

    async def stop(self):
        self.d.stop_req.value = 1
        await self.until("shst", 2)
        safe, num = int(self.d.st_safe.value), int(self.d.st_copy.value)
        assert safe == ((num, 1) in (await self.copies()).values()), f"st_safe = {safe}, newest copy {num}"

    async def go_on(self):
        self.d.stop_req.value = 0
        await self.until("run")
        assert not int(self.d.st_safe.value)
        await self.not_believed()

    async def not_believed(self):
        """To be called when the channel runs: no copy of a stop is the newest one, a start would take the contents for good."""
        cop = (await self.copies()).values()
        assert max((n for n, s in cop if s), default=0) <= max((n for n, s in cop if not s), default=0), f"runs, and the newest copy says stopped: {cop}"

    async def saved(self, n):
        """Waits for n more copies."""
        self.num += n
        await self.until("st_copy", self.num)

    # -------------------------------------------------------- tables of hbf_blk
    def tables(self):
        m, y = self.d.map_m, self.d.phy_m
        return {p: ([int(m[b << SZ.pl_lg | p].value) & (1 << 31) - 1 for b in range(SZ.h)],
                    [int(y[b << SZ.pl_lg | p].value) for b in range(SZ.t + 1)]) for p in range(SZ.np)}

    def put_tables(self, t):
        for p, (m, y) in t.items():
            for b, x in enumerate(m):
                self.d.map_m[b << SZ.pl_lg | p].value = x
            for b, x in enumerate(y[:SZ.t]):
                self.d.phy_m[b << SZ.pl_lg | p].value = x

    def used(self, busy=False):
        """Tables after a while of service: blocks moved, worn, bad, retired, writes that failed or were given up.
        busy: also what a reset leaves behind when it cuts a write or an exchange of two blocks short."""
        rng, out = self.rng, {}
        for p, (m, y) in self.tables().items():
            y = [rb.unpack(x, rb.PHY) for x in y]
            m = [rb.unpack(x, rb.MAP) for x in m]
            for b in range(SZ.t):
                if y[b]["state"] != rb.BAD:
                    y[b].update(state=rb.FREE, pec=min(65535, y[b]["pec"] + rng.randrange(9)), reads=rng.getrandbits(20), lost=rng.randrange(4))
                    if rng.random() < 0.03:
                        y[b]["state"] = rb.BAD
            free = [b for b in range(SZ.t) if y[b]["state"] == rb.FREE]
            rng.shuffle(free)
            for h in range(SZ.h):
                if m[h]["retired"] or not free:
                    m[h] = dict(blank=rng.randrange(2), retired=1, phys=rng.getrandbits(7))
                    continue
                m[h] = dict(phys=free.pop(), next=rng.randrange(1025), blank=rng.randrange(2), failed=int(rng.random() < 0.2),
                            over=int(rng.random() < 0.1), busy=int(busy and rng.random() < 0.3), old=rng.getrandbits(7))
                # a block whose program has failed stays with the block of the host until page 0 is written again
                y[m[h]["phys"]]["state"] = rb.BAD if m[h]["failed"] and rng.random() < 0.7 else rb.USED
                if len(free) > SZ.h - h - 1 and rng.random() < 0.3:
                    m[h].update(keep=1, old=free.pop())
                    y[m[h]["old"]]["state"] = rb.USED
            sound = [h for h in range(SZ.h) if not m[h].get("retired")]
            if len(sound) > 2 and rng.random() < 0.3:               # no block at the moment
                m[sound[0]].update(blank=1, failed=1, phys=127)
            if busy and len(sound) > 2 and rng.random() < 0.3:      # an exchange, cut in two
                m[sound[2]]["phys"] = m[sound[1]]["phys"]
            out[p] = ([rb.pack(x, rb.MAP) for x in m], [rb.pack(x, rb.PHY) for x in y])
        self.put_tables(out)
        return out

    async def service(self, busy=False):
        """Some time of service, with news that hbf_blk reports."""
        t = self.used(busy)
        self.d.dirty.value = 1
        await self.tick()
        self.d.dirty.value = 0
        return t

    def table_block(self, plane, tables=None):
        return rb.unpack((tables or self.tables())[plane][1][SZ.t], rb.PHY)


def difference(got, want, table_blocks=False):
    if not table_blocks:
        got, want = rb.without_table_blocks(SZ, got), rb.without_table_blocks(SZ, want)
    for p in want:
        for name, g, w in zip(("map", "phy"), got[p], want[p]):
            fields = rb.MAP if name == "map" else rb.PHY
            for b, (x, y) in enumerate(zip(g, w)):
                if x != y:
                    return f"{name} of block {b}, plane {p}: {rb.unpack(x, fields)} instead of {rb.unpack(y, fields)}"
    return ""


def same(got, want, what, table_blocks=False):
    diff = difference(got, want, table_blocks)
    assert not diff, f"{what}: {diff}"


class Life:
    """Keeps count of the copies that are complete and of the tables they hold, and says what a start has to find."""

    def __init__(self, b, marks=None):
        self.b, self.marks = b, marks or {p: set() for p in range(SZ.np)}
        self.versions, self.copies = [], {}     # copies[number] = (first version, last version, stopped)
        self.since = 0                          # version when the last copy was complete: the next one is newer
        self.marked, self.found, self.newest, self.hot, self.held = 0, 0, 0, False, False
        self.pending, self.finished, self.verdict, self.tally, self.told = None, False, None, {}, []
        self.safe, self.n_safe = False, 0       # st_safe at the last loss of power; how often it was 1 then
        self.tasks = [cocotb.start_soon(f()) for f in (self.watch_copies, self.watch_run, self.watch_own)]

    def end(self):
        for t in self.tasks:
            t.cancel()

    async def watch_copies(self):
        d = self.b.d
        while True:
            await ValueChange(d.st_copy)
            num, n = int(d.st_copy.value), int(d.n_mark.value)
            if not num:
                continue
            if n == self.marked:                # nothing was written: this is what the start has found
                self.found = num
            else:
                self.marked = n
                self.copies[num] = (self.since, len(self.versions) - 1, int(d.shst.value) == 1)
                self.since = len(self.versions) - 1

    async def watch_run(self):                  # from now on writes may change the contents
        while True:
            await RisingEdge(self.b.d.run)
            self.hot = self.finished = True

    async def watch_own(self):                  # the stop has got as far as that: nothing changes any more
        while True:
            await RisingEdge(self.b.d.own)
            if int(self.b.d.shst.value) == 1:
                self.hot = False

    async def service(self, **kw):
        self.versions.append(await self.b.service(**kw))

    def cut(self, warm):
        """Call it at the moment of the loss of power or of the reset."""
        d = self.b.d
        self.held = warm and int(d.cold.value) == 0
        self.was_hot, self.newest = self.hot, max(self.copies, default=0)
        self.safe = not self.held and bool(int(d.st_safe.value))
        if self.held:                           # the RAM as it is now
            self.ram = self.b.tables()
            if self.finished:
                self.verdict = None
            elif not self.verdict:              # the cold start that is interrupted here counts, not this reset
                self.verdict = self.expected()
        else:
            self.verdict, self.finished = None, False
        self.pending = (self.since, len(self.versions) - 1, int(d.shst.value) == 1) if int(d.n_mark.value) != self.marked else None
        self.found = 0
        self.note(f"{'reset' if warm else 'power lost'}: complete {self.copies}, pending {self.pending}, shst {int(d.shst.value)}, run {int(d.run.value)}")

    def expected(self):
        """What a cold start that has found this copy has to say."""
        if not self.found:
            return NEWDEV, FROM_MARKS
        return (KEPT if (self.copies.get(self.found) or self.pending)[2] else LOST),

    def note(self, text):
        if os.environ.get("NOTES"):
            self.b.d._log.info(text)

    async def lose_power(self, n=10):
        self.cut(False)
        await self.b.power_off(n)
        self.marked = 0
        await self.b.power_on()

    async def reset(self):
        self.cut(True)
        self.marked = int(self.b.d.n_mark.value)
        await self.b.reset()

    async def started(self):
        """Waits for run and looks at what the start has made of it."""
        b, d = self.b, self.b.d
        await b.until("run")
        st, got = int(d.st_start.value), b.tables()
        self.note(f"start {st}, found {self.found}, in the array {await b.copies()}")
        if self.held:
            assert st in (self.verdict or (WARM,)), (st, self.verdict)
            same(got, self.ram, "no loss of power")
        else:
            assert self.found >= self.newest, f"copy {self.found} found, but {self.newest} was complete"
            if self.found > self.newest:
                assert self.pending, "a copy that nobody has written"
                self.copies[self.found] = self.pending
            assert st in self.expected(), (st, self.found)
            assert st == KEPT or not self.safe, "st_safe = 1 when the power went, and the contents are given up"
            self.n_safe += self.safe
            if not self.found:
                same(got, rb.new_tables(SZ, self.marks), "tables from the factory marks")
            else:
                first, last, stopped = self.copies[self.found]
                if stopped:
                    assert not self.was_hot, "contents were changed after the stop"
                    same(got, self.versions[last], "kept")
                else:
                    diffs = [difference(got, rb.blanked(SZ, self.versions[v])) for v in range(max(first, 0), last + 1)]
                    if len(diffs) == 1:
                        assert not diffs[0], "given up: " + diffs[0]
                    elif all(diffs):            # changed while it was being saved: at least what was bad before is bad
                        for p, (_, y) in got.items():
                            for k in range(SZ.t):
                                old, new, now = (rb.unpack(z[p][1][k], rb.PHY)["state"] == rb.BAD for z in
                                                 (self.versions[max(first, 0)], self.versions[last], got))
                                assert old <= now <= new, f"block {k} of plane {p}: bad {old}, {new}, found {now}"
        self.versions.append(got)
        self.since = len(self.versions) - 1
        self.tally[st] = self.tally.get(st, 0) + 1
        self.told += b.events()
        for j, (num, stopped) in (await b.copies()).items():
            assert not stopped or (BLOCK, j) in self.told, f"copy {num} of a stop on plane {j} could be believed later"
        await b.not_believed()
        return st


# ================================================================ one thing after the other
@counts
async def first_start(dut):
    """New device with factory marks: tables, nothing written before run, then two copies bit by bit, no event."""
    for seed, share in enumerate((0.0, 0.03, 0.25)):
        b = await Bench(dut, seed).start(power=False)
        marks = await b.factory(share)
        for j in (0, 2):                                    # at least two good table blocks
            await b.bk(MARK, SZ.page(SZ.t, 0, j))
            marks[j].discard(SZ.t)
        t = await b.until("run")
        assert int(dut.st_start.value) == NEWDEV and int(dut.st_copy.value) == 0 and int(dut.n_prog.value) == int(dut.n_erase.value) == 0
        got = b.tables()
        same(got, rb.new_tables(SZ, marks), "first start", True)
        await b.saved(2)
        await b.tick(2000)
        assert int(dut.st_copy.value) == 2 and b.events() == []
        same(b.tables(), got, "a copy changes nothing", True)
        cop = await b.copies()
        assert sorted(cop.values()) == [(1, 0), (2, 0)] and len({j // 2 for j in cop}) == 2, cop
        await b.check_copy(max(cop, key=cop.get), got, 2, 0)
        dut._log.info(f"{sum(map(len, marks.values()))} bad blocks, run after {t:.0f} ns, copies {cop}")


@counts
async def service(dut):
    """Stop, power off, on: all is kept. Loss of power in service: contents given up, wear and bad blocks from the last copy."""
    b = await Bench(dut, 3, cfg_stall_pm=100, cfg_slow=200, cfg_ev_pm=500, cfg_wr_pm=20, cfg_rd_pm=50).start()
    await b.until("run")
    times = {}
    for turn in range(6):
        await b.saved(2)
        t = await b.service()
        if turn != 4:                                       # else the stop comes at once
            await b.saved(2)
        await b.stop()
        b.num = int(dut.st_copy.value) if turn == 4 else b.num + 1
        assert int(dut.own.value) and not int(dut.run.value) and int(dut.st_copy.value) == b.num
        stopped = b.tables()
        same(stopped, t, "a stop changes nothing")
        cop = await b.copies()
        mine = [j for j in cop if cop[j] == (b.num, 1)]
        assert len(mine) == 2 and mine[0] // 2 == mine[1] // 2 and sum(s for _, s in cop.values()) == 2, cop
        assert all(b.table_block(j)["pec"] == b.erases(j) for j in range(SZ.nt)), "erases of the table blocks"
        for j in mine:
            await b.check_copy(j, stopped, b.num, 1)
        if turn % 3 == 2:                                   # on again without loss of power
            await b.go_on()
        else:
            await b.power_off()
            await b.power_on()
            times.setdefault("kept", await b.until("run"))
            assert int(dut.st_start.value) == KEPT
        b.num += 1
        assert int(dut.st_copy.value) == b.num
        same(b.tables(), stopped, "kept")
        cop = await b.copies()
        assert sum(s for _, s in cop.values()) == 0 and list(cop.values()).count((b.num, 0)) == 2, cop
        assert b.events() == []
        t = await b.service()                               # reported and saved ...
        await b.saved(2)
        n = {j: b.erases(j) for j in range(SZ.nt)}
        b.used()                                            # ... and then changes that nobody saves
        await b.power_off()
        await b.power_on()
        times.setdefault("given up", await b.until("run"))
        assert int(dut.st_start.value) == LOST and int(dut.st_copy.value) == b.num
        same(b.tables(), rb.blanked(SZ, t), "given up")
        assert all(b.table_block(j)["pec"] == n[j] for j in range(SZ.nt)), "erases of the table blocks"
        await b.until("ev_n", b.ev0 + 1)
        assert b.events() == [(GIVEN_UP, 0)]
    dut._log.info(f"copies {b.num}, from power-up to run {times} ns, since then {int(dut.n_wr.value)} programs and erases, {int(dut.n_rd.value)} reads")


@counts
async def warm(dut):
    """Reset of the base die in service: the tables stay as they are, nothing is written before run."""
    b = await Bench(dut, 4, cfg_slow=100).start()
    await b.until("run")
    for k in range(5):
        if k % 2:
            await b.until("st_copy", int(dut.st_copy.value) + 1)
        t = b.used(busy=True)
        await b.tick(3)                         # tables_ok has to get through to the registers that are always on
        n = int(dut.n_mark.value), int(dut.n_erase.value)
        await b.reset()
        time = await b.until("run")
        assert int(dut.st_start.value) == WARM
        assert int(dut.n_mark.value) == n[0] and int(dut.n_erase.value) - n[1] <= 1, "written before run"
        same(b.tables(), t, "warm")
    assert b.events() == []
    dut._log.info(f"run {time:.0f} ns after the reset")


# ================================================================ loss of power at every step
async def prepare(dut, seed, **cfg):
    """A channel in service with both copies complete, and what is known about it."""
    b = await Bench(dut, seed, **cfg).start(power=False)
    life = Life(b)
    await b.power_on()
    await life.started()
    await b.until("st_copy", 2)
    return b, life


async def rest(b):
    """Until nothing is owed any more."""
    n = 0
    while await b.ops(1, 6000):
        n += 1
        assert n < 400, "copies without end"
    b.num = int(b.d.st_copy.value)


@counts
@cocotb.parametrize(scene=["first", "news", "stop", "start", "twice"])
async def cuts(dut, scene):
    """Every erase and every program of every save, power cut at five points of each: what was promised is there, nothing
    else is claimed. Scenes: first copies, copies after news, a stop, the start after a stop, and that start cut twice."""
    b, life = await prepare(dut, 7)
    tally, done = {}, [False] * 5               # done, per fraction: the scene is over before the cut comes
    for op in range(1, 16):
        for f, part in enumerate((0.02, 0.3, 0.6, 0.93, 1.1)):
            if done[f]:
                continue
            if scene == "first":                # a new device again
                life.end()
                await b.power_off()
                await b.fresh()
                life = Life(b)
                await b.power_on()
                await life.started()
            elif scene == "news":
                await rest(b)
                await life.service()
            else:
                await rest(b)
                if scene == "stop":
                    await life.service()
                    await rest(b)
                    dut.stop_req.value = 1
                else:
                    await b.stop()
                    await life.lose_power()
            before = int(dut.n_erase.value)
            over = not await b.ops(op, START if scene in ("start", "twice") else 30000)
            if over or scene in ("start", "twice") and int(dut.run.value):
                done[f] = True
            await b.tick(1 + part * (600 if int(dut.n_erase.value) != before else 300) + b.rng.randrange(8))
            if scene == "stop" and int(dut.shst.value) == 2:
                tally["complete"] = tally.get("complete", 0) + 1
            await life.lose_power()
            if scene == "twice":                # and once more during the start after it
                await b.ops(b.rng.randrange(1, 7), START)
                await b.tick(b.rng.randrange(1, 700))
                await life.lose_power()
            st = await life.started()
            tally[st] = tally.get(st, 0) + 1
        if all(done):
            break
    codes = {c for c, _ in life.told + b.events()}
    assert codes <= {GIVEN_UP, REBUILT}, codes
    dut._log.info(f"starts after a cut, scene {scene}: {tally}, st_safe = 1 at the cut {life.n_safe} times")
    least = {"first": {NEWDEV: 1, FROM_MARKS: 1, LOST: 15}, "news": {LOST: 25}, "stop": {KEPT: 5, LOST: 5}, "start": {KEPT: 5, LOST: 5}, "twice": {KEPT: 4}}
    assert all(tally.get(st, 0) >= n for st, n in least[scene].items()), tally
    life.end()


async def live(dut, seed, turns, **cfg):
    """Random life of a channel: writes, news, stops, resets and losses of power at any moment, also during a start."""
    b = await Bench(dut, seed, **cfg).start(power=False)
    marks = await b.factory(b.rng.choice((0, 0.04)))
    for j in b.rng.sample(range(SZ.nt // 2), 3):            # three pairs of table blocks are good to begin with
        for side in range(2):
            await b.bk(MARK, SZ.page(SZ.t, 0, 2 * j + side))
            marks[2 * j + side].discard(SZ.t)
    life, rng = Life(b, marks), b.rng
    t_boot = 30000
    for turn in range(turns):
        while rng.random() < 0.35:                          # never gets to run
            if rng.random() < 0.5:
                await b.ops(rng.randrange(1, 8), t_boot)
                await b.tick(rng.randrange(1, 700))
            else:
                await b.tick(1 + int(t_boot * rng.random() ** 2))
            await (life.reset() if rng.random() < 0.4 else life.lose_power(rng.choice((1, 10, 50))))
        t0 = get_sim_time("ns")
        await life.started()
        t_boot = round(get_sim_time("ns") - t0) + 1000
        for _ in range(rng.randrange(5)):                   # service
            what = rng.random()
            if what < 0.45:
                await life.service(busy=rng.random() < 0.3)
            elif what < 0.65:
                await b.tick(rng.randrange(1, 9000))
            else:
                dut.stop_req.value = 1
                if rng.random() < 0.3:                      # something else happens before it is over
                    await b.tick(rng.randrange(1, 12000))
                    break
                await b.until("shst", 2)
                if rng.random() < 0.5:
                    break
                await b.tick(rng.randrange(1, 300))
                dut.stop_req.value = 0
                if rng.random() < 0.3:
                    await b.tick(rng.randrange(1, 9000))
                    break
                await b.until("run")
        await (life.reset() if rng.random() < 0.3 else life.lose_power(rng.choice((1, 10, 50))))
    await life.started()
    n = {}
    for c, _ in life.told + b.events():
        n[c] = n.get(c, 0) + 1
    dut._log.info(f"starts {life.tally}, st_safe = 1 at a loss of power {life.n_safe} times, events {n}, copies {len(life.copies)}, bad table blocks "
                  f"{[j for j in range(SZ.nt) if b.table_block(j)['state'] == rb.BAD]}")
    life.end()
    return n


@cocotb.test()
async def life_1(dut):
    """Random life, core dies without faults, neighbours that take their time."""
    n = await live(dut, 11, 25, cfg_stall_pm=100, cfg_slow=100, cfg_ev_pm=300, cfg_wr_pm=20, cfg_rd_pm=50)
    assert set(n) <= {GIVEN_UP, REBUILT}, n


@cocotb.test()
async def life_2(dut):
    """Random life with raw errors and moved read levels."""
    n = await live(dut, 12, 25, cfg_rber=round(1e-3 * 2**32), cfg_shift_pm=300, cfg_wr_pm=30, cfg_walk=200)
    assert set(n) <= {GIVEN_UP, REBUILT}, n


@cocotb.test()
async def life_3(dut):
    """Random life in which every 100th program or erase fails, until there may be no table block left."""
    n = await live(dut, 13, 25, cfg_pfail_pm=10, cfg_ev_pm=300)
    assert set(n) <= {GIVEN_UP, REBUILT, BLOCK}, n


# ================================================================ damaged copies
async def where(b, num):
    """Planes that have copy num."""
    return sorted(j for j, c in (await b.copies()).items() if c[0] == num)


@counts
async def damage(dut):
    """Pages of copies that cannot be read any more: other plane, other copy, older tables, factory marks."""
    b, life = await prepare(dut, 21)
    life.end()
    b.num = 2
    t = b.tables()

    async def again(kill, st, events, want, planes=()):
        """Loses power, damages pages, starts, repairs them."""
        await b.power_off(3)
        dut.pwr_n.value = 1
        await b.tick(2)
        for pg, j in kill:
            await b.bk(KILL, SZ.page(SZ.t, pg, j), 1)
        await b.power_on()
        await b.until("run")
        got = int(dut.st_start.value)
        assert got == st, (got, st, kill)
        for pg, j in kill:
            await b.bk(KILL, SZ.page(SZ.t, pg, j), 0)
        same(b.tables(), want, f"after damage {kill}")
        await b.tick(5)
        assert b.events() == events, (kill, events)

    for pg in range(SZ.d + 1):                              # the newest copy, on one plane: the one before it knows as much
        old, t = t, await b.service()
        await b.saved(2)
        (j,), (k,) = await where(b, b.num), await where(b, b.num - 1)
        await again([(pg, j)], LOST, [(OLDER, 0)] * (pg < SZ.d) + [(GIVEN_UP, 0)], rb.blanked(SZ, t))
        await rest(b)
        t = await b.service()
        await b.saved(2)
        old, t = t, await b.service()                       # both copies that know of the last news
        await b.saved(2)
        (j,), (k,) = await where(b, b.num), await where(b, b.num - 1)
        await again([(pg, j), (pg, k)], LOST, [(OLDER, 0)] * 2 * (pg < SZ.d) + [(GIVEN_UP, 0)], rb.blanked(SZ, old))
        await rest(b)
        for both in (False, True):                          # the copy of a stop, on two planes
            t = await b.service()
            await b.saved(2)
            await b.stop()
            b.num += 1
            j, k = await where(b, b.num)
            if both:
                await again([(pg, j), (pg, k)], LOST, [(OLDER, 0)] * (pg < SZ.d) + [(GIVEN_UP, 0)], rb.blanked(SZ, t))
            else:
                await again([(pg, j if pg else k)], KEPT, [], t)
            await rest(b)
    t = b.tables()                                          # different pages on the two planes
    await b.stop()
    b.num += 1
    j, k = await where(b, b.num)
    await again([(0, j), (SZ.d, k)], KEPT, [], t)
    await rest(b)
    await b.stop()
    everything = [(pg, j) for pg in range(SZ.d + 1) for j in range(SZ.nt)]
    await again(everything, FROM_MARKS, [(REBUILT, 0)], rb.new_tables(SZ, {p: set() for p in range(SZ.np)}))


@counts
async def levels(dut):
    """Pages that can only be read at one of the other levels; more levels than cfg_max_lvl are not tried."""
    b, life = await prepare(dut, 22, cfg_rber=round(5e-4 * 2**32))
    life.end()
    for lvl in (1, 2, 3, 3):
        t = await b.service()
        await b.until("st_copy", int(dut.st_copy.value) + 2)
        await b.stop()
        num = int(dut.st_copy.value)
        most = 3 if b.rng.random() < 0.5 else lvl
        await b.power_off(3)
        dut.pwr_n.value = 1
        await b.tick(2)
        for j in range(SZ.nt):
            for pg in range(SZ.d + 1):
                await b.bk(NEED, SZ.page(SZ.t, pg, j), lvl)
        b.set(cfg_max_lvl=most)
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == KEPT and int(dut.st_copy.value) == num + 1
        same(b.tables(), t, f"level {lvl}")
        assert b.events() == []
        for j in range(SZ.nt):
            for pg in range(SZ.d + 1):
                await b.bk(NEED, SZ.page(SZ.t, pg, j), 0)
    await b.stop()
    await b.power_off(3)
    dut.pwr_n.value = 1
    await b.tick(2)
    n = len({num for num, _ in (await b.copies()).values()})
    for j in range(SZ.nt):
        for pg in range(SZ.d + 1):                          # of page D a single good word is enough, the others count in full
            await b.bk(NEED, SZ.page(SZ.t, pg, j), 3)
    b.set(cfg_max_lvl=2)
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == FROM_MARKS and b.events() == [(OLDER, 0)] * n + [(REBUILT, 0)]


# ================================================================ table blocks that fail
@counts
async def failing(dut):
    """Table blocks that fail when they are erased; none left; none left when the copy of a stop has to go."""
    b, life = await prepare(dut, 31)
    life.end()
    cop = await b.copies()
    last = next(j for j in cop if cop[j][0] == 2)
    dead = [j for j in range(SZ.nt) if j // 2 != last // 2]             # all but the pair with the newest copy
    for j in dead:
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    t = await b.service()
    await b.ops(1, 20000)
    await rest(b)
    ev = b.events()
    assert {p for c, p in ev if c == BLOCK} == set(dead) and len(ev) == len(dead), ev
    (first,) = {j for j in await where(b, int(dut.st_copy.value))}
    assert first // 2 == last // 2, "only one pair is left"
    assert await b.cycle() == LOST
    same(b.tables(), rb.blanked(SZ, t), "saved on the last pair")
    assert {j for j in range(SZ.nt) if b.table_block(j)["state"] == rb.BAD} == set(dead)
    b.events()
    await rest(b)
    t = await b.service()                                               # the stop and the start after it on the same pair
    await b.stop()
    assert await b.cycle() == KEPT
    same(b.tables(), t, "kept on the last pair")
    assert not any(s for _, s in (await b.copies()).values())
    b.events()
    for j in range(SZ.nt):                                              # nothing is left
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    await b.service()
    await b.until("ev_n", b.ev0 + 3)
    assert sorted(b.events()) == sorted([(BLOCK, last // 2 * 2), (BLOCK, last // 2 * 2 + 1), (UNSAVED, 0)])
    await b.tick(3000)
    assert int(dut.run.value) and b.events() == []                      # goes on without
    await b.service()
    await b.until("ev_n", b.ev0 + 1)
    await b.stop()
    await b.tick(5)
    assert b.events() == [(UNSAVED, 0)] * 2
    await b.go_on()

    b, life = await prepare(dut, 34)                                    # the copy of a stop cannot be erased: it stays, but
    life.end()                                                          # nobody may ever believe it after a run
    await b.stop()
    old = await where(b, int(dut.st_copy.value))
    for j in old:
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    b.events()
    await b.go_on()
    await rest(b)
    assert set(b.events()) == {(BLOCK, j) for j in old}
    t = await b.service()
    await rest(b)
    cop = await b.copies()
    assert {j for j in cop if cop[j][1]} == set(old), cop
    assert await b.cycle() == LOST
    same(b.tables(), rb.blanked(SZ, t), "with the old copy of a stop in the array")
    await rest(b)
    b.events()
    await b.power_off(3)                                                # not even if all newer copies are damaged
    dut.pwr_n.value = 1
    await b.tick(2)
    newer = {num for num, _ in (await b.copies()).values() if num > cop[old[0]][0]}
    for j in range(SZ.nt):
        if j not in old:
            await b.bk(KILL, SZ.page(SZ.t, 0, j), 1)
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == LOST
    await b.tick(5)
    assert b.events() == [(OLDER, 0)] * len(newer) + [(GIVEN_UP, 0)] + [(BLOCK, j) for j in old]     # tables from before the failure

    b, life = await prepare(dut, 32)                                    # the copy of the stop cannot be replaced
    life.end()
    await b.stop()
    await b.power_off(3)
    dut.pwr_n.value = 1
    await b.tick(2)
    for j in range(SZ.nt):
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    await b.power_on()
    await b.until("fatal")
    await b.tick(5)
    ev = b.events()
    told = {p for c, p in ev[:-1] if c == BLOCK}                        # nothing is untried
    assert ev[-1] == (UNSAVED, 0) and len(told) == len(ev) - 1 == SZ.nt and not int(dut.run.value), ev

    b = await Bench(dut, 33).start(power=False)                         # bad from the factory, all of them
    dut.rst_n.value, dut.pwr_n.value = 0, 1
    await b.tick(2)
    marks = {p: {SZ.t} if p < SZ.nt else set() for p in range(SZ.np)}
    for p in range(SZ.nt):
        await b.bk(MARK, SZ.page(SZ.t, 0, p), 1)
    dut.rst_n.value = 1
    await b.until("run")
    same(b.tables(), rb.new_tables(SZ, marks), "no table block", True)
    await b.tick(3000)
    assert b.events() == [(UNSAVED, 0)] and int(dut.n_erase.value) == 0 and int(dut.n_prog.value) == 0
    assert await b.cycle() == NEWDEV


@counts
async def last_pair(dut):
    """One pair of table blocks is left, and the copy of a stop stays in blocks that cannot be erased any more. Power cut at
    some step of a save: that old copy is never believed, and the newest one is always there. With a single plane left
    nothing is saved any more."""
    b, life = await prepare(dut, 37)
    await life.service()
    await b.stop()
    old = await where(b, int(dut.st_copy.value))
    good = (old[0] // 2 + 1) % (SZ.nt // 2)                             # where the copy before the next run goes
    for j in range(SZ.nt):
        if j // 2 != good:
            await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    await b.go_on()
    tally = {}
    for turn in range(48):
        await rest(b)
        await life.service()
        if turn % 4:                                                    # else: during the copies of these news
            await rest(b)
            dut.stop_req.value = 1                                      # 1: during the stop
            if turn % 4 > 1:                                            # 2, 3: during the start after it
                await b.until("shst", 2)
                if turn % 4 == 3:
                    await life.lose_power()
                dut.stop_req.value = 0
        await b.ops(b.rng.randrange(1, 7), START)
        await b.tick(b.rng.randrange(1, 700))
        await life.lose_power()
        st = await life.started()
        tally[st] = tally.get(st, 0) + 1
        cop = await b.copies()
        assert all(cop[j][1] for j in old) and {j for j in cop if cop[j][0] > cop[old[0]][0]} <= {2 * good, 2 * good + 1}, cop
    dut._log.info(f"starts {tally}, copies {len(life.copies)}")
    assert tally.get(KEPT, 0) >= 4 and tally.get(LOST, 0) >= 12, tally
    life.end()
    await rest(b)
    t = b.tables()
    await b.stop()                                                      # at a start only the plane with the copy of the stop is left:
    num = int(dut.st_copy.value)                                        # without it the old copy would be the newest one
    (j,), b.ev0 = await where(b, num), int(dut.ev_n.value)
    await b.power_off(3)
    dut.pwr_n.value = 1
    await b.tick(2)
    await b.bk(DEAD, SZ.page(SZ.t, 0, j ^ 1), 1)
    await b.power_on()
    await b.until("fatal")
    await b.tick(5)
    assert b.events() == [(BLOCK, j ^ 1), (UNSAVED, 0)] and await where(b, num) == [j]
    await b.bk(DEAD, SZ.page(SZ.t, 0, j ^ 1), 0)
    assert await b.cycle() == KEPT
    same(b.tables(), t, "kept")
    await rest(b)
    num = int(dut.st_copy.value)
    (j,), b.ev0 = await where(b, num), int(dut.ev_n.value)
    t = b.tables()
    await b.bk(DEAD, SZ.page(SZ.t, 0, j ^ 1), 1)
    await b.service()
    await rest(b)
    assert b.events() == [(BLOCK, j ^ 1), (UNSAVED, 0)]
    await b.stop()
    await b.tick(5)
    assert b.events() == [(UNSAVED, 0)]
    for _ in range(3):
        assert await b.cycle() == LOST and int(dut.st_copy.value) == num
        same(b.tables(), rb.blanked(SZ, t), "the last copy that could be saved")
        await rest(b)
        assert b.events() == [(GIVEN_UP, 0), (BLOCK, j ^ 1), (UNSAVED, 0)]


@counts
async def program_fails(dut):
    """The first or the last page of a copy cannot be programmed: that block is told to the log and never used again, the
    copy comes on other planes, and a start finds it."""
    b, life = await prepare(dut, 36)
    life.end()
    bad = set()
    for page, stop in ((0, False), (SZ.d, False), (SZ.d, True), (0, True)):
        await rest(b)
        b.events()
        if stop:
            t = b.used()                                                # nobody has told: only this copy knows it
            dut.stop_req.value = 1
        else:
            t = await b.service()
        n, e = int(dut.n_prog.value), int(dut.n_erase.value)
        await b.ops(1)                                                  # the erase; whether an operation fails is drawn at its start
        while int(dut.n_prog.value) - n < page * (int(dut.n_erase.value) - e):
            await b.ops(1)
        b.set(cfg_pfail_pm=1000)
        await b.ops(1)
        await b.tick(2)
        b.set(cfg_pfail_pm=0)
        if stop:
            await b.until("shst", 2)
        else:
            await rest(b)
        await b.tick(20)
        ev, failed = b.events(), {j for j in range(SZ.nt) if int(dut.t_failed.value) >> j & 1}
        assert failed and not failed & bad and sorted(ev) == [(BLOCK, j) for j in sorted(failed)], (ev, failed, bad)
        bad |= failed
        assert await b.cycle() == (KEPT if stop else LOST)
        same(b.tables(), t if stop else rb.blanked(SZ, t), f"page {page} of a copy has failed")
        assert {j for j in range(SZ.nt) if b.table_block(j)["state"] == rb.BAD} == bad


async def half_copy(b, both=False, others=False):
    """A stop whose copy fails at its last page, on one plane or on both: the page can be read all the same. others: every other
    table block fails from then on. Returns its planes, those that have failed, and its number; the stop goes on."""
    d = b.d
    old, tried = [b.erases(j) for j in range(SZ.nt)], b.num + 1
    n, e = int(d.n_prog.value), int(d.n_erase.value)
    b.events()
    d.stop_req.value = 1
    await b.ops(1)
    while int(d.n_prog.value) - n < SZ.d * (int(d.n_erase.value) - e):
        await b.ops(1)
    planes = [j for j in range(SZ.nt) if b.erases(j) > old[j]]
    fails = planes if both else planes[-1:]
    for j in range(SZ.nt):
        if j in fails or others and j not in planes:
            await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    await b.ops(1)
    cells = rb.cells_of(SZ, rb.entries_of(SZ, b.tables()), tried, 1)
    await b.tick(330)
    for j in fails:
        assert await b.page_cells(SZ.page(SZ.t, 0, j)) == cells[:64], "page 0 of the copy that was tried"
        for k in range(32):                                             # now its last page can be read
            await b.bk(POKE, SZ.page(SZ.t, SZ.d, j), cells[64 * SZ.d + 2 * k] | cells[64 * SZ.d + 2 * k + 1] << 576, k)
    return planes, fails, tried


@counts
async def half_a_stop(dut):
    """The last page of the copy of a stop fails, on one plane or on both, and then perhaps every other table block as well.
    What the core dies leave of such a page may still be readable: here it is. The channel runs again only when there is a
    newer copy, and it does not only if no table block can be written any more."""
    for dead, both, then, on in ((0, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1), (0, 0, 1, 0), (0, 1, 1, 1), (3, 0, 0, 1), (3, 0, 0, 0), (3, 0, 1, 1)):
        b, life = await prepare(dut, 39)
        life.end()
        await rest(b)
        newest = (await where(b, b.num))[0]
        for j in range(SZ.nt):                                          # 3: only the pair with the newest copy is left
            if dead and j // 2 != newest // 2:
                await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
        t = await b.service()
        await rest(b)
        planes, fails, tried = await half_copy(b, both, then)
        assert len(planes) == (1 if dead else 2), planes
        await b.stop()
        safe, cop = int(dut.st_safe.value), await b.copies()
        assert all(cop[j] == (tried, 1) for j in fails) and safe == (not then or not both and not dead), (safe, cop)
        same(b.tables(), t, "a stop changes nothing")
        dut._log.info(f"tried on {planes}, failed on {fails}, safe {safe}, copies {cop}")
        if safe and on:
            await b.go_on()
        elif safe:
            assert await b.cycle() == KEPT
        else:
            dut.stop_req.value = 0
            await First(RisingEdge(dut.run), RisingEdge(dut.fatal), Timer(100_000, "ns"))
            await b.tick(3)
            assert not int(dut.run.value) and int(dut.fatal.value), f"runs, and the newest copy says stopped: {cop}"
            await b.reset()                                             # what has failed stays known
            await b.until("fatal")
            await b.bk(DEAD, SZ.page(SZ.t, 0, planes[0] ^ 1), 0)        # one block works again
            assert await b.cycle() == KEPT
        same(b.tables(), t, "kept")
        await b.not_believed()
        b.used()                                                        # changes that nobody saves
        assert await b.cycle() == LOST, "the copy of the stop was believed after a run"


@counts
async def damaged_newest(dut):
    """The newest copy is damaged, and there is one of a stop. First: it is that of the stop itself, but a second try has left a
    whole one of the same number. Then: it cannot be erased, and one day the page is readable again. Then: nothing but the
    damaged copy says that the one of the stop is old, and its pair is the only one that can still be written. Last, without a
    stop: the two newest are damaged and one pair has failed; the copy that was loaded is overwritten last."""
    async def off(b, kill, planes):
        """Loss of power; page 0 of the newest copy is lost on these planes, or is back."""
        await b.power_off(3)
        dut.pwr_n.value = 1
        await b.tick(2)
        for j in planes:
            await b.bk(KILL, SZ.page(SZ.t, 0, j), kill)

    for alone in (False, True):
        b, life = await prepare(dut, 57)
        life.end()
        t = await b.service()
        await rest(b)
        planes, fails, tried = await half_copy(b)
        await b.stop()
        twins = await where(b, tried)
        assert len(twins) == 4 and int(dut.st_safe.value), twins
        hurt = [j for j in twins if j // 2 == twins[0] // 2]            # the first ones that a start finds
        for j in range(SZ.nt) if alone else ():                         # the next copy has to go to the pair that is damaged
            if j not in twins:
                await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
        await off(b, 1, hurt)
        b.events()
        await b.power_on()
        if alone:
            old = [b.erases(j) for j in range(SZ.nt)]
            while sum(b.erases(j) > old[j] for j in twins) == 0:
                assert await b.ops(1), "no new copy"
            await b.power_off()
            await b.power_on()
        await b.until("run")
        same(b.tables(), t, "the second copy of the stop")
        codes = [c for c, _ in b.events()]
        assert int(dut.st_start.value) == KEPT and (OLDER in codes or alone) and GIVEN_UP not in codes, codes
        await b.not_believed()
        await off(b, 0, hurt)
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == LOST

    b, life = await prepare(dut, 58)
    life.end()
    await b.service()
    await rest(b)
    await b.stop()
    newest = await where(b, int(dut.st_copy.value))
    await off(b, 1, newest)
    for j in newest:
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    b.events()
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == LOST and b.events()[:2] == [(OLDER, 0), (GIVEN_UP, 0)]
    await b.not_believed()
    b.used()
    await off(b, 0, newest)
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == LOST, "the copy of the stop was believed after a run"

    for more in (0, 1, SZ.d, SZ.d + 1):
        b, life = await prepare(dut, 59)
        life.end()
        await b.service()
        await rest(b)
        await b.stop()
        stop = await where(b, int(dut.st_copy.value))
        free = [j for j in range(SZ.nt) if j // 2 == (stop[0] // 2 + 1) % (SZ.nt // 2)]
        for j in range(SZ.nt):
            if j not in free:
                await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
        dut.stop_req.value = 0
        await b.until("run")
        await off(b, 1, free)
        cop, old = await b.copies(), [b.erases(j) for j in range(SZ.nt)]
        assert all(cop[j] == (int(cop[stop[0]][0]) + 1, 0) for j in free) and all(cop[j][1] for j in stop), cop
        await b.power_on()
        while sum(b.erases(j) > old[j] for j in free) == 0:
            assert await b.ops(1), "no new copy"
        await b.ops(more) if more else None
        await b.power_off()
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == LOST, f"the copy of the stop was believed after a run, cut {more} later"
        await b.not_believed()

    b, life = await prepare(dut, 60)
    life.end()
    for j in (SZ.nt - 2, SZ.nt - 1):
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    for _ in range(16):                                     # until the next copy would go to the very plane of the third one
        await b.service()
        await rest(b)
        at = {n: j for j, (n, _) in (await b.copies()).items() if j < SZ.nt - 2}
        n = max(at)
        if len({at.get(n - i, -2) // 2 for i in range(3)}) == 3 and n - 2 in at and at[n - 2] % 2 == (n + 1) // (SZ.nt // 2) % 2:
            break
    else:
        assert False, at
    await off(b, 1, (at[n], at[n - 1]))
    b.events()
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == LOST and b.events() == [(OLDER, 0), (OLDER, 0), (GIVEN_UP, 0)] and int(dut.st_copy.value) == n - 2
    await b.until("st_copy", n + 1)
    assert (await b.copies()).get(at[n - 2]) == (n - 2, 0), "the only whole copy was overwritten first"


@counts
async def reset_forgets_nothing(dut):
    """Table blocks that have failed are not tried again after a reset, and no erase is missing in their wear; none counts
    twice after a loss of power or of the RAM."""
    b, life = await prepare(dut, 38)
    life.end()
    dead = {2, 3, 5}
    for j in dead:
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)

    async def some_copies(n=3):
        for _ in range(n):
            await b.service()
            await rest(b)

    async def right(what):
        await b.stop()
        wear = {j: (b.table_block(j)["pec"], b.erases(j)) for j in range(SZ.nt) if j not in dead}
        assert all(x == y for x, y in wear.values()), f"{what}: erases counted and done {wear}"
        assert {j for j in range(SZ.nt) if b.table_block(j)["state"] == rb.BAD} == dead, what

    await some_copies()
    assert sorted(b.events()) == [(BLOCK, j) for j in sorted(dead)]
    n = [b.erases(j) for j in sorted(dead)]
    for turn in range(3):
        for _ in range(2):
            await b.reset()
            await b.until("run")
            assert int(dut.st_start.value) == WARM
            await some_copies(2)
        assert b.events() == [] and [b.erases(j) for j in sorted(dead)] == n, "a table block that has failed was tried again"
        if turn:                                                        # first the counts of a stop after the resets
            await b.power_off()                                         # then: power lost; and the RAM lost, but nobody knows
            b.set(cfg_warm=turn - 1, cfg_ram=1)
            await b.power_off(3)
            await b.power_on()
            await b.until("run")
            b.set(cfg_warm=0)
            assert int(dut.st_start.value) == LOST
            await rest(b)
            assert b.events() == [(GIVEN_UP, 0)]
        await right(("resets", "loss of power", "loss of the RAM")[turn])
        await b.go_on()
        await rest(b)


# ================================================================ heat
@counts
async def cattrip_stays(dut):
    """Table 34: CATTRIP is high in severe throttling and in shutdown, also when the channel has stopped for it."""
    b, life = await prepare(dut, 35)
    life.end()
    for sev, tj, stop in ((1, 201, 1), (1, 212, 0), (0, 212, 0)):       # 100.5 C, then EN = 0; then 106 C; 106 C, severe is off
        await b.reset()                                                 # the only way out of the shutdown
        await b.until("run")
        await rest(b)
        assert not int(dut.cattrip.value)
        b.set(cfg_sev=sev)
        if sev:
            b.set(tj=201)
            await b.tick(20)
            assert int(dut.cattrip.value) and not int(dut.hot.value)
        b.set(tj=tj, stop_req=stop)
        high = 0
        for _ in range(100):
            await b.tick()
            high += int(dut.cattrip.value)
        await b.until("shst", 2)
        assert high >= (100 if sev else 85) and int(dut.cattrip.value) and int(dut.ces.value) and int(dut.st_safe.value), (sev, tj, high)
        assert int(dut.hot.value) == (tj == 212)
        b.set(tj=80, stop_req=0)


# ================================================================ core dies that do not answer
@counts
async def silent(dut):
    """Planes that never answer, a core-die channel that never gets ready, a plane that stays busy during a stop."""
    b, life = await prepare(dut, 41)
    life.end()
    t = await b.service()
    await b.saved(4)
    await b.stop()
    num = int(dut.st_copy.value)
    j, k = await where(b, num)
    await b.power_off()                                     # one plane with the copy of the stop does not answer
    b.set(cfg_mute=1 << j)
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == KEPT and int(dut.st_copy.value) == num + LEAP + 1
    first, both = await where(b, num + LEAP), await where(b, num + LEAP + 1)
    assert first and both and first[0] // 2 != both[0] // 2, f"two new copies before run, on two pairs: {first}, {both}"
    same(b.tables(), t, "kept, one plane silent")
    b.set(cfg_mute=0)                                       # it is back, with its old copy
    assert await b.cycle() == LOST
    assert not any(s for _, s in (await b.copies()).values())
    await b.stop()
    num = int(dut.st_copy.value)
    j, k = await where(b, num)
    await b.power_off()                                     # both do not answer: a copy with a higher number is there before run
    b.set(cfg_mute=1 << j | 1 << k)
    b.events()
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == LOST and int(dut.st_copy.value) > num and b.events() == [(GIVEN_UP, 0)]
    b.used()
    b.set(cfg_mute=0)
    assert await b.cycle() == LOST, "the copy of the stop was believed after a run"
    b.events()
    await rest(b)
    await b.stop()                                          # one of both does not answer, all others are bad: the copy before run
    num = int(dut.st_copy.value)                            # goes to the plane that is left, later ones would have to erase it,
    j, k = await where(b, num)                              # and the silent plane may still say "stopped"
    await b.power_off(3)
    dut.pwr_n.value = 1
    await b.tick(2)
    others = [i for i in range(SZ.nt) if i not in (j, k)]
    for i in others:
        await b.bk(DEAD, SZ.page(SZ.t, 0, i), 1)
    b.set(cfg_mute=1 << j)
    b.events()
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == KEPT and int(dut.st_copy.value) > num and await where(b, int(dut.st_copy.value)) == [k]
    assert (int(dut.st_copy.value) - num) % LEAP == 0, "the only copy was written a second time"
    b.events()
    await b.service()
    await b.ops(1, 6000)
    b.set(cfg_mute=0)
    assert await b.cycle() == LOST, "the copy of the stop was believed after a run"
    assert b.events()[0] == (UNSAVED, 0)
    for i in others:
        await b.bk(DEAD, SZ.page(SZ.t, 0, i), 0)
    await b.power_off()                                     # none of the planes with tables
    b.set(cfg_mute=(1 << SZ.nt) - 1)
    await b.power_on()
    await b.until("fatal")
    await b.tick(3)
    assert b.events() == [(UNSAVED, 0)] and not int(dut.run.value)
    await b.power_off()
    b.set(cfg_mute=0, cfg_deaf=2)                           # a channel
    await b.power_on()
    await b.until("fatal")
    await b.tick(3)
    assert b.events() == [(SILENT, 0)] and not int(dut.run.value) and int(dut.own.value)
    await b.power_off()
    b.set(cfg_deaf=0)
    await b.power_on()
    await b.until("run")
    await rest(b)
    b.set(cfg_mute=1 << SZ.nt)                              # nobody works with this plane, but it does not get idle
    dut.stop_req.value = 1
    assert await b.until("shst", 2) > LIMIT
    b.set(cfg_mute=0)
    assert await b.cycle() == KEPT
    dut.stop_req.value = 1                                  # not quiet: the stop waits
    dut.quiet.value = 0
    await b.tick(3 * LIMIT)
    assert int(dut.shst.value) == 1 and not int(dut.own.value)
    dut.quiet.value = 1
    await b.until("shst", 2)


async def next_on(b, pair):
    """Brings the newest copy to the pair in front of this one, where the next one goes then."""
    for turn in range(16):
        if (await where(b, int(b.d.st_copy.value)))[0] // 2 == (pair - 1) % (SZ.nt // 2):
            return
        if turn % 2:
            await b.stop()
            await b.go_on()
        else:
            await b.service()
        await rest(b)
    assert False, "the newest copy does not get there"


@counts
async def silent_again(dut):
    """A table plane is silent, and at the next start another one: the one that alone has the copy of a stop. The channel runs, the
    power goes. At the third start all planes are back, or the first one is silent once more, or the one with the newest copy is.
    Then the same with a copy of a stop that nobody can erase. Contents that may have changed are never taken for good."""
    turns = 0
    for one, then in ((7, "all"), (7, "first"), (0, "all"), (5, "newest")):
        b, life = await prepare(dut, 61)
        life.end()
        await rest(b)
        await b.power_off()
        b.set(cfg_mute=1 << one)
        await b.power_on()
        await b.until("run")
        await rest(b)
        await next_on(b, one // 2)
        b.used()
        await b.stop()
        num = int(dut.st_copy.value)
        assert await where(b, num) == [one ^ 1] and int(dut.st_safe.value), "the copy of the stop on one plane alone"
        await b.power_off()
        b.set(cfg_mute=1 << (one ^ 1))
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == LOST
        t = b.tables()
        b.used()                                            # from here on the copy of the stop is a lie
        last = await where(b, int(dut.st_copy.value))
        cop = await b.copies()
        await b.power_off()
        b.set(cfg_mute={"all": 0, "first": 1 << one, "newest": sum(1 << j for j in last)}[then])
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == LOST, f"the copy of the stop was believed after a run: {one}, {then}, {cop}"
        same(b.tables(), rb.blanked(SZ, t), "the tables of the last start")
        turns += 1
        b.set(cfg_mute=0)
        assert await b.cycle() == LOST and not any(s for _, s in (await b.copies()).values())

    for then in ("all", "newest"):                          # the planes with the copy of the stop cannot be erased any more
        b, life = await prepare(dut, 62)
        life.end()
        await rest(b)
        b.used()
        await b.stop()
        num = int(dut.st_copy.value)
        stop = await where(b, num)
        for j in stop:
            await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
        await b.go_on()
        cop = await b.copies()
        newer = {j // 2 for j, (n, _) in cop.items() if n > num}
        assert all(cop.get(j) == (num, 1) for j in stop) and len(newer) == 2, f"two newer copies before run: {cop}"
        t = b.tables()
        b.used()
        last = await where(b, int(dut.st_copy.value))
        await b.power_off()
        b.set(cfg_mute=sum(1 << j for j in last) if then == "newest" else 0)
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == LOST, f"the copy of the stop was believed after a run: {then}, {cop}"
        same(b.tables(), rb.blanked(SZ, t), "the tables of the last start")
        turns += 1
    dut._log.info(f"{turns} scenes")


@counts
async def silent_lives(dut):
    """At most starts one table plane is silent, now this one, now that one; the power goes at any moment, also during a stop or
    a start. Contents are kept only if nothing has run since the stop, and they are kept if st_safe was 1 and all planes answer."""
    b, life = await prepare(dut, 63)
    life.end()
    rng, d, seen = b.rng, dut, {}
    truth, safe = None, False                               # tables of the last stop, as long as nothing has run since
    for turn in range(20):
        for _ in range(rng.randrange(3)):
            await b.service()
            await (rest(b) if rng.random() < 0.7 else b.tick(rng.randrange(1, 6000)))
        if rng.random() < 0.8:
            truth, d.stop_req.value = b.tables(), 1         # nobody changes them any more
            await (b.until("shst", 2) if rng.random() < 0.85 else b.tick(rng.randrange(1, 9000)))
        await b.tick(3)
        safe = bool(int(d.st_safe.value))
        while True:                                         # until a start gets as far as run
            await b.power_off(rng.choice((1, 10)))
            mute = rng.randrange(SZ.nt) if rng.random() < 0.75 else None
            b.set(cfg_mute=0 if mute is None else 1 << mute)
            await b.power_on()
            if rng.random() < 0.8:
                break
            await b.tick(rng.randrange(1, 40000))
            safe = False                                    # a copy that was written before run may have ended them
            if int(d.run.value) or int(d.st_start.value):
                truth = None
        await b.until("run")
        st, got = int(d.st_start.value), b.tables()
        what = "silent" if mute is not None else "all planes"
        assert st in (LOST, KEPT), st
        if st == KEPT:
            assert truth, f"turn {turn}, {what}: contents of a stop that is over, copies {await b.copies()}"
            same(got, truth, f"turn {turn}, {what}: kept, copies {await b.copies()}")
        assert st == KEPT or not safe or mute is not None, f"turn {turn}: st_safe = 1, all planes answer, and the contents are given up"
        seen[what, st] = seen.get((what, st), 0) + 1
        truth = None
        b.used()
        await b.tick(2)                                     # they are in the RAM now
    dut._log.info(f"starts {seen}")
    assert seen.get(("silent", KEPT), 0) > 2 and seen.get(("silent", LOST), 0) > 2, seen


@counts
@cocotb.parametrize(scene=["none", "no_copy", "older_copy", "kept", "run"])
async def silent_and_back(dut, scene):
    """No table plane answers at a cold start: fatal. Then all of them answer and the host writes BUCR, the power stays on: the copies count,
    not the tables that the failed start has made from the factory marks. With a reset at every step of its end (none); with two planes that
    answer but have nothing, or only an older copy, to read, and cannot be written; with a start that has kept the contents and is reset before
    run; and with two planes without a copy that can be written, so that the channel runs on them."""
    nobody = (1 << SZ.nt) - 1
    b, life = await prepare(dut, 42 + len(scene))
    life.end()

    async def stopped():
        """An orderly stop whose copy alone has the tables, and the power goes. The copy and what is in it."""
        await b.service()
        await rest(b)
        t = b.used()
        await b.tick(2)
        await b.stop()
        num = int(dut.st_copy.value)
        at = await where(b, num)
        await b.power_off()
        b.events()
        dut.pwr_n.value = 1
        await b.tick(2)
        return num, at, t

    async def back(num, t, what):
        """All planes answer again. BUCR: the contents are there. What the run then changes is there after the next one."""
        b.set(cfg_mute=0)
        await b.reset()
        await b.until("run")
        st = int(dut.st_start.value)
        assert st == KEPT, f"{what}: st_start = {st}, copies {await b.copies()}"
        same(b.tables(), t, f"{what}: kept")
        assert (int(dut.st_copy.value) - num) % LEAP in (1, 2)
        await b.not_believed()
        t = b.used(busy=True)
        await b.tick(3)
        await b.reset()
        await b.until("run")
        assert int(dut.st_start.value) == WARM, f"{what}: the start after a run"
        same(b.tables(), t, f"{what}: changed by the run")
        await rest(b)

    for cut in (0, 1, 2, 3, 4, 6) if scene == "none" else ():
        num, at, t = await stopped()
        b.set(cfg_mute=nobody)
        await b.power_on()
        if cut:                                             # so many cycles after the tables are called good
            await RisingEdge(dut.tables_ok)
            await b.tick(cut)
        for again in range(0 if cut else 2):
            await b.until("fatal")
            await b.tick(3)
            assert b.events() == [(UNSAVED, 0)] and not int(dut.run.value)
            if not again:
                await b.reset()
        await back(num, t, f"no table plane answered, {cut}")
    if scene == "none":
        return

    num, at, t = await stopped()
    cop = await b.copies()
    q = next(j // 2 for j in range(SZ.nt) if j // 2 != at[0] // 2 and (j in cop or scene != "older_copy"))
    two = (2 * q, 2 * q + 1)
    if scene in ("no_copy", "older_copy"):
        for j in two:
            await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
            if scene == "no_copy":
                await b.bk(KILL, SZ.page(SZ.t, SZ.d, j), 1)
        b.set(cfg_mute=nobody & ~(3 << 2 * q))
        await b.power_on()
        await b.until("fatal")
        await b.tick(3)
        ev = b.events()
        assert ev[0] == (GIVEN_UP if scene == "older_copy" else REBUILT, 0) and ev[-1] == (UNSAVED, 0) and set(ev[1:-1]) == {(BLOCK, j) for j in two}, ev
        await back(num, t, scene)
    elif scene == "kept":                                   # not repeated cold: the new copy that it writes before run does not say "stopped"
        b.set(cfg_mute=3 << 2 * q, cfg_walk=5000)
        for back_again in (0, 1):
            await b.power_on()
            await b.until("tables_ok")
            while (num + LEAP, 0) not in (await b.copies()).values():
                assert not int(dut.run.value)
                await b.ops(1)
                await b.tick(400)
            if back_again:
                b.set(cfg_mute=0)
            await b.reset()
            await b.until("run")
            assert int(dut.st_start.value) == KEPT, "contents that a start has kept, given up by a reset before run"
            same(b.tables(), t, "kept, then a reset before run")
            await b.not_believed()
            if not back_again:
                b.set(cfg_mute=0)
                num, at, t = await stopped()
                q = next(j // 2 for j in range(SZ.nt) if j // 2 != at[0] // 2)
                b.set(cfg_mute=3 << 2 * q)
    else:
        for j in two:                                       # the last page of their copies was cut short
            for k in range(32):
                await b.bk(POKE, SZ.page(SZ.t, SZ.d, j), b.rng.getrandbits(1152), k)
        b.set(cfg_mute=nobody & ~(3 << 2 * q))
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == FROM_MARKS and int(dut.st_copy.value) >= LEAP
        t = b.used()
        await b.tick(3)
        b.set(cfg_mute=0)
        await b.reset()                                     # BUCR when the six are back, with the copy of the stop
        await b.until("run")
        assert int(dut.st_start.value) == WARM, "tables with which the channel has run"
        same(b.tables(), t, "changed by the run")
        await b.not_believed()
        assert await b.cycle() == LOST


@counts
async def all_fail_and_back(dut):
    """After an orderly stop reads work, but no erase: fatal, all table blocks have failed. When erases work again a reset is enough, and only
    blocks that the tables call bad are left alone. The new copy goes to another pair than the copy of the stop: the power may go at every
    step of it."""
    b, life = await prepare(dut, 46)
    life.end()
    bad = {0, 5}                                            # these fail in service, the copies know it
    for j in bad:
        await b.bk(DEAD, SZ.page(SZ.t, 0, j), 1)
    for _ in range(5):
        await b.service()
        await rest(b)
    assert sorted(b.events()) == [(BLOCK, j) for j in sorted(bad)]
    for cut in (None, 1, 2, 3, 2 + SZ.d, None):
        t = b.used()
        await b.tick(2)
        await b.stop()
        num = int(dut.st_copy.value)
        at = await where(b, num)
        await b.power_off(3)
        dut.pwr_n.value = 1
        await b.tick(2)
        for j in bad:
            await b.bk(DEAD, SZ.page(SZ.t, 0, j), 0)        # they would work, and nobody may try it
        old = [b.erases(j) for j in sorted(bad)]
        b.events()
        b.set(cfg_pfail_pm=1000)
        await b.power_on()
        for again in range(2):                              # the second time after a reset: all of them are tried once more
            await b.until("fatal")
            await b.tick(3)
            ev = b.events()
            assert sorted(ev[:-1]) == [(BLOCK, j) for j in range(SZ.nt) if j not in bad] and ev[-1] == (UNSAVED, 0), ev
            assert await where(b, num) == at, "a failed erase changes nothing here"
            if again:
                b.set(cfg_pfail_pm=0)
            await b.reset()
        if cut:
            await b.ops(cut)
            await b.power_off(1)
            await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == KEPT, (cut, await b.copies())
        same(b.tables(), t, f"kept, cut {cut}")
        new = await where(b, int(dut.st_copy.value))
        assert new and new[0] // 2 != at[0] // 2, f"the new copy on {new}, the one of the stop was on {at}"
        assert [b.erases(j) for j in sorted(bad)] == old and not b.events(), "a block that the tables call bad was tried"
        assert {j for j in range(SZ.nt) if b.table_block(j)["state"] == rb.BAD} == bad
        await b.not_believed()
        await rest(b)


@counts
async def silent_times(dut):
    """Every start ends, whatever planes are silent. A plane with a table block costs LIMIT, once. When the tables come from the factory marks
    every other pair costs LIMIT / 8 once if both planes are silent, and twice if one is, because the first block of the other one is not
    sensed then and it is taken for silent as well. Nothing is paid for every block. With one silent plane in every pair, too."""
    rng, d, table = random.Random(1000 * SEED + 71), dut, (1 << SZ.nt) - 1
    every = sum(1 << 2 * q + rng.randrange(2) for q in range(SZ.np // 2))
    others = (1 << SZ.np) - 1 - table
    sets = [0, table | others, every, others, table, every & others, 3 << SZ.nt] + [rng.getrandbits(SZ.np) & rng.getrandbits(SZ.np) for _ in range(3)]
    usual, seen = {}, {}
    copies = 2 * ((SZ.d + 1) * 3000 + 2000)                 # two more before run if a table plane is silent, with the times of this bench
    for kind in ("new", "stored"):
        for mute in sets if SZ.np <= 16 else sets[:4] if kind == "new" else ():
            if kind == "new":
                b = await Bench(dut, 71).start(power=False)
                there = {}
            elif not mute:
                b, life = await prepare(dut, 72)
                life.end()
            if kind == "stored":
                await b.service()
                await rest(b)
                await b.stop()
                there = await b.copies()
                await b.power_off()
            waits = LIMIT * (mute & table).bit_count()
            if all(mute >> j & 1 for j in there):           # no copy in sight
                waits += LIMIT // 8 * sum((0, 2, 2, 1)[mute >> 2 * q & 3] for q in range(SZ.nt // 2, SZ.np // 2))
            most = waits + usual.get(kind, 50 * LIMIT) + (copies if mute & table else 0)
            b.set(cfg_mute=mute)
            t0 = get_sim_time("ns")
            await b.power_on()
            assert await First(RisingEdge(d.run), RisingEdge(d.fatal), end := Timer(int(most), "ns")) is not end, \
                f"{kind}, silent {mute:x}: neither run nor fatal after {most:.0f} cycles"
            t = get_sim_time("ns") - t0
            await b.tick(3)
            assert int(d.fatal.value) == (mute & table == table) and t >= waits, (kind, hex(mute), t, waits)
            usual.setdefault(kind, t)
            seen[f"{kind} {mute:x}"] = f"{t:.0f} = {waits} + {t - waits:.0f}"
            b.set(cfg_mute=0)
            if kind == "stored":                            # all of them are back
                await b.reset()
                await b.until("run")
    d._log.info(f"cycles to run or fatal, those for silent planes first, LIMIT = {LIMIT}: {seen}")


@counts
async def silent_resets(dut):
    """Starts that do not get as far as run, one after the other: no table plane answers, or only two, or all but one or two, or every erase and
    program fails for a while; a reset or a loss of power comes at any moment, or when the start has given up. Contents are kept only
    if nothing has run since the stop. They have to be kept if the copy of the stop is still the newest one, or if a start has loaded them
    and only resets came since. And in the end, when all planes answer and can be written, run comes without a loss of power."""
    rng, d, seen, longest = random.Random(1000 * SEED + 64), dut, {}, 0
    everyone, ready = (1 << SZ.nt) - 1, (1 << SZ.np) - 1

    async def start(limit):
        """Up to run, fatal or so many cycles."""
        end = Timer(int(limit), "ns")
        while not (int(d.run.value) or int(d.fatal.value)):
            if await First(RisingEdge(d.run), RisingEdge(d.fatal), end) is end:
                break
        await b.tick()
        return "run" if int(d.run.value) else "fatal" if int(d.fatal.value) else "cut"

    for device in range(5):
        b, life = await prepare(dut, 64 + device)
        life.end()
        for turn in range(4):
            await b.service()
            await (rest(b) if rng.random() < 0.7 else b.tick(rng.randrange(1, 6000)))
            truth, num = b.tables(), None
            if rng.random() < 0.9:
                d.stop_req.value = 1                        # nobody changes them any more
                await b.until("shst", 2)
                await b.tick(3)
                num = int(d.st_copy.value) if int(d.st_safe.value) else None
            power, loaded, way = True, False, []
            for left in range(rng.randrange(1, 4), -1, -1):     # the last start has everything
                newest = max((await b.copies()).values(), default=(0, 0))
                still = int(d.l_idle.value) == ready            # no erase or program is under way that may end after this
                promised = num is not None and (still and newest == (num, 1) or loaded and not power)
                pick = rng.randrange(SZ.nt // 2)
                mute = rng.choice((everyone, everyone, everyone & ~(3 << 2 * pick), 3 << 2 * pick, 1 << rng.randrange(SZ.nt), 0)) if left else 0
                fail = left and not mute and rng.random() < 0.7
                await (b.power_off(rng.choice((1, 10))) if power else b.tick(1))
                b.set(cfg_mute=mute, cfg_pfail_pm=1000 if fail else 0)
                await (b.power_on() if power else b.reset())
                t0 = get_sim_time("ns")
                got = await start(100 * LIMIT if not left else LIMIT * mute.bit_count() + 20000 if rng.random() < 0.5
                                  else rng.randrange(1, LIMIT * mute.bit_count() + 6000))
                if not left:
                    longest = max(longest, get_sim_time("ns") - t0)
                b.set(cfg_pfail_pm=0)
                way.append(f"{'power' if power else 'reset'} {mute:x}{' all fail' if fail else ''}: {got}")
                assert left or got == "run", f"device {device}, turn {turn}: all planes answer and can be written, {way}"
                if got == "run":
                    st = int(d.st_start.value)
                    text = f"device {device}, turn {turn}, {way}, copies {await b.copies()}"
                    if st == KEPT:
                        assert num is not None or newest[1], f"contents of a stop that is over: {text}"
                        same(b.tables(), truth, f"kept, {text}")
                    assert st in (KEPT, LOST, FROM_MARKS, NEWDEV) and (st == KEPT or not promised or mute), f"st_start {st}, promised {promised}: {text}"
                    seen[got, st, len(way)] = seen.get((got, st, len(way)), 0) + 1
                    break
                loaded = num is not None and (loaded and not power or int(d.tables_ok.value)) and not difference(b.tables(), truth)
                power = rng.random() < 0.25
            b.set(cfg_mute=0)
            b.used()
            await b.tick(3)
            await b.reset()
            await b.until("run")
            assert int(d.st_start.value) == WARM, "a run has made the tables good"
            if sum(b.table_block(j)["state"] == rb.BAD for j in range(SZ.nt)) > 3:
                break
    d._log.info(f"starts {seen}, longest last start {longest:.0f} cycles")
    assert sum(n for (_, st, k), n in seen.items() if st == KEPT and k > 1) >= 4, seen


# ================================================================ known faults, for the second round
class Known(AssertionError):
    """What the two tests below are expected to find today. Nothing else raises it: any other failure in them is a new fault, and when the
    repair is there they are reported as failed because they pass. Then the mark goes."""


@cocotb.xfail(raises=Known, reason="point 19 of round two: a copy is not read back after it was written")
@counts
async def known_not_read_back(dut):
    """KNOWN FAULT. Six table planes are silent at a start, among them those with the copy of an orderly stop; on both planes of the pair that is
    left the last page is programmed without a failure and can never be read. The channel runs on tables from the factory marks. When the six
    answer again the old copy stays, because its block counts as bad, and after the next loss of power it is the newest one that can be read.
    After the repair the first start may refuse to run; contents that have changed must not be believed."""
    b, life = await prepare(dut, 45)
    life.end()
    await b.service()
    await rest(b)
    await b.stop()
    at = await where(b, int(dut.st_copy.value))
    await b.power_off()
    dut.pwr_n.value = 1
    await b.tick(2)
    q = next(j // 2 for j in range(SZ.nt) if j // 2 != at[0] // 2)
    for j in (2 * q, 2 * q + 1):
        await b.bk(KILL, SZ.page(SZ.t, SZ.d, j), 1)
    ran = []
    for mute in ((1 << SZ.nt) - 1 & ~(3 << 2 * q), 0):
        b.set(cfg_mute=mute)
        await (b.power_on() if mute else b.reset())
        assert await First(RisingEdge(dut.run), RisingEdge(dut.fatal), end := Timer(50 * LIMIT, "ns")) is not end, f"silent {mute:x}: no end"
        await b.tick()
        ran.append(int(dut.run.value))
        if ran[-1]:
            b.used(busy=True)
            await b.tick(3)
    assert ran[-1], "all planes answer, and there is a pair whose copies can be read"
    if await b.cycle() == KEPT:
        raise Known(f"contents of the stop believed after a run, {ran}, copies {await b.copies()}")


@cocotb.xfail(raises=Known, reason="point 20 of round two: a silent plane takes its partner along")
@counts
async def known_partner_lost(dut):
    """KNOWN FAULT. New device, one plane without tables does not answer. The sense for its pair is given up before a command has gone out, nobody
    asks its good partner again, and that one counts as silent as well: all its blocks are called bad. Capacity, no wrong data."""
    b = await Bench(dut, 75).start(power=False)
    j = b.rng.randrange(SZ.nt, SZ.np)
    b.set(cfg_mute=1 << j)
    await b.power_on()
    await b.until("run")
    assert int(dut.st_start.value) == NEWDEV
    bad = {p for p, (_, phy) in b.tables().items() if all(rb.unpack(x, rb.PHY)["state"] == rb.BAD for x in phy[:SZ.t])}
    if bad == {j, j ^ 1}:
        raise Known(f"planes {sorted(bad)} are given up, only plane {j} is silent")
    assert bad == {j}, f"planes {sorted(bad)} are given up, only plane {j} is silent"


# ================================================================ what is found is not ours
@counts
async def foreign(dut):
    """Tables of a device with other sizes: they are not used, and there is an event. The check sum: pages of two copies."""
    for change in (dict(pl_lg=SZ.pl_lg + 1), dict(blk_lg=SZ.blk_lg + 1), dict(lb_w=SZ.lb_w - 1), dict(spares=SZ.spares + 1), {}, None):
        b = await Bench(dut, 51).start(power=False)
        d = dut
        d.rst_n.value, d.pwr_n.value = 0, 1
        await b.tick(2)
        other = rb.Sizes(**{**dict(pl_lg=SZ.pl_lg, blk_lg=SZ.blk_lg, lb_w=SZ.lb_w, spares=SZ.spares), **(change or {})})
        cells = rb.cells_of(other, [b.rng.getrandbits(39) for _ in range(other.entries)], 77, 0)
        if change is None:                                  # every word can be read, but the first ones belong to others
            cells[:64] = rb.cells_of(other, [b.rng.getrandbits(39) for _ in range(other.entries)], 77, 0)[:64]
        for j in (2, 5):
            for pg in range(min(other.d + 1, 1 << SZ.blk_lg)):
                for k in range(32):
                    await b.bk(POKE, SZ.page(SZ.t, pg, j), cells[64 * pg + 2 * k] | cells[64 * pg + 2 * k + 1] << 576, k)
        d.rst_n.value = 1
        await b.until("run")
        if change:
            assert int(d.st_start.value) == FROM_MARKS and b.events() == [(FOREIGN, 0)] * 2 + [(REBUILT, 0)], change
            same(b.tables(), rb.new_tables(SZ, {p: set() for p in range(SZ.np)}), "other sizes")
        elif change is None:
            assert int(d.st_start.value) == FROM_MARKS and b.events() == [(OLDER, 0)] * 2 + [(REBUILT, 0)]     # one on each pair
        else:                                               # the same cells with our own sizes are a copy
            assert int(d.st_start.value) == LOST and int(d.st_copy.value) == 77
            assert b.events() == [(GIVEN_UP, 0)]


@counts
async def ram_lost(dut):
    """The always-on logic says that the tables are still there, but they are not: a cold start after all."""
    b, life = await prepare(dut, 61)
    life.end()
    for ram in (0, 1, 2, 0, 1, 2):
        t = await b.service()
        await b.until("st_copy", int(dut.st_copy.value) + 2)
        stop = b.rng.random() < 0.5
        if stop:
            await b.stop()
        b.events()
        await b.power_off()
        b.set(cfg_ram=ram, cfg_warm=1)
        await b.power_off(3)
        await b.power_on()
        await b.until("run")
        assert int(dut.st_start.value) == (KEPT if stop else LOST), ram
        same(b.tables(), t if stop else rb.blanked(SZ, t), f"RAM lost, contents {ram}")
        b.set(cfg_warm=0)


@counts
async def ram_lost_twice(dut):
    """As ram_lost, and resets come while the RAM is being filled again: just when the older tables of the copy are back in it, and at
    any other moment. The next start must not take them for the tables of the channel."""
    b, life = await prepare(dut, 62)
    life.end()
    for turn in range(12):
        t = await b.service()
        await b.until("st_copy", int(dut.st_copy.value) + 2)
        stop = turn % 4 == 3
        if stop:
            await b.stop()
        else:
            b.used()                                        # blocks move, nobody has to save that
        b.events()
        await b.power_off()
        b.set(cfg_ram=turn % 3, cfg_warm=1)
        await b.power_off(3)
        await b.power_on()
        if turn < 4:
            while difference(b.tables(), t):
                assert not int(dut.run.value), "the start was over before the copy was in the RAM"
                await b.tick(30)
        for _ in range(1 if turn < 4 else b.rng.randrange(1, 4)):
            await b.tick(b.rng.randrange(1, 60 if turn < 4 else 9000))
            await b.reset()
        await b.until("run")
        st = int(dut.st_start.value)
        assert st in ((KEPT, WARM) if stop else (LOST, WARM)), (turn, st)
        same(b.tables(), t if stop else rb.blanked(SZ, t), f"turn {turn}, start {st}")
        b.set(cfg_warm=0)


# ================================================================ copies beside the traffic
@counts
async def news_again(dut):
    """More news at any moment while the copies of the first ones are written: in the end all of it is saved."""
    b, life = await prepare(dut, 72)
    life.end()
    t0 = get_sim_time("ns")
    await b.service()
    await rest(b)
    span = int(get_sim_time("ns") - t0) - 6000                          # what the copies take
    for k in range(20):
        await b.service()
        await b.tick(1 + k * span // 19)
        t = await b.service()
        await rest(b)
        assert await b.cycle() == LOST
        same(b.tables(), rb.blanked(SZ, t), f"second news {k}/19 of the way through the copies")
        await rest(b)


@counts
async def lending(dut):
    """The write path does not lend a plane for a long time; a stop comes meanwhile."""
    b, life = await prepare(dut, 71, cfg_wr_pm=30, cfg_rd_pm=50, cfg_stall_pm=100)
    life.end()
    b.set(cfg_lend=0)
    t = await b.service()
    n = int(dut.n_erase.value)
    await b.tick(3 * LIMIT)
    assert int(dut.n_erase.value) == n and int(dut.st_copy.value) == 2 and b.events() == [] and int(dut.run.value)
    b.set(cfg_lend=1)
    await rest(b)
    num = int(dut.st_copy.value)
    assert num > 4
    assert await b.cycle() == LOST
    same(b.tables(), rb.blanked(SZ, t), "saved in the end")
    b.set(cfg_lend=0)
    await b.tick(500)
    t = b.tables()
    dut.stop_req.value = 1                                  # the wait ends first, then comes the stop
    assert await b.until("shst", 2) < LIMIT + 9000
    assert await b.cycle() == KEPT
    same(b.tables(), t, "kept")
    b.set(cfg_lend=1)
    for wait in (100, 1000, 2500, 4000):                    # a stop at some moment of a copy
        t = await b.service()
        await b.tick(wait)
        await b.stop()
        assert await b.cycle() == KEPT
        same(b.tables(), t, f"stop {wait} ns after news")


@counts
async def reset_beside_a_command(dut):
    """A reset while a command waits at the core dies, which do not see the reset: they take it after all."""
    b, life = await prepare(dut, 82, cfg_stall_pm=600)
    for op, last in ((RESET, 0), (SENSE, 0), (ERASE, 0), (PROG, 0), (PROG, 1)) * 3:
        live = op in (PROG, ERASE)                          # of a copy in service, else of a cold start
        for turn in range(41):                              # not every command has to wait
            await (life.service() if live else life.lose_power())
            if await b.waiting(op, last):
                break
            if not live:
                await life.started()
        assert turn < 40, f"no command {op} that has to wait"
        await life.reset()
        assert await life.started() == (WARM if live else LOST)
        await life.lose_power()
        await life.started()
    life.end()
    assert b.events() == []
    dut._log.info(f"starts {life.tally}")


@counts
async def reset_before_run(dut):
    """A reset during a cold start: the host still gets to know that the contents are gone."""
    b, life = await prepare(dut, 81)
    life.end()
    for st in (LOST, KEPT, FROM_MARKS):
        await b.service()
        await rest(b)
        if st == KEPT:
            await b.stop()
        await b.power_off()
        if st == FROM_MARKS:
            dut.pwr_n.value = 1
            await b.tick(2)
            for j in range(SZ.nt):
                await b.bk(KILL, SZ.page(SZ.t, SZ.d, j), 1)
        b.set(cfg_walk=5000)
        await b.power_on()
        await b.until("tables_ok")
        await b.tick(3)
        for _ in range(2):
            await b.reset()
            await b.tick(b.rng.randrange(500, 9000))
        await b.reset()
        await b.until("run")
        assert int(dut.st_start.value) == st
        await b.tick(3)
        b.set(cfg_walk=20)
        await b.reset()
        await b.until("run")
        assert int(dut.st_start.value) == WARM


@renews
async def renewed(dut):
    """The newest copy is never older than 2**AGE_LG cycles and what its writing takes, and each goes to another pair. In the product
    that is less than the 24 h for which data are promised at 85 C, also at the slowest clock, 250 MHz."""
    b, life = await prepare(dut, 91, cfg_wr_pm=20)
    await rest(b)
    last, gaps, pairs = get_sim_time("ns"), [], []
    for _ in range(6):
        await ValueChange(dut.st_copy)
        gaps.append(get_sim_time("ns") - last)
        last += gaps[-1]
        pairs.append((await where(b, int(dut.st_copy.value)))[0] // 2)
    assert max(gaps[1:]) < (1 << AGE_LG) + 8000 and min(gaps[1:]) > (1 << AGE_LG), gaps
    assert all(x != y for x, y in zip(pairs, pairs[1:])), pairs
    rtl = Path(__file__).resolve().parents[2] / "rtl/hbf"
    age = int(re.search(r"parameter int AGE_LG = (\d+)", (rtl / "hbf_boot.sv").read_text())[1])
    assert 2**age / 250e6 < 24 * 3600 and "AGE_LG" not in (rtl / "hbf_channel.sv").read_text(), age
    await life.lose_power()
    await life.started()
    assert life.tally[LOST] == 1 and life.told + b.events() == [(GIVEN_UP, 0)]
    life.end()
