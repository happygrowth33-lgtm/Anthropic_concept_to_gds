"""test_die_stack.test_stack with its own random numbers; when a link does not come back, everything that can be read is printed."""
import hashlib
import os
import random

import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

import test_die_stack
from host import LINK, Die

DIES = []


class Seen(Die):
    def __init__(self, dut):
        super().__init__(dut)
        DIES.append(self)


@cocotb.test()
async def test_stack(dut):
    s = int(os.environ["COCOTB_RANDOM_SEED"]) + int(hashlib.sha1("test_die_stack.test_stack".encode()).hexdigest(), 16)
    random.seed(s)
    cocotb.RANDOM_SEED = s
    test_die_stack.Die = Seen

    async def show(die, c, why):
        regs = [await die.aon(LINK + 4 * i, c) for i in range(8)]
        h = die.get("h_link", c)
        dut._log.info(f"DBG {get_sim_time('ns'):.0f} channel {c} {why}: base die 0x300.. " + " ".join(f"{r:x}" for r in regs)
                      + f"; NPU state {die.get('h_state', c):x} ready {die.get('h_ready', c)} down {die.get('h_down', c)} counters "
                      + " ".join(f"{h >> 32 * i & 0xFFFFFFFF:x}" for i in range(7)) + f"; phy {die.get('phy_state', c):x}")

    bucr = Seen.bucr

    async def watched(self, c, kind, **kw):
        dut._log.info(f"DBG {get_sim_time('ns'):.0f} channel {c} BUCR {kind:02b} starts, half period {self.get('l_half', c)}")
        async def follow():
            last = None
            for _ in range(4000):
                now = tuple(self.get(n, c) for n in ("h_state", "h_ready", "h_down", "h_error", "phy_state", "phy_mb_rst_n", "h_mb_rst_n",
                                                     "h_adp_on", "h_link_rst_n", "h_adp_rst_n"))
                if now != last:
                    dut._log.info(f"DBG {get_sim_time('ns'):.1f} channel {c}: state {now[0]:x} ready {now[1]} down {now[2]} error {now[3]} phy {now[4]:x} "
                                  f"mb_die {now[5]} mb_npu {now[6]} on {now[7]} link_rst_n {now[8]} adp_rst_n {now[9]}")
                    last = now
                await Timer(2, "ns")
        cocotb.start_soon(follow())
        await bucr(self, c, kind, **kw)
    Seen.bucr = watched

    f = test_die_stack.test_stack
    try:
        await getattr(f, "func", f)(dut)
    except AssertionError as e:
        die = DIES[-1]
        dut._log.info(f"DBG failed: {e}")
        for c in die.all:
            if not die.get("h_ready", c):
                await show(die, c, "at the failure")
                await Timer(2, "us")
                await show(die, c, "2 us later")
        raise
