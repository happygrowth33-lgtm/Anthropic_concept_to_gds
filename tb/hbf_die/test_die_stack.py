"""All channels of the die together (run.py stack), with the real link core and adapter; flash channels and PHYs are stand-ins.

Every channel has a clock of its own, up to 2 % off the nominal 1 GHz, so its rate differs as much.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from host import CAUSE, REG_KEEP, SC_OK, Die

SPEC = 192.0                                                # GB/s per channel, speed grade 3


@cocotb.test()
async def test_stack(dut):
    """Power-up, registers before the main link is up, the rate of all channels, and three channels that are reset at the same
    time, each in another way, while the others work on."""
    die = Die(dut)
    rng, out = die.rng, {}

    async def every(job, channels=die.all):
        """The same in many channels at once."""
        tasks = [cocotb.start_soon(job(c)) for c in channels]
        return [await t for t in tasks]

    await die.start()
    await die.pins_up()
    mark = [rng.getrandbits(32) for _ in die.all]           # only the sideband is alive
    assert await every(lambda c: die.wr(c, 0x018, mark[c])) == [(SC_OK, 0)] * die.n
    assert await every(lambda c: die.aon(0x018, c)) == mark, "a register of another channel"
    await die.volts_up()
    assert not die.one("ready")
    await die.pulse_bd()
    await every(die.host_up)
    await every(die.link_up)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    await every(die.enable)

    # flash faster than the link, whole pages, 60 reads under way per port
    dut.c_rate.value, dut.c_lat.value, dut.tr_mo.value, dut.tr_len.value, dut.tr_wr_pm.value = 8000, 100, 60, 64, 0
    ghz = [500 / die.get("l_half", c) for c in die.all]

    async def rate(us, name, leave_out=()):
        n0 = [die.get("n_beats", c) for c in die.all]
        await Timer(us, "us")
        r = [(die.get("n_beats", c) - n) * 64 / (us * 1000) for c, n in zip(die.all, n0)]
        rest = [c for c in die.all if c not in leave_out]
        out[name] = {"sum_GB_s": round(sum(r[c] for c in rest), 1), "channels": len(rest), "lowest": round(min(r[c] for c in rest), 1),
                     "highest": round(max(r[c] for c in rest), 1), "lowest_at_1_GHz": round(min(r[c] / ghz[c] for c in rest), 1)}
        dut._log.info(f"{name}: {out[name]}")
        return r

    die.traffic(1)
    await Timer(2, "us")
    before = await rate(3, "reads of whole pages")
    assert all(r / g >= SPEC - 1 for r, g in zip(before, ghz)), before

    who = dict(zip(rng.sample(list(die.all), min(3, die.n - 1)), rng.sample(range(3), 3)))      # channel: type of BUCR
    others = [c for c in die.all if c not in who]
    starts = [die.get("s_starts", c) for c in die.all]
    await every(die.drain, who)
    assert await every(lambda c: die.wr(c, REG_KEEP, mark[c], mmio=1), who) == [(SC_OK, 0)] * len(who)
    resets = cocotb.start_soon(every(lambda c: die.bucr(c, who[c]), who))
    during = await rate(3, f"{len(others)} channels while {len(who)} are reset, BUCR types {', '.join(f'{k:02b}' for k in who.values())}", who)
    assert all(during[c] > 0.97 * before[c] for c in others), during
    await resets
    assert [die.get("s_starts", c) for c in die.all] == [s + (who.get(c) == 2) for c, s in enumerate(starts)]
    assert await every(lambda c: die.aon(CAUSE, c), who) == [4 + k for k in who.values()]
    for c, kind in who.items():
        if kind == 2:
            await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
            await die.enable(c)
    assert await every(lambda c: die.rd(c, REG_KEEP, mmio=1), who) == [(SC_OK, mark[c]) for c in who]
    await every(lambda c: die.works(c, 200), who)
    await every(die.drain)
    assert all(die.get("n_lost", c) == 0 and die.get("n_refused", c) == 0 for c in die.all)
    die.quiet_check()
    f = Path(os.environ["RESULTS"]) / "hbf_die_stack.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    d[f"python tb/hbf_die/run.py stack {os.environ['DIE_PARAMS'].replace(',', ' ')}"] = {
        "clocks_GHz": [round(g, 3) for g in ghz], "data": "checked by the NPU ends", "flash_channels": "stand-in tb/hbf_die/channel_light.sv",
        "phy": "tb/hbf_die/phy_model.sv, 8 cycles each way", **out}
    f.write_text(json.dumps(d, indent=1) + "\n")
