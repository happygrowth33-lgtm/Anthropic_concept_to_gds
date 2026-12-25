"""Resets of the HBF base die in all orders: hbf_rst and hbf_aon with the reset roots of three channels (tb_rst.sv, which holds
the rules). Numbers of registers and sections are those of OCP HBF v0.7.0; the T_* are the small ones of the bench.
"""
import itertools
import os
import random

import cocotb
from cocotb.triggers import Timer

T_ANSWER, T_DRAIN, FILTER = 60, 800, 21
PWR, VOLT_OK, KEPT, CAUSE = 0x018, 0x240, 0x254, 0x25C
LCLK = int(os.environ.get("LCLK", 1000))                    # MHz, see run.py


class Bench:
    def __init__(self, dut):
        self.dut, self.rng = dut, random.Random(cocotb.RANDOM_SEED)
        par = dict(p.split("=") for p in os.environ["DIE_PARAMS"].split(",") if p)
        self.n = int(par.get("NCH", 3))
        self.all = range(self.n)
        self.level = {}

    def field(self, name, c):
        h = getattr(self.dut, name)
        w = len(h) // self.n
        return int(h.value) >> w * c & (1 << w) - 1

    def one(self, name):
        return int(getattr(self.dut, name).value)

    def bit(self, name, c, v):
        old = self.level.get(name, 0)
        self.level[name] = old & ~(1 << c) | v << c
        getattr(self.dut, name).value = self.level[name]

    async def cycles(self, n):
        """Cycles of the reference clock, at no fixed distance from its edges."""
        await Timer(max(1, round(n * 2 * self.half) + self.rng.randrange(-self.half // 2, self.half // 2)), "ps")

    async def until(self, what, limit, why):
        for _ in range(limit // 4 + 1):
            if what():
                return
            await self.cycles(4)
        raise AssertionError(f"not within {limit} cycles: {why}")

    async def begin(self):
        d = self.dut
        for name in "por_n resetsb_n vdd_ok stop stop_mb go kind busy good hot too_hot wr_go wr_we wr_addr wr_data".split():
            getattr(d, name).value = 0
        d.resetbd_n.value = 1
        self.half = 2500 if LCLK < 1000 else self.rng.choice([2500, 3000, 5000])        # the slower lclk, the harder is a fast one
        d.ref_half.value = self.half
        low, high = (430, 700) if LCLK == 1000 else (490_000 // LCLK, 510_000 // LCLK)
        d.l_half.value = sum(self.rng.randrange(low, high) << 16 * c for c in self.all)
        self.turn = 128 * high / self.half                  # reference cycles in which the registers of a channel pass on one request
        for c in self.all:
            self.bit("good", c, 1)
        await self.cycles(20)
        d.por_n.value = 1
        await self.cycles(10)
        d.resetsb_n.value = 1
        await self.cycles(120)
        await self.power_up()

    async def reg(self, addr, data=None):
        d = self.dut
        d.wr_addr.value, d.wr_data.value, d.wr_we.value = addr, data or 0, int(data is not None)
        await self.cycles(1)
        self.level["wr_go"] = self.level.get("wr_go", 0) ^ 1
        d.wr_go.value = self.level["wr_go"]
        await self.cycles(3)
        await self.until(lambda: not self.one("wr_busy"), 100, "register access")
        return self.one("wr_q")

    async def pin(self, name, n):
        getattr(self.dut, name).value = 0
        await self.cycles(n)
        getattr(self.dut, name).value = 1

    async def power_up(self):
        """What the host does when the supplies are there: its word, then RESETBD_n."""
        self.dut.vdd_ok.value = 1
        await self.cycles(6)
        await self.reg(VOLT_OK, 1)
        await self.pin("resetbd_n", 60)
        await self.settle()

    async def settle(self, limit=3 * (T_ANSWER + T_DRAIN) + 2000):
        """Until everything that was asked for is over and the channels run."""
        await self.cycles(30)
        def over():
            return all(self.field("calm", c) for c in self.all) and int(self.dut.owed.value) == 0
        for _ in range(50):
            await self.until(over, limit, lambda_text(self))
            await self.cycles(T_ANSWER + 40)            # nothing more may come
            if over():
                break
        else:
            raise AssertionError("no end of resets")
        assert self.one("ready"), "READY"
        self.rules()

    def rules(self):
        for c in self.all:
            assert self.field("wrong", c) == 0, f"channel {c}: rules broken"

    def ask(self, c, kind):
        """BUCR; the answer to the software is OKAY."""
        self.dut.kind.value = kind
        self.bit("go", c, self.level.get("go", 0) >> c & 1 ^ 1)

    def resets(self, c):
        v = self.field("n_rst", c)
        return [v >> 16 * p & 0xFFFF for p in range(3)]             # adapter, link, channel


def lambda_text(b):
    class Text:
        def __format__(self, spec):
            return ("a part was never reset though it was promised: " if int(b.dut.owed.value) else "calm: ") + ", ".join(
                f"channel {c} owed {b.field('owed', c):03b} calm {b.field('calm', c)}" for c in b.all)
    return Text()


@cocotb.test()
async def test_rst_types(dut):
    """Every type resets what its table in hbf_rst says, in one channel only, and READY stays."""
    b = Bench(dut)
    await b.begin()
    for c, kind, stuck in itertools.product(b.all, range(3), (0, 1)):
        before = [b.resets(i) for i in b.all]
        colds = b.field("colds", c)
        b.bit("busy", c, stuck)
        b.ask(c, kind)
        for _ in range(60):
            await b.cycles(5)
            assert b.one("ready"), "READY falls when one channel is reset"
        await b.settle()
        b.bit("busy", c, 0)
        after = [b.resets(i) for i in b.all]
        want = [1, kind >= 1, kind == 2 or (kind == 1 and stuck)]
        for i in b.all:
            assert [y - x for x, y in zip(before[i], after[i])] == [w * (i == c) for w in want], (
                f"BUCR {kind} in channel {c}, commands stuck {stuck}: channel {i} {before[i]} -> {after[i]}")
        cause = b.field("cause", c)
        assert cause == (7 if kind == 1 and stuck else 4 + kind), f"cause {cause}"
        assert b.field("colds", c) == colds, "the tables were good and are not believed"


@cocotb.test()
async def test_rst_pairs(dut):
    """A second and a third request at any distance: none of the promises is broken, and nothing more is reset than was asked for. As long as
    the answer time of the first one lasts, one reset serves them all."""
    b = Bench(dut)
    await b.begin()
    for first, second in itertools.product(range(3), repeat=2):
        for part in (0.05, 0.4, 0.9, 1.0, 1.1, 1.6, 2.4):
            c = b.rng.choice(b.all)
            before = b.resets(c)
            b.ask(c, first)
            after = max(1, part * T_ANSWER + b.rng.randrange(-4, 5))
            await b.cycles(after)
            b.ask(c, second)
            kinds = [first, second]
            if b.rng.random() < 0.3:
                more = b.rng.randrange(1, T_ANSWER)
                await b.cycles(more)
                kinds.append(b.rng.randrange(3))
                b.ask(c, kinds[-1])
                after += more
            await b.settle()
            new = [y - x for x, y in zip(before, b.resets(c))]
            for p, name in enumerate(("adapter", "link", "channel")):
                asked = sum(k >= p for k in kinds)
                most = min(asked, 1) if max(after, (len(kinds) - 1) * b.turn) + 8 < T_ANSWER else asked
                assert (new[p] >= 1) == (asked >= 1) and new[p] <= most, (
                    f"BUCR {kinds}, the last {after:.0f} cycles after the first: {name} reset {new[p]} times")


@cocotb.test()
async def test_rst_tables(dut):
    """The tables in the RAMs are believed after every reset, and never when the supplies were in doubt, however short."""
    b = Bench(dut)
    await b.begin()
    assert all(b.field("colds", c) == b.field("starts", c) for c in b.all), "after power-up the RAMs hold nothing"

    async def start(cold, why):
        n, k = [b.field("starts", c) for c in b.all], [b.field("colds", c) for c in b.all]
        await b.power_up()
        for c in b.all:
            assert b.field("starts", c) > n[c], f"{why}: channel {c} has not started again"
            assert (b.field("colds", c) > k[c]) == cold, f"{why}: channel {c} cold {not cold}, want {cold}"
        assert await b.reg(KEPT) == (1 << b.n) - 1
    await start(False, "RESETBD_n")
    await b.pin("resetsb_n", 60)
    await b.cycles(150)
    await start(False, "RESETSB_n")
    for _ in range(12):
        await b.reg(VOLT_OK, 0)                             # the detector says nothing: there may be none
        await b.cycles(b.rng.randrange(1, 60))
        assert await b.reg(KEPT) == 0, "tables count as good after the host has taken its word back"
        await start(True, "word taken back")
    for n in [0.26, 0.3, 0.5, 1, 1.5, 2, 3, 20, 100]:
        dut.vdd_ok.value = 0
        await b.cycles(n)
        dut.vdd_ok.value = 1
        await b.cycles(b.rng.randrange(4, 60))
        assert await b.reg(KEPT) == 0, f"tables count as good after a dip of {n} cycles"
        assert await b.reg(VOLT_OK) == 0, "the word of the host outlives a dip"
        await start(True, f"dip of {n} cycles")
        await start(False, "RESETBD_n after a dip")
    b.bit("good", 1, 0)                                     # a channel without good tables starts cold for ever
    await b.pin("resetbd_n", 60)
    await b.until(lambda: b.field("run", 0) and b.one("ready"), 6000, "the others run, and READY no longer waits")
    assert await b.reg(KEPT) == (1 << b.n) - 1, "believed until the next loss of the supplies"
    b.rules()


@cocotb.test()
async def test_rst_marks(dut):
    """LOCKOUT, CES and the log: cleared by the first start after the supplies have come up, also when the next reset comes right behind it or the
    clock stands still meanwhile; from then on they outlive every reset, also one before the tables are there. The rules are in tb_rst."""
    b = Bench(dut)
    await b.begin()

    async def supplies():
        await b.reg(VOLT_OK, 0)
        await b.cycles(b.rng.randrange(1, 60))
        await b.reg(VOLT_OK, 1)

    async def begins(n, why):
        """Cycles until every channel has begun to live."""
        for t in range(4000):
            if all(b.field("starts", c) > n[c] for c in b.all):
                return t
            await b.cycles(1)
        raise AssertionError(why)
    await supplies()
    n = [b.field("starts", c) for c in b.all]
    await b.pin("resetbd_n", 60)
    usual = await begins(n, "no start")
    await b.settle()
    for turn in range(48):
        c, how = b.rng.choice(b.all), turn % 4
        await supplies()
        n = [b.field("starts", i) for i in b.all]
        await b.pin("resetbd_n", 60)
        if how == 0:                                        # RESETBD_n right behind the start
            await b.cycles(max(FILTER + 4, usual + b.rng.randrange(-8, 60)))
            await b.pin("resetbd_n", FILTER + 6)
        elif how == 1:                                      # the same while the clock of one channel stands still
            await b.cycles(max(1, usual + b.rng.randrange(-3, 14)))
            b.bit("stop", c, 1)
            await b.cycles(b.rng.randrange(20, 60))
            await b.pin("resetbd_n", FILTER + 6)
            await b.cycles(b.rng.randrange(1, 120))
            b.bit("stop", c, 0)
        else:                                               # BUCR, most of the time before the tables are there
            await begins(n, "no start after the supplies have come up")
            await b.cycles(b.rng.randrange(1, 120))
            b.ask(c, 2)
        await b.settle()
        if how == 3:
            await b.pin("resetsb_n", 60)
            await b.cycles(150)
            await b.power_up()


@cocotb.test()
async def test_rst_pins(dut):
    """Filter of 100 ns, RESETBD_n at any moment, RESETBD_n before the voltages, RESETSB_n."""
    b = Bench(dut)
    await b.begin()
    for n in (1, 5, 12, 18, 19, 23, 24, 30, 40, 80):
        before = [b.resets(c) for c in b.all]
        await b.pin("resetbd_n", n)
        await b.cycles(40)
        await b.settle()
        new = [b.resets(c)[2] - before[c][2] for c in b.all]
        if n <= FILTER - 2:
            assert not any(new), f"a pulse of {n} cycles went through the filter"
        elif n >= FILTER + 2:
            assert new == [1] * b.n, f"RESETBD_n low for {n} cycles: {new}"
    # before the voltages it says nothing
    await b.reg(VOLT_OK, 0)
    await b.cycles(60)
    await b.pin("resetbd_n", 60)
    await b.cycles(60)
    n = [b.field("starts", c) for c in b.all]
    await b.reg(VOLT_OK, 1)
    await b.cycles(400)
    assert [b.field("starts", c) for c in b.all] == n and b.one("bd_off"), "a channel starts without RESETBD_n after the word of the host"
    await b.pin("resetbd_n", 60)
    await b.settle()
    # RESETSB_n takes the word of the host with it
    await b.pin("resetsb_n", 60)
    await b.cycles(200)
    assert await b.reg(VOLT_OK) == 0 and b.one("bd_off") and not b.one("ready")
    await b.power_up()
    # held low from the beginning until the voltages are there: that counts (7.4)
    await b.pin("resetsb_n", 60)
    dut.resetbd_n.value = 0
    await b.cycles(200)
    await b.reg(VOLT_OK, 1)
    await b.cycles(60)
    assert b.one("bd_off")
    dut.resetbd_n.value = 1
    await b.settle()


@cocotb.test()
async def test_rst_twice(dut):
    """Table 23: RESETSB_n low for 1 us (tRSTW), high for 1 us (tRSTH), low for 1 us again, at 100 and at 200 MHz. Each of the two pulses clears the
    registers and holds the die, one RESETBD_n makes one start, and the tables in the RAMs are still believed."""
    b = Bench(dut)
    await b.begin()
    for half in (5000, 2500, 5000, 2500):
        b.half = dut.ref_half.value = half
        await b.cycles(20)
        us = 1_000_000 / (2 * half)                         # cycles
        n, colds = [b.field("starts", c) for c in b.all], [b.field("colds", c) for c in b.all]
        for c in b.all:
            if b.rng.random() < 0.5:
                b.ask(c, b.rng.randrange(3))                # a request that was under way goes with it
        await b.reg(PWR, 0xFFFF_FFFF)
        for _ in range(2):
            await b.pin("resetsb_n", us)
            end = cocotb.utils.get_sim_time("ps") + 1_000_000
            await b.cycles(0.4 * us)
            assert await b.reg(PWR) == 0 and await b.reg(VOLT_OK) == 0 and b.one("bd_off") and not b.one("ready")
            await b.reg(PWR, b.rng.getrandbits(32) | 1)
            await b.reg(VOLT_OK, 1)
            await Timer(end - cocotb.utils.get_sim_time("ps"), "ps")
        await b.cycles(400)
        assert [b.field("starts", c) for c in b.all] == n, "a start without RESETBD_n"
        await b.pin("resetbd_n", us)
        await b.settle()
        assert [b.field("starts", c) for c in b.all] == [i + 1 for i in n], "not one start"
        assert [b.field("colds", c) for c in b.all] == colds and all(b.field("cause", c) == 0 for c in b.all)


@cocotb.test()
async def test_rst_clock(dut):
    """The clock of a channel stands still: a reset waits for it, is not lost, and is not told before it has happened."""
    b = Bench(dut)
    await b.begin()
    for turn in range(24):
        c, kind = b.rng.choice(b.all), b.rng.randrange(3)
        before = b.resets(c)
        b.bit("stop_mb", c, turn & 1)                       # a PHY that stops it together with its main band
        b.ask(c, kind)
        if turn & 2:
            await b.cycles(b.rng.randrange(8, 260))
            b.bit("stop", c, 1)
            await b.cycles(b.rng.choice([5, 50, 300, 1500]))
            b.bit("stop", c, 0)
        await b.settle()
        new = [y - x for x, y in zip(before, b.resets(c))]
        assert new == [1, kind >= 1, kind == 2] or (kind == 1 and new == [1, 1, 1] and turn & 2), f"BUCR {kind}: resets {new}"
        b.bit("stop_mb", c, 0)
    # RESETBD_n and RESETSB_n while a channel has no clock; the others do not wait for it
    for name in ("resetbd_n", "resetsb_n"):
        b.bit("stop", 1, 1)
        await b.cycles(10)
        n = [b.field("starts", c) for c in b.all]
        await b.pin(name, 60)
        await b.cycles(200)
        if name == "resetsb_n":
            await b.reg(VOLT_OK, 1)
            await b.pin("resetbd_n", 60)
        await b.cycles(600)
        assert b.field("starts", 0) > n[0] and b.field("run", 0) and not b.field("calm", 1)
        b.bit("stop", 1, 0)
        await b.settle(8000)
        assert b.field("starts", 1) > n[1]


@cocotb.test()
async def test_rst_heat(dut):
    """CATTRIP is low until the start is over (7.4, note), then it shows the heat, also if a shutdown was there before the end of the start or comes
    at that very moment. As in hbf_therm both levels of a shutdown rise together, and only a reset ends it."""
    b = Bench(dut)
    await b.begin()

    async def heat(kind, wait):
        await b.cycles(wait)
        dut.hot.value, dut.too_hot.value = 1, kind == 3
    usual = None
    for turn in range(48):
        kind = b.rng.choice([2, 3, 3])
        cocotb.start_soon(b.pin("resetbd_n", 60))
        await b.cycles(50)
        dut.hot.value = dut.too_hot.value = 0
        wait = 1 if turn % 4 == 0 or usual is None else max(1, usual + b.rng.randrange(-12, 6))
        change = cocotb.start_soon(heat(kind, wait))
        n = 0
        while not b.one("ready"):
            assert not b.one("cattrip"), "CATTRIP before the end of the start"
            await b.cycles(0.5)
            n += 0.5
            assert n < 4000, "no READY"
        usual = usual or n
        await change
        await b.cycles(6)
        assert b.one("cattrip") and b.one("temp_range") == kind
        await b.cycles(b.rng.randrange(1, 50))
        if kind == 2:                                       # not so hot any more
            dut.hot.value = 0
            await b.cycles(6)
            assert not b.one("cattrip") and b.one("temp_range") == 0
        await b.settle()


@cocotb.test()
async def test_rst_random(dut):
    """Everything together, at random moments."""
    b = Bench(dut)
    await b.begin()
    rng = b.rng
    count = dict.fromkeys("bucr stuck stop bd short sb dip word".split(), 0)
    for _ in range(150):
        jobs = []

        async def requests(c, n):
            for _ in range(n):
                await b.cycles(int(2 ** rng.uniform(0, 8.5)))
                b.ask(c, rng.randrange(3))
                count["bucr"] += 1

        async def clock(c):
            await b.cycles(rng.randrange(1, 400))
            b.bit("stop", c, 1)
            await b.cycles(int(2 ** rng.uniform(0, 9)))
            b.bit("stop", c, 0)
            count["stop"] += 1

        async def pins():
            await b.cycles(rng.randrange(1, 600))
            what = rng.choice(["bd", "bd", "short", "sb", "dip", "word"])
            count[what] += 1
            if what in ("bd", "sb"):
                await b.pin("reset" + what + "_n", rng.randrange(FILTER + 2, 90))
                await b.cycles(150 if what == "sb" else 1)  # until the registers answer again
            elif what == "short":
                await b.pin("resetbd_n", rng.randrange(1, FILTER - 2))
            elif what == "word":
                if not b.one("bd_off"):
                    await b.reg(VOLT_OK, 0)
            else:
                dut.vdd_ok.value = 0
                await b.cycles(rng.choice([0.3, 1, 2, 3, 30]))
                dut.vdd_ok.value = 1
        for c in b.all:
            b.bit("busy", c, int(rng.random() < 0.15))
            count["stuck"] += b.level["busy"] >> c & 1
            if rng.random() < 0.7:
                jobs.append(cocotb.start_soon(requests(c, rng.randrange(1, 5))))
            if rng.random() < 0.3:
                jobs.append(cocotb.start_soon(clock(c)))
        if rng.random() < 0.4:
            jobs.append(cocotb.start_soon(pins()))
        for j in jobs:
            await j
        await b.cycles(60)
        if b.one("bd_off"):
            await b.power_up()                              # the host does it all again
        await b.settle()
        for c in b.all:
            b.bit("busy", c, 0)
    dut._log.info(f"resets {[b.resets(c) for c in b.all]}, starts {[b.field('starts', c) for c in b.all]}, of these cold {[b.field('colds', c)
                                                                                                                           for c in b.all]}, events {count}")
