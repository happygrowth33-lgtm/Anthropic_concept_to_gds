"""All channels of the die together, with the real link core and adapter; flash channels and PHYs are stand-ins. At the NPU's side stands the
open link core (run.py stack) or the compute die's own end of the link (run.py npu).

Every channel has a clock of its own, up to 2 % off the nominal 1 GHz (500 or 250 MHz with LCLK), so its rate differs as much.
"""
import json
import os
import resource
import time
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from host import CAUSE, DIE, GRADE_RATE, LCLK, REG_KEEP, RUNS, SC_OK, SLOW, Die


@cocotb.test()
async def test_stack(dut):
    """Power-up, registers before the main link is up, the rate of all channels, and three channels that are reset at the same
    time, each in another way, while the others work on."""
    die = Die(dut)
    rng, out, begun = die.rng, {}, time.time()
    full = (1 << die.n) - 1

    await die.start()
    dut.ref_half.value = 2500                               # 200 MHz: resets take half as long as at 100 MHz
    await die.pins_up()
    mark = [rng.getrandbits(32) for _ in die.all]           # only the sideband is alive
    assert await die.every(lambda c: die.wr(c, 0x018, mark[c])) == [(SC_OK, 0)] * die.n
    assert await die.every(lambda c: die.aon(0x018, c)) == mark, "a register of another channel"
    await die.volts_up()
    assert not die.one("ready")
    await die.pulse_bd()
    await die.every(die.host_up)
    await die.every(die.link_up)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    assert await die.aon(RUNS) == full and await die.aon(DIE) & 0x1F0011 == die.n << 16 | 0x11
    await die.every(die.enable)

    # flash faster than the link, whole pages, 12 reads under way per port
    dut.c_rate.value, dut.c_lat.value, dut.tr_mo.value, dut.tr_len.value, dut.tr_wr_pm.value = 8000, 100, 12, 64, 0
    ghz = [500 / die.get("l_half", c) for c in die.all]
    f = Path(os.environ["RESULTS"]) / "hbf_die_stack.json"

    def write(done):
        """What has been measured so far: a rate is on file also when a later part fails."""
        d = json.loads(f.read_text()) if f.exists() else {}
        d[os.environ["DIE_COMMAND"]] = {
            "sources": os.environ["DIE_SOURCES"], "test": "passed" if done else "not through",
            "clocks_GHz": [round(g, 3) for g in ghz], "data": "checked by the NPU ends", "flash_channels": "stand-in tb/hbf_die/channel_light.sv",
            "link_end_of_the_NPU": "rtl/link/npu_host.sv" if "run.py npu " in os.environ["DIE_COMMAND"] else "rtl/link/hbf_link_host.sv, the open core",
            "phy": "tb/hbf_die/phy_model.sv, 8 cycles each way", "wanted_GB_s": {"channel": GRADE_RATE - 1, "sum": GRADE_RATE * die.n}, **out,
            "simulation": {"memory_MB": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "minutes": round((time.time() - begun) / 60, 1)}}
        f.write_text(json.dumps(d, indent=1) + "\n")

    async def rate(us, name, leave_out=()):
        us = round(us * SLOW)
        n0 = [die.get("n_beats", c) for c in die.all]
        await Timer(us, "us")
        r = [(die.get("n_beats", c) - n) * 64 / (us * 1000) for c, n in zip(die.all, n0)]
        rest = [c for c in die.all if c not in leave_out]
        out[name] = {"sum_GB_s": round(sum(r[c] for c in rest), 1), "channels": len(rest), "lowest": round(min(r[c] for c in rest), 1),
                     "highest": round(max(r[c] for c in rest), 1), "lowest_at_1_GHz": round(min(r[c] / ghz[c] for c in rest), 1)}
        dut._log.info(f"{name}: {out[name]}")
        write(False)
        return r

    die.traffic(1)
    await Timer(round(1500 * SLOW), "ns")
    before = await rate(2, "reads of whole pages")
    assert min(before) >= GRADE_RATE - 1 and sum(before) >= GRADE_RATE * die.n, before

    who = dict(zip(rng.sample(list(die.all), min(3, die.n - 1)), rng.sample(range(3), 3)))      # channel: type of BUCR
    others = [c for c in die.all if c not in who]
    starts = [die.get("s_starts", c) for c in die.all]
    await die.every(die.drain, who)
    assert await die.every(lambda c: die.wr(c, REG_KEEP, mark[c], mmio=1), who) == [(SC_OK, 0)] * len(who)
    resets = cocotb.start_soon(die.every(lambda c: die.bucr(c, who[c]), who))
    during = await rate(3, f"{len(others)} channels while {len(who)} are reset, BUCR types {', '.join(f'{k:02b}' for k in who.values())}", who)
    assert all(during[c] > 0.97 * before[c] for c in others), during
    await resets
    assert [die.get("s_starts", c) for c in die.all] == [s + (who.get(c) == 2) for c, s in enumerate(starts)]
    assert await die.every(lambda c: die.aon(CAUSE, c), who) == [4 + k for k in who.values()]
    for c, kind in who.items():
        if kind == 2:
            await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
            await die.enable(c)
    assert await die.every(lambda c: die.rd(c, REG_KEEP, mmio=1), who) == [(SC_OK, mark[c]) for c in who]
    await die.every(lambda c: die.works(c, 200), who)
    await die.every(die.drain)
    assert all(die.get("n_lost", c) == 0 and die.get("n_refused", c) == 0 for c in die.all)
    die.quiet_check()
    write(True)
