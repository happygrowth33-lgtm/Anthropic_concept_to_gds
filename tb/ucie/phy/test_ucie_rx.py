"""Receiver and searches on lanes that are made here: delays, bad lanes, noise, phases of the clocks."""
import os
import random

import numpy as np

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

import ucie_ref as ref
from record import SHIFT, save

PARAMS = dict(p.split("=") for p in os.environ.get("PHY_PARAMS", "").split(",") if p)
SKEW = int(PARAMS.get("SKEW", 8))
DEPTH = 1 << int(PARAMS.get("FIFO_LG", 2))
ONES = [b for b in range(32) if b % 8 < 4]      # where the valid lane is high during data
VLD = np.array([1, 1, 1, 1, 0, 0, 0, 0] * 4, np.uint8)


class Lanes:
    """The wires in front of the receiver: per lane a stream of bits, late by its own number of UI."""

    def __init__(self, dut, seed, bad=(), offset=None, skew=None):
        self.dut = dut
        self.rng = np.random.default_rng(seed + SHIFT)
        self.carry, self.table = ref.repaired_pins(bad)
        self.bad = list(bad)
        offset = int(self.rng.integers(0, 32)) if offset is None else offset
        skew = self.rng.integers(-SKEW, SKEW + 1, ref.ALL) if skew is None else np.asarray(skew)
        skew = skew - skew[ref.VALID]                                    # relative to the valid lane
        self.delay = 32 + offset + np.clip(skew, -SKEW, SKEW)
        self.tail = np.zeros((ref.ALL, 64 + 2 * SKEW), np.uint8)         # bits that are still on the way
        self.words = []                                                  # to be driven
        self.noise = 0.0
        self.scr = ref.scramble_table(ref.BURST)
        self.idle = True                                                 # silence when there are no words
        self.driven = 0

    def _pins(self, logical, repaired):
        """Bits per lane to bits per pin."""
        out = np.zeros((ref.ALL, *logical.shape[1:]), np.uint8)
        carry = self.carry if repaired else {l: l for l in range(64)}
        for pin, lane in carry.items():
            out[pin] = logical[lane]
        return out

    def _send(self, pins, vld):
        """pins: [69][n][32]. Every lane shifted by its delay, cut into words again."""
        pins[ref.VALID] = vld
        n = pins.shape[1]
        s = np.concatenate([self.tail, pins.reshape(ref.ALL, -1)], axis=1)
        t = self.tail.shape[1]
        out = np.stack([s[l, t - d:t - d + 32 * n] for l, d in enumerate(self.delay)])
        self.tail = s[:, -t:]
        if self.noise:
            out ^= self.rng.random(out.shape) < self.noise
        for b in self.bad:                                               # broken pins: stuck or noise
            out[b] = b % 3 if b % 3 < 2 else self.rng.integers(0, 2, out.shape[1])
        out = out.reshape(ref.ALL, n, 32).transpose(1, 0, 2)
        for w in out:
            self.words.append((ref.to_int(w[:64]), ref.to_int(w[64:68]), ref.to_int(w[68])))

    def pattern(self, bursts, repaired=False):
        one = np.zeros((64, ref.PERIOD, 32), np.uint8)
        for l in range(64):
            one[l, :ref.BURST] = self.scr[l % 8]
        vld = np.zeros((ref.PERIOD, 32), np.uint8)
        vld[:ref.BURST] = VLD
        for _ in range(bursts):
            self._send(self._pins(one, repaired), vld)

    def silence(self, n):
        self._send(np.zeros((ref.ALL, n, 32), np.uint8), 0)

    def flits(self, flits, gaps, scr, first=0, vld_wrong=None):
        """flits [n][256]; before flit k gaps[k] words of silence. scr: sequence, flit 0 uses word `first`.
        vld_wrong: {flit: bits of the valid lane that are turned}."""
        n = len(flits)
        lanes = ref.flits_to_lanes(flits, scr[:, first:])
        at = np.cumsum(np.asarray(gaps) + 1) - 1
        total = int(at[-1]) + 1
        full = np.zeros((64, total, 32), np.uint8)
        full[:, at] = lanes
        vld = np.zeros((total, 32), np.uint8)
        vld[at] = VLD
        for k, wrong in (vld_wrong or {}).items():
            vld[at[k], wrong] ^= 1
        self._send(self._pins(full, True), vld)

    async def drive(self):
        d = self.dut
        while True:
            await RisingEdge(d.rx_clk)
            if self.words:
                data, red, vld = self.words.pop(0)
                self.driven += 1
            elif self.idle:
                data = red = vld = 0
            d.rx_data.value, d.rx_red.value, d.rx_vld.value = data, red, vld

    async def empty(self):
        while self.words:
            await RisingEdge(self.dut.clk)


class Clk:
    """rx_clk with a period that may change."""

    def __init__(self, sig, phase):
        self.sig, self.period, self.run = sig, 1000, True
        cocotb.start_soon(self._go(phase))

    async def _go(self, phase):
        self.sig.value = 0
        await Timer(phase, "ps")
        while True:
            period = self.period
            self.sig.value = int(self.run)
            await Timer(period // 2, "ps")
            self.sig.value = 0
            await Timer(period - period // 2, "ps")


async def reset(dut, phase=300):
    for s in (dut.rx_data, dut.rx_red, dut.rx_vld, dut.set_map, dut.map, dut.seed, dut.open, dut.go_clk, dut.go_vld, dut.go_lanes):
        s.value = 0
    dut.train.value = 1
    dut.vld_ok.value = 1
    dut.lane_ok.value = 2**64 - 1
    dut.rst_n.value = 1
    await Timer(1, "ps")
    dut.rst_n.value = 0                         # an edge, so that registers without a clock are reset as well
    cocotb.start_soon(Clock(dut.clk, 1000, unit="ps").start())
    c = Clk(dut.rx_clk, phase)
    for _ in range(6):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(10):
        await RisingEdge(dut.clk)
    return c


async def pulse(dut, sig):
    sig.value = 1
    await RisingEdge(dut.clk)
    sig.value = 0


async def job(dut, sig, limit):
    """Starts a job; returns (ok, good lanes, cycles)."""
    await pulse(dut, sig)
    for n in range(limit):
        await RisingEdge(dut.clk)
        if dut.done.value == 1:
            return int(dut.ok.value), int(dut.good.value), n
    raise AssertionError(f"no answer after {limit} cycles")


async def set_map(dut, table):
    dut.map.value = sum(x << 8 * i for i, x in enumerate(table))
    await pulse(dut, dut.set_map)


class Out:
    """Collects what comes out."""

    def __init__(self, dut):
        self.dut, self.flits, self.errs, self.at, self.full, self.mal, self.n = dut, [], [], [], [], [], 0
        cocotb.start_soon(self.run())

    async def run(self):
        d = self.dut
        while True:
            await RisingEdge(d.clk)
            self.n += 1
            if d.o_valid.value == 1:
                self.flits.append(int(d.o_data.value))
                self.errs.append(int(d.o_err.value))
                self.at.append(self.n)
            if d.o_full.value == 1:
                self.full.append(self.n)
            if d.o_mal.value == 1:
                self.mal.append(self.n)


async def feed_pattern(lanes, repaired=False):
    """The pattern without end, from one period that is worked out once."""
    lanes.words.clear()
    lanes.pattern(2, repaired)
    period = lanes.words[ref.PERIOD:2 * ref.PERIOD]
    lanes.words.clear()

    async def go():
        while True:
            if len(lanes.words) < 4:
                lanes.words += period
            await RisingEdge(lanes.dut.rx_clk)
    return cocotb.start_soon(go())


async def to_data(dut, lanes, task):
    """End of the pattern, sequences start again, flits may come."""
    task.cancel()
    await lanes.empty()
    lanes.silence(20)
    await lanes.empty()
    dut.train.value = 0
    await pulse(dut, dut.seed)
    dut.open.value = 1


async def train(dut, lanes):
    """Valid lane, all lanes, repair, all lanes again. Returns the cycles of the three searches."""
    dut.train.value = 1
    dut.open.value = 0
    await set_map(dut, [0xFF] * 4)
    task = await feed_pattern(lanes)
    ok, _, t_v = await job(dut, dut.go_vld, 6000)
    assert ok, "valid lane not found"
    _, good, t_1 = await job(dut, dut.go_lanes, 3000)
    assert good == 2**64 - 1 - sum(1 << b for b in lanes.bad), f"good lanes {good:016x}, broken {lanes.bad}, delays {lanes.delay}"
    t_2 = 0
    if lanes.bad:
        task.cancel()
        await lanes.empty()
        await set_map(dut, lanes.table)
        task = await feed_pattern(lanes, True)
        _, good, t_2 = await job(dut, dut.go_lanes, 3000)
        assert good == 2**64 - 1, f"after repair {good:016x}, broken {lanes.bad}"
    await to_data(dut, lanes, task)
    return t_v, t_1, t_2


@cocotb.test()
async def every_offset(dut):
    """All 32 bit offsets with random skews and broken lanes: found, repaired, flits come out right."""
    rng = random.Random(1 + SHIFT)
    await reset(dut)
    out = Out(dut)
    scr = ref.scramble_table(400)
    times = []
    for offset in rng.sample(range(32), 32)[:16 if SKEW > 8 else 32]:
        bad = sorted(x for h in range(2) for x in rng.sample(range(32 * h, 32 * h + 32), rng.choice([0, 0, 1, 2])))
        lanes = Lanes(dut, offset, bad, offset)
        drive = cocotb.start_soon(lanes.drive())
        times.append(await train(dut, lanes))
        n = 40
        flits = lanes.rng.integers(0, 256, (n, 256), dtype=np.uint8)
        start = len(out.flits)
        lanes.flits(flits, [0 if k % 3 else rng.randint(0, 6) for k in range(n)], scr)
        lanes.silence(4)
        await lanes.empty()
        for _ in range(12):
            await RisingEdge(dut.clk)
        assert out.flits[start:] == [int.from_bytes(f.tobytes(), "little") for f in flits], f"offset {offset}, broken {bad}"
        assert not any(out.errs[start:])
        drive.cancel()
    longest = [max(t[i] for t in times) for i in range(3)]
    dut._log.info(f"cycles for valid, lanes, lanes after repair: longest {longest}")
    save(longest_search_cycles=dict(zip(("valid", "lanes", "lanes_after_repair"), longest)))


@cocotb.test()
async def longest_searches(dut):
    """The searches give up after a bounded time; the requests of the training are repeated later than that."""
    await reset(dut)
    lanes = Lanes(dut, 5)
    cocotb.start_soon(lanes.drive())
    ok, _, n = await job(dut, dut.go_vld, 9000)          # silence: nothing to be found
    assert not ok
    dut._log.info(f"valid lane given up after {n} cycles")
    longest = n
    save(valid_given_up_after_cycles=n)
    task = await feed_pattern(lanes)
    ok, _, n = await job(dut, dut.go_vld, 9000)
    assert ok
    lanes.bad.append(7)
    task.cancel()
    await feed_pattern(lanes)
    _, good, n = await job(dut, dut.go_lanes, 9000)
    assert good == 2**64 - 1 - (1 << 7)
    dut._log.info(f"lane given up after {n} cycles")
    save(lane_given_up_after_cycles=n)
    longest = max(longest, n)
    assert longest + 2 * 240 + 100 < 8192                # both messages with data and the way there and back
    # what the front end says about a lane counts as well
    dut.lane_ok.value = 2**64 - 1 - (1 << 40)
    _, good, _ = await job(dut, dut.go_lanes, 9000)
    assert good == 2**64 - 1 - (1 << 7) - (1 << 40)
    dut.vld_ok.value = 0
    ok, _, _ = await job(dut, dut.go_vld, 9000)
    assert not ok


@cocotb.test()
async def clock_check(dut):
    """The forwarded clock is there with the right frequency, runs too fast or too slow, stands still."""
    clk = await reset(dut)
    for period, run, want in ((1000, 1, 1), (500, 1, 0), (2000, 1, 0), (1000, 0, 0), (1000, 1, 1), (1001, 1, 1), (1500, 1, 0)):
        clk.period, clk.run = period, run
        await Timer(100, "ns")
        for _ in range(3):
            ok, _, _ = await job(dut, dut.go_clk, 100)
            assert ok == want, f"period {period}, running {run}"


@cocotb.test()
async def noise(dut):
    """One bit in 10^5 wrong while the lanes are searched: no good lane is given up, no bad one taken."""
    await reset(dut)
    for seed in range(4):
        lanes = Lanes(dut, 50 + seed, [3, 35] if seed % 2 else [])
        lanes.noise = 1e-5
        drive = cocotb.start_soon(lanes.drive())

        async def fresh():
            while True:
                if len(lanes.words) < 50:
                    lanes.pattern(8)
                await RisingEdge(dut.rx_clk)
        await set_map(dut, [0xFF] * 4)
        feed = cocotb.start_soon(fresh())
        for _ in range(3):                      # a wrong bit may hit the valid lane at its position
            ok, _, _ = await job(dut, dut.go_vld, 9000)
            if ok:
                break
        assert ok
        for _ in range(3):
            _, good, _ = await job(dut, dut.go_lanes, 9000)
            assert good == 2**64 - 1 - sum(1 << b for b in lanes.bad), f"{good:016x}"
        feed.cancel()
        await lanes.empty()
        drive.cancel()


@cocotb.test()
async def framing(dut):
    """Wrong bits on the valid lane: with up to 8 of the 16 ones missing the flit still counts, and the descrambler
    stays in step; every wrong bit is reported with its flit; up to 7 ones during silence make no flit."""
    rng = random.Random(8 + SHIFT)
    await reset(dut)
    out = Out(dut)
    lanes = Lanes(dut, 9)
    cocotb.start_soon(lanes.drive())
    await train(dut, lanes)
    out.mal.clear()
    n = 120
    scr = ref.scramble_table(n + 1)
    flits = lanes.rng.integers(0, 256, (n, 256), dtype=np.uint8)
    zeros = [b for b in range(32) if b not in ONES]
    wrong = {}
    for k in range(5, n, 5):
        a, b = rng.randint(0, 8), rng.randint(0, 6)
        wrong[k] = rng.sample(ONES, a) + rng.sample(zeros, b)
    lanes.flits(flits, [rng.choice([0, 0, 0, 5]) for _ in range(n)], scr, vld_wrong=wrong)
    await lanes.empty()
    # silence with up to 7 bits of noise per word where ones would be
    quiet = np.zeros((ref.ALL, 40, 32), np.uint8)
    vld = np.zeros((40, 32), np.uint8)
    for k in range(0, 40, 4):
        vld[k, rng.sample(ONES, 7)] = 1
    lanes._send(quiet, vld)
    lanes.silence(4)
    await lanes.empty()
    for _ in range(12):
        await RisingEdge(dut.clk)
    assert out.flits == [int.from_bytes(f.tobytes(), "little") for f in flits]
    assert out.errs == [int(bool(wrong.get(k))) for k in range(n)]
    assert out.mal, "malformed words not reported"
    seen = len(out.mal)
    lanes.silence(100)
    await lanes.empty()
    assert len(out.mal) <= seen + 1


@cocotb.test()
async def phases(dut):
    """Gapless flits at 25 phases of rx_clk. Cycles from the word at the pins to the flit at the RDI."""
    clk = await reset(dut)
    out = Out(dut)
    lanes = Lanes(dut, 11, offset=0, skew=[0] * 69)
    cocotb.start_soon(lanes.drive())
    await train(dut, lanes)
    lat = []
    n = 60
    scr = ref.scramble_table(25 * n)
    for step in range(25):
        flits = lanes.rng.integers(0, 256, (n, 256), dtype=np.uint8)
        start = len(out.flits)
        lanes.flits(flits, [0] * n, scr, first=step * n)
        t0 = None
        while t0 is None:
            await FallingEdge(dut.rx_clk)
            if int(dut.rx_vld.value):
                t0 = out.n
        lanes.silence(8)
        await lanes.empty()
        for _ in range(8):
            await RisingEdge(dut.clk)
        assert out.flits[start:] == [int.from_bytes(f.tobytes(), "little") for f in flits], f"phase {step}"
        assert out.at[-1] - out.at[start] == n - 1, "gaps between the flits"
        lat.append(out.at[start] - t0)
        clk.period = 1040                       # once: a 25th of a cycle later
        await RisingEdge(dut.rx_clk)
        await FallingEdge(dut.rx_clk)
        await RisingEdge(dut.rx_clk)
        clk.period = 1000
        await FallingEdge(dut.rx_clk)
    dut._log.info(f"latency {min(lat)}..{max(lat)} edges of clk")
    save(latency_pins_to_rdi_edges=[min(lat), max(lat)])
    assert max(lat) - min(lat) <= 1 and not out.full


@cocotb.test()
async def wander(dut):
    """rx_clk gains one whole cycle (five with eight places), then loses three, during gapless flits, from ten
    phases to begin with: nothing lost. How much more can it gain? When flits break the FIFO reports it, and
    afterwards everything is right again without a new start."""
    sure = DEPTH - 3                            # one place is read, two are on their way through the synchroniser
    clk = await reset(dut)
    out = Out(dut)
    lanes = Lanes(dut, 12)
    cocotb.start_soon(lanes.drive())
    await train(dut, lanes)
    scr = ref.scramble_table(10 * (1200 * sure + 1240))
    first = 0

    async def burst(n, period):
        nonlocal first
        flits = lanes.rng.integers(0, 256, (n, 256), dtype=np.uint8)
        want = [int.from_bytes(f.tobytes(), "little") for f in flits]
        start = len(out.flits)
        lanes.flits(flits, [0] * n, scr, first=first)
        first += n
        clk.period = period
        await lanes.empty()
        clk.period = 1000
        lanes.silence(10)
        await lanes.empty()
        for _ in range(8):
            await RisingEdge(dut.clk)
        return out.flits[start:], want, out.at[start:]
    tolerated = []
    for step in range(10):
        got, want, _ = await burst(1000 * sure, 999)
        assert got == want and not out.full, f"phase {step}, {sure} cycles gained"
        got, want, _ = await burst(1000, 1003)
        assert got == want and not out.full, f"phase {step}, three cycles lost"
        got, want, at = await burst(200 * sure + 240, 995)
        assert len(got) == len(want), "count lost"
        broken = next(k for k in range(len(got)) if got[k] != want[k])          # 1.2 more are too many for sure
        tolerated.append(broken * 5 / 995)
        assert out.full and abs(out.full[0] - at[broken]) <= 4, f"report {out.full[:1]}, broken at {at[broken]}"
        out.full.clear()
        clk.period = 1100                       # next phase
        await RisingEdge(dut.rx_clk)
        clk.period = 1000
        await FallingEdge(dut.rx_clk)
        await RisingEdge(dut.rx_clk)
    dut._log.info(f"cycles gained before the first broken flit: {min(tolerated):.2f}..{max(tolerated):.2f} by phase")
    save(rx_clk_may_gain_cycles=[round(min(tolerated), 2), round(max(tolerated), 2)])
    assert min(tolerated) >= sure
    assert tolerated and max(tolerated) - min(tolerated) > 0.5, "the phases were all alike"
