"""Two dies on the bench tb_ucie_pair: clocks, conditions of the lanes, a small stand-in for each adapter."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer
from cocotb.utils import get_sim_time

import ucie_ref as ref
from record import SHIFT

RESET, ACTIVE, LINKERROR, RETRAIN = 0, 1, 0xA, 0xB
PS = 1000                                       # clock period, 1 GHz
SKEW = int(dict(p.split("=") for p in os.environ.get("PHY_PARAMS", "").split(",") if p).get("SKEW", 8))
S_RESET, S_SBINIT, S_ACTIVE = 0x00, 0x01, 0x17


def spread(values):
    """69 delays (lanes 0-63, spare 64-67, valid 68) as one number with five bits each."""
    return sum(int(v) << 5 * i for i, v in enumerate(values))


def mask(lanes):
    return sum(1 << int(x) for x in lanes)


def afe_mask(bad):
    """afe_ok: valid, spare lanes, data lanes. bad with the numbers of the lanes as everywhere else."""
    ok = (1 << 69) - 1
    for x in bad:
        ok &= ~(1 << (0 if x == 68 else 1 + x - 64 if x >= 64 else 5 + x))
    return ok


class Die:
    """RDI side of one die: does what an adapter has to do with the states, sends and collects flits."""

    def __init__(self, dut, i):
        self.dut, self.i = dut, i
        self.clk = getattr(dut, f"clk_{i}")
        self.rst = getattr(dut, f"rst_n_{i}")
        self.sent, self.got, self.errs, self.queue = [], [], [], []
        self.sent_at, self.got_at = [], []      # cycle of this die
        self.sent_ps, self.got_ps = [], []      # the same as time
        self.stamp = False
        self.gap = 0.0                          # share of cycles in which the adapter offers nothing
        self.stall_delay = 0                    # cycles until it answers a stall request
        self.nop = 5                            # looks at the state Retrain before it asks for Active again
        self.want = ACTIVE
        self.n = 0                              # cycles of this die
        self.history = []                       # training states passed
        self.random = random.Random(100 + i + SHIFT)
        self.task = None
        for name, v in dict(lp_irdy=0, lp_valid=0, lp_data=0, lp_state_req=0, lp_linkerror=0, lp_stallack=0, lp_clk_ack=0,
                            lp_wake_req=0, lp_cfg=0, lp_cfg_vld=0, lp_cfg_crd=0, offset=0, offset_fast=0, skew=0, skew_fast=0,
                            dead=0, dead_val=0, mean=0, flip=0, flip_ui=0, sb_mean=0, sb_flip=0, afe_cycles=20,
                            afe_good=afe_mask([])).items():
            self.set(name, v)

    def set(self, name, v):
        getattr(self.dut, name)[self.i].value = v

    def get(self, name):
        return int(getattr(self.dut, name)[self.i].value)

    @property
    def state(self):
        return self.get("pl_state_sts")

    def lanes(self, offset=0, skew=None, offset_fast=None, skew_fast=None, dead=(), dead_val=0):
        """Conditions of the lanes that arrive at this die."""
        skew = [8] * 69 if skew is None else skew
        self.set("offset", offset)
        self.set("offset_fast", offset if offset_fast is None else offset_fast)
        self.set("skew", spread(skew))
        self.set("skew_fast", spread(skew if skew_fast is None else skew_fast))
        self.set("dead", mask(dead))
        self.set("dead_val", dead_val)

    async def adapter(self):
        """Values are read just before the edge and driven right after it. Outside of Active nothing happens
        fast, there the adapter looks every eighth cycle only."""
        d = self.dut
        trdy, valid, data, error = d.pl_trdy[self.i], d.pl_valid[self.i], d.pl_data[self.i], d.pl_error[self.i]
        sts, stall, inband, clk_req, ltsm = (getattr(d, n)[self.i] for n in
                                             ("pl_state_sts", "pl_stallreq", "pl_inband_pres", "pl_clk_req", "ltsm"))
        out = d.lp_data[self.i]
        now = {}

        def drive(name, v):
            if now.get(name) != v:
                now[name] = v
                self.set(name, v)
        busy, ack, wait, pause = False, False, 0, 0
        while True:
            await RisingEdge(self.clk)
            self.n += 1
            if self.rst.value == 0:
                busy = ack = False
                continue
            s = int(sts.value)
            st = int(ltsm.value)
            if not self.history or self.history[-1] != st:
                self.history.append(st)
            if s == ACTIVE:
                if busy and trdy.value == 1:
                    self.sent.append(self.queue.pop(0))
                    self.sent_at.append(self.n)
                    if self.stamp:
                        self.sent_ps.append(get_sim_time("ps"))
                    busy = False
                if valid.value == 1:
                    self.got.append(int(data.value))
                    self.errs.append(int(error.value))
                    self.got_at.append(self.n)
                    if self.stamp:
                        self.got_ps.append(get_sim_time("ps"))
            # stall: stop between two flits, then acknowledge until the request goes away
            if stall.value == 1:
                wait += 1
                ack = ack or (not busy and wait > self.stall_delay)
            else:
                ack, wait = False, 0
            may = s == ACTIVE and wait <= self.stall_delay
            if not busy and may and self.queue and self.random.random() >= self.gap:
                busy = True
                out.value = self.queue[0]
            busy = busy and s == ACTIVE
            drive("lp_irdy", busy)
            drive("lp_valid", busy)
            drive("lp_stallack", ack)
            drive("lp_clk_ack", int(clk_req.value))
            # Active is asked for when the other die is there; a retrain ends the request for one
            if self.want == RETRAIN and s == RETRAIN:
                self.want = ACTIVE
            pause = pause + 1 if s == RETRAIN else 0
            drive("lp_state_req", self.want if inband.value == 1 and (s != RETRAIN or pause > self.nop) else RESET)
            if s != ACTIVE and not ack:
                await Timer(7 * PS - 100, "ps")
                self.n += 6


class Pair:
    def __init__(self, dut, seed=0):
        self.dut = dut
        self.random = random.Random(seed + SHIFT)
        self.die = [Die(dut, i) for i in range(2)]
        self.period = [PS, PS]                  # of rx_clk, with wander
        self.clocks = []
        self.began = 0

    async def _late(self, sig, ps):
        await Timer(max(ps, 1), "ps")
        c = Clock(sig, PS, unit="ps")
        c.start()
        self.clocks.append(c)

    async def _forwarded(self, i, sig, ps):
        """rx_clk of die i: the period may be changed while it runs."""
        await Timer(max(ps, 1), "ps")
        while True:
            half = self.period[i] // 2
            sig.value = 1
            await Timer(half, "ps")
            sig.value = 0
            await Timer(self.period[i] - half, "ps")

    async def start(self, phases=None, wander=False, later=0, wait=True, timeout=200_000):
        """phases in ps: clock of die 1, rx_clk of die 0, rx_clk of die 1; random if not given. Die 1 leaves reset
        `later` cycles after die 0. May be called again: then everything starts from the beginning."""
        d = self.dut
        phases = [self.random.randrange(PS) for _ in range(3)] if phases is None else phases
        for x in self.die:                      # a falling edge: it resets registers whose clock stands still
            x.rst.value = 1
        await Timer(1, "ps")
        for x in self.die:
            x.rst.value = 0
            x.queue.clear()
        for c in self.clocks:
            c.stop() if isinstance(c, Clock) else c.cancel()
        self.clocks = []
        await Timer(2 * PS, "ps")
        late = [(d.clk_0, 0), (d.clk_1, phases[0])]
        if wander:
            self.clocks = [cocotb.start_soon(self._forwarded(i, (d.rx_clk_0, d.rx_clk_1)[i], 1 + phases[1 + i])) for i in range(2)]
        else:
            late += [(d.rx_clk_0, phases[1]), (d.rx_clk_1, phases[2])]
        for sig, ps in late:
            sig.value = 0
            cocotb.start_soon(self._late(sig, 1 + ps))
        await Timer(3 * PS, "ps")
        for x in self.die:
            if x.task is None:
                x.task = cocotb.start_soon(x.adapter())
        await Timer(20 * PS, "ps")
        for x in self.die:
            x.want = ACTIVE
            x.history.clear()
            for log in (x.sent, x.got, x.errs, x.sent_at, x.got_at, x.sent_ps, x.got_ps):
                log.clear()
        self.began = get_sim_time("ps")
        self.die[0].rst.value = 1
        if later:
            await Timer(later * PS, "ps")
        self.die[1].rst.value = 1
        if wait:
            await self.active(timeout)

    def age(self):
        """Cycles since die 0 left reset."""
        return int(get_sim_time("ps") - self.began) // PS

    def conditions(self, i, bad=(), change=True, **more):
        """Random offset and skew for the lanes that arrive at die i, other ones after the change of the rate."""
        def skews():
            s = [self.random.randint(0, 2 * SKEW) for _ in range(69)]
            s[68] = SKEW                        # up to SKEW UI either way from the valid lane
            return s
        slow, fast = (self.random.randrange(32), skews()), (self.random.randrange(32), skews())
        if not change:
            fast = slow
        self.die[i].lanes(slow[0], slow[1], fast[0], fast[1], dead=bad, dead_val=self.random.getrandbits(69), **more)

    async def cycles(self, n):
        await Timer(n * PS, "ps")

    async def until(self, what, timeout, text):
        """Look every 16 cycles until what() is true. Returns the cycles it took, 16 more at most."""
        for t in range(0, timeout, 16):
            if what():
                return t
            await self.cycles(16)
        raise AssertionError(f"{text}: not after {timeout} cycles, training states {[hex(x.get('ltsm')) for x in self.die]}, "
                             f"RDI {[x.state for x in self.die]}")

    async def active(self, timeout=200_000):
        """Both dies take flits."""
        return await self.until(lambda: all(x.get("pl_trdy") for x in self.die), timeout, "link not active")

    async def drained(self, timeout=100_000):
        await self.until(lambda: not any(x.queue for x in self.die), timeout, "flits left")
        await self.cycles(100)

    def flits(self, n):
        """Random ones, now and then all zeros, all ones or the same again."""
        out = []
        for _ in range(n):
            k = self.random.random()
            out.append(0 if k < 0.03 else (1 << 2048) - 1 if k < 0.06 else out[-1] if out and k < 0.09 else self.random.getrandbits(2048))
        return out

    def check(self, start=(0, 0)):
        """Everything sent since start has arrived at the other side, once and in order."""
        for i in range(2):
            a, b = self.die[i].sent[start[i]:], self.die[1 - i].got[start[i]:]
            wrong = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
            assert a == b, f"die {i} sent {len(a)} flits, {len(b)} arrived, number {wrong} is the first wrong one"

    def bad_lanes(self, most=2):
        """Random broken data lanes, at most this many in each half."""
        return sorted(x for h in range(2) for x in self.random.sample(range(32 * h, 32 * h + 32), self.random.randint(0, most)))


class Listener:
    """Writes down the packets that one die sends on the sideband: (header, data or None). Parity is checked."""

    def __init__(self, die):
        self.packets, self.clocks = [], 0
        self.task = cocotb.start_soon(self._run(die))

    async def _run(self, die):
        head, bits = None, []
        while True:
            await RisingEdge(die.clk)
            if not die.get("sb_en"):
                continue
            bits.append(die.get("sb_bit"))
            if len(bits) < 64:
                continue
            g, bits = sum(b << i for i, b in enumerate(bits)), []
            if head is None and g == ref.CLOCK:
                self.clocks += 1
            elif head is None and g & 31 in ref.WITH_DATA:
                head = g
            else:
                h, d = (g, None) if head is None else (head, g)
                assert ref.with_parity(h, d) == h, f"parity of {h:016x} {d}"
                self.packets.append((h, d))
                head = None

    def messages(self):
        """Between the PHYs: requests [(name, info, data)], answers the same."""
        out = [], []
        for h, d in self.packets:
            if h >> 56 & 7 == ref.PHY:
                request, name, info = ref.read_message(h)
                out[not request].append((name, info, d))
        return out
