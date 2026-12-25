"""Handling of the bench tb_ucie_adapter from Python."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer

WORK = os.environ["WORK"]
PARAMS = {k: int(v) for k, v in (p.split("=") for p in os.environ["ADAPTER_PARAMS"].split(",") if p)}
RETRY_LG = PARAMS.get("RETRY_LG", 6)
SLOTS = min(1 << RETRY_LG, 127)
RESET, ACTIVE, LINKERROR, RETRAIN = 0, 1, 10, 11
PMNAK, L1, L2, LINKRESET, DISABLED = 3, 4, 8, 9, 12         # states of the RDI the adapter does not ask for
E_PHY, E_PROT, E_CAP, E_TIME, E_RETRY, E_PART = 1, 2, 3, 4, 5, 6
OK, FLIP, LOSE, TWICE, MARK, HOLE, JUNK, LIE = range(8)
ZERO, NAK, ANY = 255, 256, 512                              # for LIE: the number 0; as a Nak; also a flit that names its own number
OWN, CAP, REQ, RSP, WAIT = range(5)                         # messages of an adapter: vendor message, capabilities, ...
GONE = 128                                                  # in the plan for them, in place of a bit: the message vanishes
PAIR = 128                                                  # added to an odd bit: the one before it, too, which no parity shows
ONLY = 128                                                  # added to n, in place of how many: only the message after n others
DEFAULT = dict(cfg_lat=8, cfg_sb_lat=100, cfg_trdy_pm=0, cfg_skew=0, cfg_cut=0, cfg_err=0, cfg_lose=0, cfg_twice=0, cfg_frame=0,
               cfg_kinds=127, cfg_stuck=0, cfg_stuck_lane=0, cfg_sb_lose=0, cfg_sb_err=0, do_retrain=0, do_linkerror=0, do_stall=0,
               plan_on=0, start=3, cfg_slow=0, cfg_rate=1000, send=0, limit=0, p_linkerror=0, p_retrain=0, p_hold=0, log=0, mem_hit=0,
               mem_bit=0, swap_cap=0, die_rst=0, sb_alien=0, sb_late=0, sb_fake=0, sb_fake2=0, sb_mix=0, sb_ask=0, sb_what=0, sb_watch=0,
               phy_show=0, phy_state=0, lat_clr=0)
WIDTH = dict(cfg_err=32, cfg_lose=32, cfg_twice=32, cfg_frame=32, cfg_rate=10, limit=32)
COUNTERS = "tx rx replays repeated nops crc seq idle retrains sb".split()


def dice(k):
    """random numbers of one test; SEED=<n> gives other ones"""
    return random.Random(k + 1000 * int(os.environ.get("SEED", "0")))


def share(x):
    """a probability as the bench wants it"""
    return min(int(x * 2**32), 2**32 - 1)


def pair(x):
    return x if isinstance(x, (tuple, list)) else (x, x)


class Link:
    def __init__(self, dut):
        self.dut = dut
        self.clock = Clock(dut.clk, 1, unit="ns")
        self.goal = [0, 0]

    def set(self, **cfg):
        for k, v in cfg.items():
            if k in WIDTH:
                a, b = pair(v)
                v = int(b) << WIDTH[k] | int(a)
            getattr(self.dut, k).value = int(v)

    def get(self, name, width=32):
        v = int(getattr(self.dut, name).value)
        return [v & (1 << width) - 1, v >> width]

    def counters(self):
        return [dict(zip(COUNTERS, x)) for x in zip(*(self.get("c_" + n, 48) for n in COUNTERS))]

    async def reset(self, **cfg):
        """both sides, configuration back to the default except for cfg"""
        if not getattr(self, "running", False):
            # the clock runs before the first reset, and all registers start with random contents
            self.dut.rst_n.value = 1
            self.set(**DEFAULT)
            await Timer(1, "ns")                    # no clock edge while rst_n is still 0 by default
            self.clock.start()
            self.running = True
            await ClockCycles(self.dut.clk, 3)
        self.dut.rst_n.value = 0
        self.set(**{**DEFAULT, **cfg})
        self.goal = [0, 0]
        await ClockCycles(self.dut.clk, 3)
        await RisingEdge(self.dut.clk)
        self.dut.rst_n.value = 1

    async def cycles(self, n):
        await ClockCycles(self.dut.clk, n)

    async def until(self, what, limit, step=20):
        """wait until what() is true; cycles it took"""
        t = int(self.dut.cycle.value)
        for _ in range(0, limit, step):
            if what():
                return int(self.dut.cycle.value) - t
            await ClockCycles(self.dut.clk, step)
        raise AssertionError(f"not within {limit} cycles: {self.state()}")

    def state(self):
        return (f"states {self.get('state', 4)} causes {self.get('cause', 3)} sent {self.get('n_sent')} good {self.get('n_good')} "
                f"bad {self.get('n_bad')} gone {self.get('n_gone')} {self.counters()}")

    async def up(self, limit=20000):
        return await self.until(lambda: self.get("state", 4) == [ACTIVE, ACTIVE], limit)

    def push(self, n, **cfg):
        """n more flits in each direction"""
        for d, k in enumerate(pair(n)):
            self.goal[d] += k
        self.set(limit=self.goal, send=3, **cfg)

    def clean(self):
        assert self.get("n_bad") == [0, 0] and self.get("n_gone") == [0, 0], self.state()

    async def drain(self, limit=200000, step=20):
        """everything has to arrive"""
        t = await self.until(lambda: self.get("n_good") == self.goal, limit, step)
        self.clean()
        return t

    async def quiet(self):
        """until the last acknowledgements have gone out and the counters show it"""
        await ClockCycles(self.dut.clk, 60 + 2 * int(self.dut.cfg_lat.value))
        self.clean()
        c, sent = self.counters(), self.get("n_sent")
        assert [x["tx"] for x in c] == sent and [x["rx"] for x in c] == sent[::-1], self.state()
        return c

    async def stop_log(self):
        self.set(log=0)
        await ClockCycles(self.dut.clk, 3)


def write_plan(d, entries):
    """entries: {index of the flit taken by the PHY in direction d: (what, argument)}"""
    with open(f"{WORK}/plan{d}.hex", "w") as f:
        for i in sorted(entries):
            op, arg = entries[i]
            f.write(f"@{i:x}\n{(arg >> 8 & 31) << 11 | op << 8 | arg & 255:04x}\n")
        if not entries:
            f.write("0000\n")


def write_sb_plan(d, entries):
    """entries: {kind of message: (how many of those that side d sends after a reset are damaged, which bit)}"""
    with open(f"{WORK}/sb_plan{d}.hex", "w") as f:
        for kind in range(8):
            times, bit = entries.get(kind, (0, 0))
            f.write(f"{times << 8 | bit:04x}\n")


for _d in range(2):                                         # plan_on reads all four files
    write_sb_plan(_d, {})


def test(func):
    """a cocotb test with a Link"""
    async def run(dut):
        await func(Link(dut))
    run.__name__ = run.__qualname__ = func.__name__
    run.__module__ = func.__module__
    run.__doc__ = func.__doc__
    return cocotb.test()(run)
