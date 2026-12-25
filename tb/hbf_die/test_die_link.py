"""The die level with the real link core (run.py link): what the stand-in of test_die.py cannot show.

Reset of the adapter below a living link core (BUCR 00), sessions of the link core after resets and after a lost link,
64 single writes per unit, and the size of the receive buffers in the base die.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from host import BUCSTS, CAUSE, LINK, REG_KEEP, REG_PLAY, SC_OK, ST_ERROR, Die


@cocotb.test()
async def test_link_registers(dut):
    """Power-up, registers on both ways while traffic of all kinds runs."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    dut.tr_wr_pm.value = 300
    for length in (1, 7, 64):
        dut.tr_len.value = length
        for c in die.all:
            await die.works(c, 100)
            v = rng.getrandbits(32)
            assert (await die.main_reg(c, 1, REG_PLAY, v))[0] == 0
            assert await die.rd(c, REG_PLAY, mmio=1) == (SC_OK, v)
            assert (await die.wr(c, REG_PLAY, v ^ 0xFFFF, mmio=1))[0] == SC_OK
            assert await die.main_reg(c, 0, REG_PLAY) == (0, v ^ 0xFFFF)
    for c in die.all:
        await die.drain(c)
        assert die.get("n_refused", c) == 0 and die.get("n_lost", c) == 0
    die.quiet_check()


@cocotb.test()
async def test_link_bucr(dut):
    """The three kinds of BUCR; type 00 several times in a row, because the link core has to live on with its credits."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    dut.tr_wr_pm.value = 300
    for n, kind in enumerate((0, 0, 0, 1, 0, 2)):
        c = n % die.n
        dut.tr_len.value = rng.choice([1, 8, 64])
        await die.works(c, 200)
        await die.drain(c)
        await Timer(1, "us")
        keep, starts, lost = rng.getrandbits(32), die.get("s_starts", c), die.get("n_lost", c)
        assert (await die.wr(c, REG_KEEP, keep, mmio=1))[0] == SC_OK
        t0 = cocotb.utils.get_sim_time("ns")
        await die.bucr(c, kind, main=rng.random() < 0.5)
        dut._log.info(f"BUCR type {kind:02b}: {cocotb.utils.get_sim_time('ns') - t0:.0f} ns until the link is up again")
        assert await die.aon(CAUSE, c) == 4 + kind and die.get("s_starts", c) == starts + (kind == 2)
        if kind == 2:
            await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
            await die.enable(c)
        assert (await die.main_reg(c, 0, REG_KEEP)) == (0, keep)
        # more commands than there are credits: none may be missing
        await die.works(c, 400)
        await die.drain(c)
        assert die.get("n_lost", c) == lost
    die.quiet_check()


@cocotb.test()
async def test_link_error(dut):
    """LinkError and BUCR 01 / 10 with commands under way: a new session begins, the old one leaves nothing behind."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    dut.tr_wr_pm.value = 300
    for n, how in enumerate(("phy", "rough 1", "partner", "rough 2")):
        c = n % die.n
        await die.works(c, 100)
        lost = die.get("n_lost", c)
        if how == "phy":
            die.put("do_linkerror", 1, c)
            await Timer(5, "ns")
            die.put("do_linkerror", 0, c)
        elif how == "partner":
            await die.host_down(c)
        await Timer(2, "us")
        if "rough" in how:
            await die.bucr(c, int(how[-1]), main=rng.random() < 0.5)
        else:
            assert (await die.aon(LINK, c)) & 0xF == ST_ERROR
            assert (await die.rd(c, BUCSTS, mmio=1)) == (SC_OK, 1), "the channel lives on"
            await die.bucr(c, 1, recover=False)
            await Timer(rng.randint(1000, 8000), "ns")
            await die.host_down(c)
            await die.host_up(c)
            await die.link_up(c)
        assert die.get("n_lost", c) > lost
        if await die.aon(CAUSE, c) >= 6:
            await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
            await die.enable(c)
        await die.works(c, 300)
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_link_single_writes(dut):
    """Units of 4 KiB as 64 single writes that are answered together: one and two at a time per port come to an end."""
    die = Die(dut)
    await die.power_up()
    dut.c_unit.value = 1
    for units in (1, 2):
        dut.tr_units.value = units
        for c in die.all:
            t0, n0 = cocotb.utils.get_sim_time("ns"), die.get("n_wr", c)
            await die.works(c, 64 * 4 * units * 4, 60_000)
            await die.drain(c)
            n = die.get("n_wr", c) - n0
            dut._log.info(f"{units} units at a time per port: {n} single writes in {cocotb.utils.get_sim_time('ns') - t0:.0f} ns")
            assert die.get("n_refused", c) == 0
    die.quiet_check()


@cocotb.test()
async def test_link_rate(dut):
    """Sustained rates, and what the receive buffers of the base die allow through one port."""
    die = Die(dut)
    await die.start(skew=False)                             # 1 GHz, so bytes per cycle are GB/s
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    for c in die.all:
        await die.host_up(c)
        await die.link_up(c)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    for c in die.all:
        await die.enable(c)
    # the link is the limit, not the flash and not the number of commands under way
    dut.c_rate.value, dut.c_lat.value, dut.c_prog.value = 8000, 100, 20
    out = {}

    async def measure(name, ports, length, write, lat=8, warm=2, window=3):
        dut.cfg_lat.value = lat
        dut.tr_ports.value, dut.tr_len.value, dut.tr_wr_pm.value, dut.tr_mo.value = ports, length, 1000 if write else 0, 16 if length == 64 else 120
        # bursts have a random length up to tr_len; whole pages are always 64
        die.traffic(1)
        await Timer(warm, "us")
        count = (lambda c: die.get("s_beats", c)) if write else (lambda c: die.get("n_beats", c))
        n0 = [count(c) for c in die.all]
        await Timer(window, "us")
        rate = [(count(c) - n) * 64 / (window * 1000) for c, n in zip(die.all, n0)]
        for c in die.all:
            await die.drain(c)
        out[name] = round(min(rate), 1)
        dut._log.info(f"{name}: {', '.join(f'{r:.1f}' for r in rate)} GB/s")

    await measure("write pages, one port", 1, 64, True)
    await measure("write single beats, one port", 1, 1, True)
    await measure("read pages, four ports", 0, 64, False)
    await measure("read pages, one port", 1, 64, False)
    await measure("read single beats, one port", 1, 1, False)
    await measure("write pages, one port, 16 cycles each way in the PHYs", 1, 64, True, lat=16)
    await measure("write single beats, one port, 16 cycles each way in the PHYs", 1, 1, True, lat=16)
    await measure("write pages, four ports", 0, 64, True)
    await measure("read pages, four ports, 16 cycles each way in the PHYs", 0, 64, False, lat=16)
    die.quiet_check()
    f = Path(os.environ["RESULTS"]) / "hbf_die_rate.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    d[f"python tb/hbf_die/run.py {os.environ['DIE_KIND']} {os.environ['DIE_PARAMS'].replace(',', ' ')}"] = {"unit": "GB/s per channel, 1 GHz, 8 cycles each way in the PHYs unless said otherwise", **out}
    f.write_text(json.dumps(d, indent=1) + "\n")
    assert out["read pages, four ports"] >= 191, out
    assert out["write pages, one port"] >= 14 and out["write single beats, one port"] >= 14, out
