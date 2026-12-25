"""Everything at the same time: flash and ADMIN commands of all kinds on four ports, the sideband, events of all sources, jobs, and
now and then a lost link, a reset, EN, heat. Every port and the sideband have a register of their own to write, so that what is read can be
judged: the value of a write that was under way, or of the last one before it."""
from collections import Counter

import cocotb
from cocotb.triggers import ClockCycles

from ref import ADM
from test_cmd import pairs
from test_log import LogBench
from test_route import enable, flash, other

MINE = {0: 0x3F8, 1: 0x348, 2: 0x394, 3: 0x344}         # register of each port
MASK = {0x344: 0xFFFFFF}
SIDE = 0x340                                            # of the sideband
HOST = 0x0D040080                                       # BUCC: the host levels the wear, zone remapping is allowed
FREE = {0x000: 3, 0x01C: 12, 0x050: 2, 0x300: 12, 0x304: 11, 0x2F0: 12}      # nobody writes these
RESET = {0x3F8: 0, 0x348: 0x08000015, 0x394: 0, 0x344: 100_000, 0x340: 0x1010D2}


class Everything(LogBench):
    async def start(self, cold=True, **kv):
        await super().start(cold, **kv)
        self.writes = {p: [(0, 0, {RESET[o]})] for p, o in MINE.items()}      # (pushed, done, values it may have left)
        self.side_value = RESET[SIDE]
        self.jobs = []
        self.seen = Counter()

    def cycle(self):
        return int(self.dut.cyc.value)

    def one(self):
        """One random command on one random port."""
        r = self.rng
        p, what = r.randrange(4), r.random()
        t = self.cycle()
        if what < 0.45:
            c = flash(self)
        elif what < 0.6:
            c = other(self, regs=FREE)
        elif what < 0.72:
            v = r.getrandbits(32) & MASK.get(MINE[p], 0xFFFFFFFF)
            c = self.reg_wr(p, MINE[p], v) if r.random() < 0.7 else self.cmd(p, True, MINE[p] << 8 | 1, data=v)
            c.own = True
        elif what < 0.84:
            c = self.reg_rd(p, MINE[p]) if r.random() < 0.7 else self.cmd(p, False, MINE[p] << 8 | 2)
            c.own = True
        elif what < 0.88:
            zones = r.randrange(1, 1 << self.ref.zones)
            c = self.cmd(p, True, 0x0603, cid=r.choice([3, ADM]), data=zones)
            c.job = Counter({(1, zones): 1})
        elif what < 0.92:
            ids = r.sample(range(self.ref.zones), 4)
            use = [(ids[0], ids[1]), (ids[2], ids[3])][:r.randrange(1, 3)]
            c = self.cmd(p, True, 0x08, cid=r.choice([3, ADM]), data=pairs(*use))
            c.job = Counter((0, a, b) for a, b in use)
        elif what < 0.96:
            c = self.cmd(p, False, r.choice([0x0104, 0x0004, 0x0204, 0x0304]), 2, 0)
            c.log = True
        else:
            b = r.randrange(self.ref.blocks)
            c = self.reg_rd(p, 0x10000 + 8 * b, 2) if r.random() < 0.5 else self.reg_rd(p, 0x400 + 4 * r.randrange(self.ref.zones))
        c.pushed = t
        return c

    def one_side(self):
        if self.rng.random() < 0.5:
            v = self.rng.getrandbits(24)
            self.sb(1, SIDE, v)["pushed"] = self.cycle()
        else:
            self.sb(0, SIDE)["pushed"] = self.cycle()

    def judge(self, off_ok, lost=False):
        """All answered commands against what they may have seen. lost: those without an answer are gone, they may have been done."""
        mine = {p: [] for p in MINE}
        plain = []
        for c in self.cmds:
            kind = "flash" if c.flash else next((k for k in ("own", "job", "log") if hasattr(c, k)), "other")
            self.seen[kind if c.done else kind + " cut off"] += 1
            if c.flash:
                continue
            if getattr(c, "own", False):
                mine[c.port].append(c)
            elif getattr(c, "job", None):
                self.jobs.append(c)
            elif getattr(c, "log", False):
                assert lost and not c.done or c.beats[0][:2] in ((0, 0), (3, 0)), c
            elif c.done:
                plain.append(c)
            else:
                assert lost, c
        self.check_flash([c for c in self.cmds if c.done], off_ok)
        self.seen["flash refused"] += sum(c.refused for c in self.cmds if c.flash and c.done)
        self.check(plain)
        for p, cs in mine.items():
            w = self.writes[p]
            for c in cs:
                if c.wr:
                    assert lost and not c.done or c.beats == [(0, 0, 0)], c
                    w.append((c.pushed, c.done, {c.data}))
            for c in cs:
                if c.wr or not c.done:
                    continue
                can, over = set(), False
                for pushed, done, values in reversed(w):
                    if pushed < c.done and not over:
                        can |= values
                        over = done is not None and done < c.pushed
                assert c.beats[0][:2] == (0, 0) and c.beats[0][2] in can, f"{c}: {c.beats[0][2]:x} not in {[hex(x) for x in can]}"
            # what the register may hold now
            last = set()
            for pushed, done, values in reversed(w):
                last |= values
                if done is not None:
                    break
            self.writes[p] = [(0, 0, last)]
        for a in self.sided:
            assert not a["err"]
            if a["wr"]:
                self.side_value = a["value"]
            else:
                assert a["data"] == self.side_value
        self.sided = []
        self.cmds = []

    def judge_jobs(self):
        """A job is done if and only if its command says so."""
        did, sure, maybe = Counter(), Counter(), Counter()
        for x in self.lines["J"]:
            did[(1, int(x[4], 16)) if x[1] == "1" else (int(x[1]), int(x[2]), int(x[3]))] += 1
        for c in self.jobs:
            if not c.done:
                maybe += c.job
            elif c.beats[0][:2] == (0, 0):
                sure += c.job
                self.seen["jobs done"] += 1
                ends = Counter((0, int(x[2]), int(x[3])) for x in self.lines["D"] if int(x[0]) < c.done and x[1] == "0")
                assert not Counter({k: n for k, n in c.job.items() if k[0] == 0}) - ends, f"{c}: answered before its end"
            else:
                assert c.beats[0][:2] in ((3, 0), (4, 6), (6, 6), (4, 2), (4, 3)), c
                if c.beats[0][:2] == (4, 3):            # flush or run = 0 in the middle of it
                    maybe += c.job
        assert not sure - did, f"not done: {sure - did}"
        assert not did - sure - maybe, f"nobody wanted it: {did - sure - maybe}"
        self.jobs = []
        self.lines["J"].clear()
        self.lines["D"].clear()


@cocotb.test()
async def everything(dut):
    b = Everything(dut)
    await b.start()
    from test_regs import hardware
    hardware(b)
    await enable(b, 1, HOST)
    await b.idle()
    b.sided = []
    count = Counter()
    for turn in range(70):
        await ClockCycles(dut.clk, 40)                      # nothing is under way in the wires that n_way makes longer
        b.set(n_way=b.rng.choice([0, 0, 5, 15]))
        b.pauses(200)
        b.set(f_lat=b.rng.choice([0, 40, 400]), d_ad=b.rng.choice([5, 200]), d_rest=b.rng.choice([0, 20, 200]))
        what = b.rng.choice(["none", "none", "flush", "reset", "severe", "enable", "stop"])
        count[what] += 1
        off_ok = set()
        n = b.rng.randrange(20, 160)
        for i in range(n):
            b.one()
            if b.rng.random() < 0.2:
                b.one_side()
            if b.rng.random() < 0.3:
                b.some(1)
            if b.rng.random() < 0.1:
                await ClockCycles(dut.clk, b.rng.randrange(40))
        lost = False
        if what in ("flush", "reset"):
            await ClockCycles(dut.clk, b.rng.randrange(600))
            lost = True
            while b.push_q:                                 # everything is on its way to the ports, at least
                await ClockCycles(dut.clk, 20)
            await ClockCycles(dut.clk, 4)
        if what == "flush":
            b.set(flush=1, lost=1)
            await ClockCycles(dut.clk, 1)
            await b.sync()
            b.open.clear()
            b.burst = [None] * 4
            b.set(flush=0)
            await ClockCycles(dut.clk, 2)
            await b.until(lambda: not int(dut.flushing.value) and not b.job_runs(), "end of the flush")
            b.set(lost=0)
        elif what == "severe":
            b.set(severe=1)
            await ClockCycles(dut.clk, b.rng.randrange(1500))
            b.set(severe=0)
            off_ok = {(9, 9, 1)}
        elif what == "enable":
            for v in (0, 1, 0, 1):
                b.sb(1, 0x00C, HOST | v)
                await ClockCycles(dut.clk, b.rng.randrange(200))
            off_ok = {(2, 0xD, 1)}
        elif what == "stop":                                # tables away: only what the block management does is refused
            await ClockCycles(dut.clk, b.rng.randrange(300))
        if what == "reset":
            await b.sync()
            b.log_events()
            b.judge(off_ok, True)
            await b.reset()
            b.judge_jobs()
            b.ref.reset()
            hardware(b)
            b.writes = {p: [(0, 0, {RESET[o]})] for p, o in MINE.items()}
            b.side_value = RESET[0x340]
            b.log.n["start"] += 1
            await enable(b, 1, HOST)
            await b.idle()
            b.sided = []
            continue
        await b.quiet(400_000)
        await b.until(lambda: not b.job_runs(), "end of the jobs")
        await b.sync()
        b.sided = [a for a in b.sided if a["off"] != 0x00C]
        b.judge(off_ok, lost)
        b.judge_jobs()
        b.log_events()
    # all events have been counted, whatever has happened
    await b.quiet(400_000)
    b.log_events()
    w = await b.read_log(0, 2)
    n = b.log.n
    drop = await b.reg(0x38C)
    assert w[0] >> 16 == n["start"] and w[5] == 0
    # what comes in the last two cycles before a reset is not counted
    for have, name in zip(w[4:5] + w[6:11], ("read", "corr", "many", "retry", "lost", "erased")):
        assert n[name] - count["reset"] <= have <= n[name], (name, have, n[name])
    assert drop == 0 and count["reset"] > 3 and count["flush"] > 3
    dut._log.info(f"{dict(count)}, commands {dict(b.seen)}")
    assert min(b.seen[k] for k in ("flash", "own", "job", "jobs done", "log", "other", "flash refused", "flash cut off")) > 10


def log_events(self):
    for x in self.lines["P"]:
        self.log.page(int(x[0]), int(x[1]), int(x[2], 16))
    self.lines["P"].clear()


Everything.log_events = log_events
