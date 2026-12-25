"""hbf_log through the ADMIN commands Get Log Page and Reduced Capacity, the counters in the registers, and the interrupt.
Everything that goes in is in the trace; ref.Log says what has to come out."""
import cocotb
from cocotb.triggers import ClockCycles

from bench import EV, HEAT, PARAMS, SRC, Bench
from ref import Log, entry

US = PARAMS["US_NS"]                    # cycles of a microsecond at 1 ns
SLOW = 600                              # an event is in its log after so many cycles


class LogBench(Bench):
    async def start(self, cold=True, **kv):
        await super().start(cold, **kv)
        self.log = Log(self.pl, self.lb, self.bk)
        self.first = {}                                 # first event of a source that is not in the log any more
        self.t0, self.us0 = int(self.dut.cyc.value) - 3, 0
        self.levels = dict(run=1)
        self.log.n["start"] = 1
        await ClockCycles(self.clk, 80)
        await self.sync()
        self.lines["C"].clear()

    async def warm(self, **kv):
        """A reset that must not lose anything."""
        now = self.now(int(self.dut.cyc.value))
        await self.reset(**kv)
        self.t0, self.us0 = int(self.dut.cyc.value) - 3, now
        await ClockCycles(self.clk, 80)
        await self.sync()

    async def reg(self, off):
        c = self.reg_rd(3, off)
        await self.idle()
        self.cmds.remove(c)
        assert c.beats[0][:2] == (0, 0)
        return c.beats[0][2]

    async def write(self, off, v):
        c = self.reg_wr(3, off, v)
        await self.idle()
        self.cmds.remove(c)

    async def read_log(self, page, beats, first=0, port=0):
        """Get Log Page in one burst: a list of 32-bit words, or the status."""
        c = self.cmd(port, False, first << 16 | page << 8 | 4, 2, beats - 1)
        await self.idle(100_000)
        self.cmds.remove(c)
        return self.words(c)

    @staticmethod
    def words(c):
        if c.beats[0][0]:
            assert all(b == c.beats[0] for b in c.beats)
            return c.beats[0][0]
        return [b[2] >> 32 * i & 0xFFFFFFFF for b in c.beats for i in range(16)]

    async def map(self, kind):
        """Reduced Capacity of type 1 or 2: a set of blocks."""
        n = max(1, self.ref.blocks // 512)
        c = self.cmd(1, False, kind << 8 | 0x0A, 2, n - 1)
        await self.idle(100_000)
        self.cmds.remove(c)
        assert all(b[:2] == (0, 0) for b in c.beats)
        return {512 * i + j for i, b in enumerate(c.beats) for j in range(512) if b[2] >> j & 1}

    async def feed(self):
        """Hand everything that has gone in since the last time to the model; returns the causes that must have come."""
        await self.quiet(400_000)
        want = 0
        for x in self.lines["P"]:
            want |= self.log.page(int(x[0]), int(x[1]), int(x[2], 16))
        for x in self.lines["E"]:
            want |= self.log.event(int(x[0]), int(x[1]), int(x[2], 16))
        for x in self.lines["K"]:
            want |= self.log.link(int(x[0]), int(x[1], 16))
        for k in "PEK":
            self.lines[k].clear()
        got = 0
        for x in self.lines["C"]:
            got |= int(x[1], 16)
        self.lines["C"].clear()
        return want, got

    def now(self, cyc):
        return self.us0 + max(0, cyc - self.t0) // US

    def match(self, entries, slow=SLOW):
        """The entries of the error log, in the order of their numbers, are a merge of what the sources have sent."""
        for num, t, what in entries:
            for q in self.log.err.values():
                if q and q[0][1] == what and self.now(q[0][0] - 2) <= t <= self.now(q[0][0] + slow):
                    q.pop(0)
                    break
            else:
                raise AssertionError(f"entry {num} at {t}: {what}; next ones: {[q[0] for q in self.log.err.values() if q]}")

    async def errors(self):
        """The whole error log: entries in the order of their numbers, each one in its place."""
        w = await self.read_log(1, 16)
        if w == 3:
            return []
        out = []
        for i in range(64):
            e = entry(w[4 * i:4 * i + 4])
            if e:
                assert (e[0] - 1) % 64 == i, "wrong place"
                out.append(e)
        out.sort()
        assert [e[0] for e in out] == list(range(out[0][0], out[0][0] + len(out))), "numbers"
        assert len(out) == 64 or out[0][0] == 1
        assert out == sorted(out, key=lambda e: (e[1], e[0])), "times"
        assert await self.reg(0x380) == out[-1][0]
        return out

    def any_page(self):
        return self.rng.getrandbits(self.pl + self.lb + self.bk)

    def random_event(self):
        r = self.rng
        src = r.choice(list(SRC))
        kind = r.choice([k for k in EV if k not in ("READ", "LINK")])
        # the source is written into three bits of the physical block, so that the model can tell who has sent it
        self.event(src, kind, r.randrange(16), r.randrange(8), r.randrange(8), SRC[src] << 4 | r.randrange(16), self.any_page())

    def random_page(self, bad=0.5, ch=None):
        r = self.rng
        lost = r.random() < bad
        self.page(r.randrange(2) if ch is None else ch, self.any_page(), r.randrange(3, 8) if lost else r.randrange(5), r.randrange(8),
                  int(lost or r.random() < 0.2), int(r.random() < 0.1))

    def some(self, n, bad=0.5):
        for _ in range(n):
            what = self.rng.randrange(5)
            self.random_event() if what < 2 else self.random_page(bad) if what < 4 else self.link(self.rng.randrange(1, 12))


@cocotb.test()
async def errors_of_all_sources(dut):
    """The entries say what happened, when and in which order; kinds that are not wanted are left out."""
    b = LogBench(dut)
    await b.start()
    seen = 0
    for turn in range(14):
        b.pauses()
        b.log.kinds = b.rng.choice([0x6EE, 0x7FF, 0x7FF, b.rng.getrandbits(11)])
        b.log.max_lvl, b.log.thr = b.rng.choice([(3, 5), (0, 7), (7, 1), (b.rng.randrange(8), b.rng.randrange(8))])
        await b.write(0x378, b.log.kinds)
        await b.write(0x330, b.log.thr << 8 | b.log.max_lvl << 4)
        b.some(b.rng.randrange(1, 60))
        want, got = await b.feed()
        assert want == got, f"causes {got:x}, not {want:x}"
        out = [e for e in await b.errors() if e[0] > seen]
        assert len(out) == sum(map(len, b.log.err.values())), "entries are missing"
        b.match(out)
        seen = out[-1][0] if out else seen
    assert await b.reg(0x38C) == 0
    assert seen > 150


@cocotb.test()
async def link_log(dut):
    """Every event of the link is in its log, with the counters of the link."""
    b = LogBench(dut)
    await b.start()
    seen = 0
    for turn in range(8):
        b.link_counters()
        await ClockCycles(dut.clk, 12)                          # hbf_mgt gets one counter per cycle, over two registers
        n = b.rng.randrange(1, 9)
        for _ in range(n):
            b.link(b.rng.randrange(1, 12))
        await b.feed()
        w = await b.read_log(2, 8)
        out = sorted(w[4 * i:4 * i + 4] for i in range(32) if w[4 * i + 2] >> 31)
        new = [e for e in out if e[0] > seen]
        assert [e[0] for e in new] == list(range(seen + 1, seen + n + 1)) and len(out) == min(32, seen + n)
        for e, (cyc, code) in zip(new, b.log.lnk[seen:]):
            assert e[2] >> 16 == 1 << 15 | 8 << 11 | code << 7
            assert e[3] == (b.ref.link[3] & 0xFFFF) << 16 | b.ref.link[1] & 0xFFFF
            assert b.now(cyc) <= e[1] <= b.now(cyc + SLOW)
        for e in out:
            assert e == w[4 * ((e[0] - 1) % 32):][:4]
        seen += n
        assert await b.reg(0x384) == seen
    assert await b.reg(0x380) == 0, "not in the error log as LOGKIND stands"


@cocotb.test()
async def ring(dut):
    """More than 64 entries: the newest 64 stay, in their places, and any part of the log can be read."""
    b = LogBench(dut)
    await b.start()
    total = 0
    for n in (63, 1, 1, 64, 130, 7):
        for i in range(n):
            b.event("we", "PROG", 7, 0, 0, i & 15, b.any_page())
        await b.feed()
        total += n
        out = await b.errors()
        assert len(out) == min(64, total) and out[-1][0] == total
        q = b.log.err[0]
        assert [e[2] for e in out] == [x[1] for x in q[-len(out):]]
        whole = await b.read_log(1, 16)
        for _ in range(4):
            first = b.rng.randrange(16)
            n_ = b.rng.randrange(1, 17 - first)
            assert await b.read_log(1, n_, first) == whole[16 * first:16 * (first + n_)]


@cocotb.test()
async def all_at_once(dut):
    """Events of all sources in successive cycles, two lost pages in one cycle again and again: nothing is lost."""
    b = LogBench(dut)
    await b.start()
    await b.write(0x378, 0x7FF)
    b.log.kinds = 0x7FF
    b.set(p_ev=0, lk_gap=1, pe_both=1)
    for turn in range(12):
        b.set(run=1)
        for i in range(16):
            for s in SRC:
                b.event(s, "PROG", i & 15, 0, 0, SRC[s] << 4, i)
        for i in range(4):                              # at most 2 pages in 32 cycles; 8 events of the link one after the other
            for ch in (0, 1):
                b.page(ch, b.any_page(), 5, 0, 1)
        for i in range(8):
            b.link(1 + i)
        want, got = await b.feed()
        assert got == want
        n = 16 * len(SRC) + 8 + 8
        assert await b.reg(0x380) == n * (turn + 1)
        out = await b.errors()
        for s, q in b.log.err.items():                  # the older ones are not in the log any more
            mine = [e for e in out if (e[2][0] == 1 and s in (4, 5)) or (e[2][0] == 8 and s == 6) or (e[2][0] == 2 and e[2][4] >> 4 == s)]
            if s < 4 or s == 6:
                assert [e[2] for e in mine] == [x[1] for x in q[len(q) - len(mine):]]
            q.clear()
    assert await b.reg(0x38C) == 0


@cocotb.test()
async def lost_events(dut):
    """Sources without back-pressure that send faster than agreed: what does not fit is counted, nothing else suffers."""
    b = LogBench(dut)
    await b.start()
    await b.write(0x378, 0x7FF)
    b.set(p_ev=0, pe_gap=1, lk_gap=1)
    sent = 0
    for turn in range(10):
        n_p, n_l = b.rng.randrange(60), b.rng.randrange(60)
        for i in range(n_p):
            b.page(i & 1, b.any_page(), 7, 0, 1)
        for i in range(n_l):
            b.link(4)
        for i in range(5):
            b.event("he", "HEAT", 1)
        sent += n_p + n_l + 5
        await b.quiet()
        lost = await b.reg(0x38C)
        assert await b.reg(0x380) + lost == sent
        assert bool(lost) == bool(await b.reg(0x370) & 1)
        w = await b.read_log(0, 2)
        assert w[23] == lost
        n = b.log.n
        n["read"] += n_p
        n["lost"] += n_p
        assert w[9] == n["lost"] and w[4] == n["read"], "the counters count them all"
    assert lost > 50


@cocotb.test()
async def smart_log(dut):
    """Every word of the smart log against the model and the levels that go in."""
    b = LogBench(dut)
    await b.start()
    tot = [0, 0, 0]
    raw = [0, 0, 0]
    top = 50
    for turn in range(12):
        r = b.rng
        b.some(40)
        s = dict(en=0, fatal=r.randrange(2), light=r.randrange(2), severe=0, shutdown=r.randrange(2), ces=r.randrange(2), shst=r.randrange(3),
                 st_start=r.randrange(8), st_tj=r.getrandbits(8), st_share=r.getrandbits(16), st_retired=r.getrandbits(16),
                 st_bad=r.getrandbits(16), st_spare_min=r.randrange(8), st_pec_max=r.getrandbits(16), st_avg=r.getrandbits(32),
                 st_pec_sum=r.getrandbits(32), st_copy=r.getrandbits(32))
        for i in range(3):
            d = r.choice([0, 1, r.getrandbits(10), r.getrandbits(31)])
            tot[i], raw[i] = (tot[i] + d) & 0xFFFFFFFF, (raw[i] + d) & 0xFFFFFFFF
        if HEAT:                                        # hbf_therm finds these itself, below 80 C nothing happens
            s |= dict(light=0, shutdown=0, ces=0, st_tj=s["st_tj"] % 160, st_share=0xFFFF)
        b.set(**{k: v for k, v in s.items() if k not in ("en", *(["light", "severe", "shutdown"] if HEAT else []))}, st_units=raw[0], st_pages=raw[1], st_erases=raw[2])
        await ClockCycles(dut.clk, 20)
        await b.feed()
        b.set(pe_both=1)                                # two pages in one cycle, of the same kind or not
        for i in range(24):
            b.random_page(0.5, i & 1)
        await b.feed()
        b.set(pe_both=0)
        top = max(top, s["st_tj"])
        n = b.log.n
        before = int(dut.cyc.value)
        light = await b.read_log(0, 2)
        w = await b.read_log(0, 1) + await b.read_log(0, 1, 1)
        assert all(x == y for i, (x, y) in enumerate(zip(w, light)) if i not in (2, 25)), "two beats or one after the other"
        flags = 1 | s["fatal"] << 2 | s["light"] << 3 | s["shutdown"] << 5 | s["ces"] << 6 | s["shst"] << 8 | s["st_start"] << 10
        cyc = int(dut.cyc.value)
        want = {0: n["start"] << 16 | flags, 1: s["st_share"] << 16 | top << 8 | s["st_tj"], 3: 0, 4: n["read"], 5: 0, 6: n["corr"],
                7: n["many"], 8: n["retry"], 9: n["lost"], 10: n["erased"], 11: tot[0], 12: tot[1], 13: tot[2], 14: n["pfail"],
                15: n["efail"], 16: s["st_bad"] << 16 | s["st_retired"], 17: s["st_spare_min"] << 16 | s["st_pec_max"], 18: s["st_avg"],
                19: s["st_pec_sum"], 20: await b.reg(0x380), 21: await b.reg(0x384), 22: await b.reg(0x388), 23: 0, 24: s["st_copy"], 26: 0,
                27: n["link"] << 16 | n["train"], 28: 0, 29: 0, 30: 0, 31: 0}
        for i, v in want.items():
            assert w[i] == v, f"word {i}: {w[i]:x}, not {v:x}"
        assert b.now(before) - 1 <= w[2] <= b.now(cyc) + 1, "a reset may cost one microsecond"
        if turn % 4 == 3:                               # nothing is lost by a reset, the numbers of the write path start again
            raw = [0, 0, 0]
            seen = (await b.reg(0x380), await b.reg(0x384))
            await b.warm(st_units=0, st_pages=0, st_erases=0)
            n["start"] += 1
            assert (await b.reg(0x380), await b.reg(0x384)) == seen
    # a Secure Erase shows here, too
    b.set(er_hold=1, d_ad=100)
    b.cmd(0, True, 0x0403)
    await b.idle()
    w = await b.read_log(0, 2)
    assert w[28] >> 16 == 1 and w[28] & 0xFFFF
    # after the loss of power all starts at zero
    b.cmds = []
    await b.reset(cold=True, fatal=0, light=0, shutdown=0, ces=0, shst=0, st_start=0, st_tj=9)
    await ClockCycles(dut.clk, 100)
    w = await b.read_log(0, 2)
    assert w[0] == 1 << 16 | 1 and w[1] & 0xFFFF == 0x0909 and w[4:16] == [0] * 12 and w[20:24] == [0] * 4 and w[25:29] == [0] * 4
    assert w[2] < 5
    for page in (1, 2, 3):
        assert await b.read_log(page, 1) == 3


@cocotb.test()
async def seconds_of_heat(dut):
    """Time in light and severe throttling, in seconds."""
    b = LogBench(dut)
    await b.start()
    sec = US * PARAMS["S_US"]
    for lvl, word in (("light", 25), ("severe", 26)):
        b.set(**{lvl: 1})
        await ClockCycles(dut.clk, 3 * sec)
        b.set(**{lvl: 0})
        await ClockCycles(dut.clk, 2 * sec)
        w = await b.read_log(0, 2)
        assert w[word] == 3
    assert (await b.read_log(0, 2))[25] == 3


@cocotb.test()
async def blocks_to_be_written_anew(dut):
    """The map of Reduced Capacity type 1; type 2 forgets what it gives, CTRL all of it. It outlives resets, not the loss of power."""
    b = LogBench(dut)
    await b.start()
    for turn in range(12):
        b.some(b.rng.randrange(50))
        await b.feed()
        assert await b.map(1) == b.log.map
        what = b.rng.randrange(4)
        if what == 0:
            assert await b.map(2) == b.log.map
            b.log.map.clear()
        elif what == 1:
            await b.write(0x37C, 2)
            await ClockCycles(dut.clk, 200)
            b.log.map.clear()
        elif what == 2:
            await b.warm()
        assert await b.map(1) == b.log.map
    # marks that come while the map is read and forgotten turn up in it or afterwards, never in both or in none
    b.log.map.clear()
    await b.map(2)
    await b.feed()
    b.log.map.clear()
    for turn in range(30):
        pages = [b.any_page() for _ in range(12)]
        for p in pages:
            b.event("lv", "REFRESH", 5, 1, 0, 0, p)
        first = await b.map(2)
        await b.feed()
        second = await b.map(2)
        want = {b.log.block(p) for p in pages}
        assert first | second == want, (first, second, want)
        n = len(pages) - len(want)
        assert len(first & second) <= n
        b.log.map.clear()
    b.some(60)
    await b.feed()
    assert await b.map(1)
    await b.reset(cold=True)
    assert await b.map(1) == set()


@cocotb.test()
async def telemetry(dut):
    """Snapshots by hand and by the clock: every word, the ring of 16, the highest temperature since the last one."""
    b = LogBench(dut)
    await b.start()
    r = b.rng
    top = 50
    for turn in range(20):
        b.some(10)
        s = dict(light=r.randrange(2) * (not HEAT), ces=r.randrange(2) * (not HEAT), st_share=0xFFFF if HEAT else r.getrandbits(16), st_retired=r.getrandbits(16), st_bad=r.getrandbits(16),
                 st_spare_min=r.randrange(8))
        for i in range(3):
            tj = r.randrange(160) if HEAT else r.getrandbits(8)         # below light throttling
            b.set(st_tj=tj)
            await ClockCycles(dut.clk, 3)
            top = max(top, tj)
        b.set(**{k: v for k, v in s.items() if k != "light" or not HEAT})
        await b.feed()
        cyc = int(dut.cyc.value)
        await b.write(0x37C, 1)
        await ClockCycles(dut.clk, 100)
        await b.sync()
        assert [int(x[1], 16) for x in b.lines["C"]] == [1 << 14]
        b.lines["C"].clear()
        assert await b.reg(0x388) == turn + 1
        w = await b.read_log(3, 1, turn % 16)
        n = b.log.n
        want = [turn + 1, None, (1 | s["light"] << 3 | s["ces"] << 6) << 16, s["st_share"] << 16 | top << 8 | tj, n["read"],
                s["st_spare_min"] << 16, n["corr"], n["many"], n["retry"], n["lost"], 0, 0, 0, s["st_bad"] << 16 | s["st_retired"],
                await b.reg(0x380), 0]
        assert all(v is None or w[i] == v for i, v in enumerate(want)), (turn, [f"{x:x}" for x in w], want)
        assert b.now(cyc) <= w[1] <= b.now(int(dut.cyc.value))
        top = tj
    w = await b.read_log(3, 16)
    assert sorted(w[::16]) == list(range(5, 21))
    # wishes close together, between events of all sources: each is followed by a snapshot that begins after it, 8 cycles
    # before its cause
    b.set(p_ev=0)
    b.lines["C"].clear()
    b.lines["Y"].clear()
    for d in range(120):
        b.reg_wr(d & 3, 0x37C, 1)                               # over the link: 25 to 60 cycles
        await ClockCycles(dut.clk, 14 + d // 3)
        for s in SRC:
            for i in range(4):
                b.event(s, "PROG")                              # so that the log is busy when the wishes come
        b.sb(1, 0x37C, 1)
        await ClockCycles(dut.clk, 160)
    await b.quiet()
    asked = [int(x[0]) for x in b.lines["Y"]]
    done = [int(x[0]) for x in b.lines["C"] if int(x[1], 16) >> 14]
    assert len(asked) == 240 and all(any(t + 8 <= u < t + 60 for u in done) for t in asked)
    assert sum(any(u - 7 <= t < u for u in done) for t in asked) > 10, "no wish while a snapshot is taken"
    assert await b.reg(0x388) == 20 + len(done)


@cocotb.test()
async def snapshots_by_the_clock(dut):
    """Interval of VSTSZ in seconds, minutes, hours; 0 none. Hours only where the clock of the test runs fast."""
    b = LogBench(dut)
    await b.start()
    sec = US * PARAMS["S_US"]
    n = 0
    for unit, s in ((0, 1), (1, 60), (2, 3600)):
        if s * sec > 100_000:
            continue
        for value in (1, 2, 5) if 5 * s * sec <= 100_000 else (1, 2):
            await b.write(0x054, value << 18 | unit << 16)
            await ClockCycles(dut.clk, 2 * value * s * sec + 100)
            await b.sync()
            b.lines["C"].clear()
            await ClockCycles(dut.clk, 3 * value * s * sec)
            await b.sync()
            t = [int(x[0]) for x in b.lines["C"] if int(x[1], 16) == 1 << 14]
            assert len(t) == 3 and all(abs(y - x - value * s * sec) < 50 for x, y in zip(t, t[1:])), (unit, value, t)
            n += 1
    await b.write(0x054, 0 << 18 | 0 << 16)
    await ClockCycles(dut.clk, 100)
    k = await b.reg(0x388)
    await ClockCycles(dut.clk, 5 * sec)
    assert await b.reg(0x388) == k and n >= 2


@cocotb.test()
async def interrupt(dut):
    """Every cause sets its bit and only that one; IMASK, clearing with 1, and causes that come while they are cleared."""
    b = LogBench(dut)
    await b.start()
    await b.write(0x370, 0x7FFF)
    pages = lambda n: [b.page(i & 1, 5, 7, 0, 1) for i in range(n)]
    cause = {
        1: (lambda: b.page(0, 3, 6, 0, 1), 1 << 1 | 1 << 4), 2: (lambda: b.event("we", "PROG", 7), 1 << 2),
        3: (lambda: b.event("lv", "ERASE", 2), 1 << 3), 4: (lambda: b.event("lv", "REFRESH", 5, 1), 1 << 4),
        5: (lambda: b.event("lv", "RETIRE", 8, 1), 1 << 5), 6: (lambda: b.event("lv", "SPARE"), 1 << 6),
        7: (lambda: b.event("he", "HEAT", 1), 1 << 7), 8: (lambda: b.link(2), 1 << 8), 9: (lambda: b.event("be", "TABLE", 1), 1 << 9),
        10: (lambda: b.event("lv", "JOB", 0), 1 << 10), 11: (lambda: b.set(run=1), 1 << 11), 12: (lambda: b.set(shst=2), 1 << 12),
        13: (lambda: b.set(fatal=1), 1 << 13), 14: (lambda: b.reg_wr(0, 0x37C, 1), 1 << 14)}
    for bit, (act, want) in cause.items():
        b.set(run=int(bit != 11), shst=0, fatal=0)
        await ClockCycles(dut.clk, 10)
        await b.write(0x370, 0x7FFF)
        await b.write(0x374, 0)
        act()
        await b.quiet()
        assert await b.reg(0x370) == want, f"cause {bit}"
        assert int(dut.irq.value) == 0
        await b.write(0x374, 0x7FFF & ~want)
        assert int(dut.irq.value) == 0
        await b.write(0x374, 1 << bit)
        assert int(dut.irq.value) == 1
        await b.write(0x370, 0x7FFF & ~want)            # clearing others changes nothing
        assert await b.reg(0x370) == want and int(dut.irq.value) == 1
        await b.write(0x370, want)
        assert await b.reg(0x370) == 0 and int(dut.irq.value) == 0
    b.set(p_ev=0, pe_gap=1)
    pages(40)
    await b.quiet()
    assert await b.reg(0x370) == 1 | 1 << 1 | 1 << 4
    # events and clears without order: what stands in the end is what has come since the last clear, and in its cycle
    b.set(pe_gap=32, run=1, shst=0, fatal=0)
    same = last = 0
    for turn in range(240):
        b.lines["C"].clear()
        b.lines["I"].clear()
        await b.write(0x370, 0x7FFF)
        if turn & 1:                                    # one of each; they meet if the event comes 3 cycles later
            b.sb(1, 0x370, 1 << 2)
            await ClockCycles(dut.clk, b.rng.randrange(8))
            b.event("we", "PROG")
        for i in range(0 if turn & 1 else 12):
            what = b.rng.randrange(4)
            if what < 2:
                b.sb(1, 0x370, b.rng.choice([0x7FFF, 1 << 2, 1 << 8 | 1 << 2]))
            elif what == 2:
                b.event("we", "PROG")
                b.event("we", "PROG")
            else:
                b.link(1)
                b.link(1)
        await b.quiet()
        model = 0
        log = sorted([(int(x[0]), 0, int(x[1], 16)) for x in b.lines["I"]] + [(int(x[0]), 1, int(x[1], 16)) for x in b.lines["C"]])
        for t, setting, bits in log:
            model = model | bits if setting else model & ~bits
        times = [t for t, k, _ in log]
        same += len(times) - len(set(times))
        last += log[-1][0] == log[-2][0]
        assert await b.reg(0x370) == model
    assert same > 3 and last > 3, "no clear in the cycle of a cause"


@cocotb.test()
async def read_while_it_is_written(dut):
    """Logs are read over and over while events pour in: every entry is a whole one, 64 bytes are of one moment."""
    b = LogBench(dut)
    await b.start()
    await b.write(0x378, 0x7FF)
    b.set(p_ev=100)
    for turn in range(10):
        for i in range(200):
            b.event("we", "PROG", i & 15, i >> 4 & 7, 0, turn, turn << 12 | i)
        got = []
        while int(dut.n_ev.value) or b.push_q:
            assert len(got) < 2_000, "events are not taken"
            c = [b.cmd(p, False, 1 << 8 | 4, 2, 15) for p in (0, 1)] + [b.cmd(2, False, 4, 2, 1)]
            for _ in range(500):
                await ClockCycles(dut.clk, 20)
                await b.sync()
                if all(x.done for x in c):
                    break
            else:
                raise AssertionError("logs are not answered")
            got += c[:2]
            smart = b.words(c[2])
            assert smart[14] >= turn * 200
        await b.quiet()
        for c in got:
            for st, info, data in c.beats:
                if st:
                    continue
                es = [entry([data >> 128 * i + 32 * j & 0xFFFFFFFF for j in range(4)]) for i in range(4)]
                es = [e for e in es if e]
                for num, t, (kind, code, info, lvl, phys, page) in es:
                    i = (num - 1) % 200
                    assert (kind, code, info, phys, page) == (2, i & 15, i >> 4 & 7, (num - 1) // 200, (num - 1) // 200 << 12 | i), num
                # one moment: a place further on in the four is one entry newer, or a whole round older
                assert all((y[0] - x[0]) in (1, -63) for x, y in zip(es, es[1:]))
        b.cmds = []
        b.lines["E"].clear()


@cocotb.test()
async def reset_at_any_time(dut):
    """Warm resets in the middle of the work: no number without its entry, no entry that nobody has sent, nothing old is lost."""
    b = LogBench(dut)
    await b.start()
    await b.write(0x378, 0x7FF)
    sent, before, cut = set(), [], 0
    for turn in range(150):
        b.set(p_ev=b.rng.choice([0, 100, 230]))
        for i in range(10):
            page = turn << 8 | i
            v = b.event("we", "PROG", i, 1, 2, 3, page)
            sent.add((2, i, 1, 2, 3, page))
            if i < 3:
                b.link(i + 1)
                sent.add((8, i + 1, 0, 0, 0, 0))
                b.reg_wr(0, 0x37C, 1)
        await ClockCycles(dut.clk, b.rng.randrange(20, 160))
        await b.reset()
        b.cmds = []
        await b.write(0x378, 0x7FF)
        out = await b.errors()
        assert all(e[2] in sent for e in out), "nobody has sent this"
        assert [e for e in before if e[0] >= (out[0][0] if out else 0)] == [e for e in out if before and e[0] <= before[-1][0]]
        before = out
        n = await b.reg(0x388)
        if n:
            w = await b.read_log(3, 16)
            nums = sorted(x for x in w[::16] if x)
            assert all((x - 1) % 16 == i for i, x in enumerate(w[::16]) if x)
            # one that was cut short has a number above NSNAP and stands in the place of the oldest one
            assert nums in (list(range(max(1, n - 15), n + 1)), list(range(max(1, n - 14), n + 2)))
            cut += nums[-1] > n
        n = await b.reg(0x384)
        if n:
            w = await b.read_log(2, 8)
            assert sorted(x for x, t in zip(w[::4], w[2::4]) if t >> 31) == list(range(max(1, n - 31), n + 1))
    assert before[-1][0] > 300 and cut


@cocotb.test()
async def wrap(dut):
    """Time beyond 32 bits, and the number of the entries turns round after 2**32 - 1."""
    b = LogBench(dut)
    await b.start()
    b.set(far_us=(5 << 32) - 1, far_n=0xFFFFFFFD, far=1)
    await ClockCycles(dut.clk, 2)
    b.set(far=0)
    nums, times, cycs = [], [], []
    for i in range(6):
        cycs.append(int(dut.cyc.value))
        b.event("we", "PROG", i)
        await b.quiet()
        await ClockCycles(dut.clk, 500)
        n = await b.reg(0x380)
        w = (await b.read_log(1, 16))[4 * ((n - 1) % 64):][:4]
        assert w[0] == n and w[2] >> 23 & 15 == i
        nums.append(n)
        times.append(w[1] | (w[2] & 0xFFFF) << 32)
    assert nums == [0xFFFFFFFE, 0xFFFFFFFF, 0, 1, 2, 3]
    assert times[0] in ((5 << 32) - 1, 5 << 32) and abs(times[-1] - times[0] - (cycs[-1] - cycs[0]) / US) <= 1 and times == sorted(times)


@cocotb.test()
async def slower_clocks(dut):
    """At 2 and 4 ns per cycle a microsecond has 500 and 250 cycles."""
    b = LogBench(dut)
    await b.start()
    for ssg, cycles in ((4, 1000), (2, 500), (1, 250)):
        await b.write(0x00C, 0x0D000040 | ssg << 16)
        for _ in range(2):
            t = await b.reg(0x390)
            c0 = int(dut.cyc.value)
            await ClockCycles(dut.clk, 20_000)
            d = await b.reg(0x390) - t
            assert abs(d - (int(dut.cyc.value) - c0) / cycles * 1000 / US) <= 1.1, (ssg, d)


@cocotb.test(skip=not HEAT)
async def heat_by_itself(dut):
    """The real hbf_therm in hbf_mgt: the temperature wanders over the default thresholds (80, 84, 100 C) while the settings of the controller
    change. STAT and TMON follow it, every new state is in the log, and shutdown at 105 C stays until the next reset."""
    b = LogBench(dut)
    await b.start()
    r, state, changes, ces = b.rng, 0, 0, 0
    look = lambda: (b.sb(0, 0x350), b.sb(0, 0x018))             # the sideband works in every state
    for turn in range(150):
        if turn % 10 == 0:
            b.sb(1, 0x340, r.getrandbits(16) << 8 | 210)
            b.sb(1, 0x344, r.choice([0, 64, 100, 1000]))
            b.sb(1, 0x348, r.getrandbits(16) << 16 | r.choice([1, 21, 300]))
            await b.idle()
        tj = r.randrange(155, 206)                              # 0.5 C a step
        b.set(st_tj=tj)
        await ClockCycles(dut.clk, r.choice([12, 100, 100, 4000]))
        was = state
        for _ in range(3):
            state = 2 if tj >= 200 else (int(tj >= 168), int(tj > 160), 2 if tj >= 168 else 1)[state]
        changes += state != was
        ces |= state == 2
        stat, tmon = look()
        await b.idle()
        assert (stat["data"] >> 3 & 7, tmon["data"] & 3) == (state, (state == 1) << 1 | ces), (turn, tj, state)
    b.set(st_tj=215)
    await ClockCycles(dut.clk, 20)
    b.set(st_tj=50)
    await ClockCycles(dut.clk, 20)
    stat, _ = look()
    await b.idle()
    assert stat["data"] >> 3 & 7 == 6
    await b.warm()
    stat, tmon = look()
    await b.idle()
    assert (stat["data"] >> 3 & 7, tmon["data"] & 3) == (0, 1)
    n = await b.reg(0x380)
    assert changes > 30 and changes < n < 3 * changes, (n, changes)
