"""Many BUCR 01 one after the other in all channels, each at a time of its own, and the state of both ends when a link does not come back."""
import os
import random

import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

from host import LINK, Die

N = int(os.environ.get("N", 60))
KIND = int(os.environ.get("KIND", 1))
HALF = int(os.environ.get("HALF", 0))
LIMIT = int(os.environ.get("LIMIT", 12000))
EXTRA = int(os.environ.get("EXTRA", 0))         # ns: the NPU side comes back so much later at most


@cocotb.test()
async def test_many(dut):
    die = Die(dut)
    rng = die.rng
    await die.start()
    dut.ref_half.value = 2500
    if HALF:
        die.put("l_half", HALF)
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    await die.every(die.host_up)
    await die.every(die.link_up)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    log = dut._log.info
    bad = []

    async def show(c, why):
        regs = [await die.aon(LINK + 4 * i, c) for i in range(8)]
        h = die.get("h_link", c)
        log(f"DBG {get_sim_time('ns'):.0f} channel {c} {why}: base die 0x300.. " + " ".join(f"{r:x}" for r in regs)
            + f"; NPU state {die.get('h_state', c):x} ready {die.get('h_ready', c)} down {die.get('h_down', c)} counters "
            + " ".join(f"{h >> 32 * i & 0xFFFFFFFF:x}" for i in range(7)) + f"; phy {die.get('phy_state', c):x}")

    async def one(c):
        for i in range(N):
            await Timer(1 + rng.randrange(20_000), "ps")
            t = [get_sim_time("ns")]
            await die.bucr(c, KIND, recover=False)
            t.append(get_sim_time("ns"))
            die.put("h_adp_on", 0, c)
            await die.until(lambda: die.get("h_state", c) != 1, 50_000, "goes down", 20)
            t.append(get_sim_time("ns"))
            await die.host_down(c, KIND != 0)
            await Timer(1 + rng.randrange(EXTRA * 1000 + 1), "ps")
            await die.host_up(c, KIND != 0)
            t.append(get_sim_time("ns"))
            for _ in range(LIMIT // 10):
                if die.get("h_ready", c) and not die.get("h_down", c) and die.get("h_state", c) == 1:
                    break
                await Timer(10, "ns")
            else:
                log(f"DBG channel {c} round {i}: does not come back; times {[round(x, 3) for x in t]} half {die.get('l_half', c)}")
                await show(c, "failed")
                await Timer(1, "us")
                await show(c, "1 us later")
                bad.append((c, i))
                if len(bad) > 3:
                    return
        log(f"DBG channel {c}: {N} rounds done at {get_sim_time('ns'):.0f}")
    await die.every(one)
    log(f"DBG failed: {bad}")
    assert not bad
