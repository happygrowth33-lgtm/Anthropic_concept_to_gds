"""The die level with the real link core (run.py link and stack): what the stand-in of test_die.py cannot show.

Reset of the adapter below a living link core (BUCR 00), sessions of the link core after resets and after a lost link, starts
with the two ends far apart, 64 single writes per unit, and the size of the receive buffers in the base die. All channels work
at the same time.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from host import (AON, BUCR, BUCSTS, CAUSE, GRADE_RATE, LCLK, LINK, REG_KEEP, REG_PLAY, RESET_KEY, SC_OK, SLOW, ST_ACTIVE, ST_ERROR, VPR,
                  Die)

NPU_HOST = os.environ["DIE_COMMAND"].split("run.py ")[1].startswith("npu ")     # at the NPU's side stands the compute die's own end of the link


async def registers(die, c):
    """A register of the channel on both ways."""
    v = die.rng.getrandbits(32)
    assert (await die.main_reg(c, 1, REG_PLAY, v))[0] == 0
    assert await die.rd(c, REG_PLAY, mmio=1) == (SC_OK, v)
    assert (await die.wr(c, REG_PLAY, v ^ 0xFFFF, mmio=1))[0] == SC_OK
    assert await die.main_reg(c, 0, REG_PLAY) == (0, v ^ 0xFFFF)


@cocotb.test()
async def test_link_bucr(dut):
    """The three kinds of BUCR; type 00 several times in a row, because the link core has to live on with its credits."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    dut.tr_wr_pm.value = 300

    async def one(c):
        for kind in ((0, 0, 1), (0, 2, 0))[c % 2]:
            await die.works(c, 100)
            await registers(die, c)
            await die.drain(c)
            await Timer(500, "ns")
            keep, starts, lost = rng.getrandbits(32), die.get("s_starts", c), die.get("n_lost", c)
            assert (await die.wr(c, REG_KEEP, keep, mmio=1))[0] == SC_OK
            t0 = cocotb.utils.get_sim_time("ns")
            await die.bucr(c, kind, main=rng.random() < 0.5)
            dut._log.info(f"channel {c}: BUCR type {kind:02b}: {cocotb.utils.get_sim_time('ns') - t0:.0f} ns until the link is up again")
            assert await die.aon(CAUSE, c) == 4 + kind and die.get("s_starts", c) == starts + (kind == 2)
            if kind == 2:
                await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
                await die.enable(c)
            assert (await die.main_reg(c, 0, REG_KEEP)) == (0, keep)
            # more commands than there are credits: none may be missing
            await die.works(c, 300)
            await die.drain(c)
            assert die.get("n_lost", c) == lost and die.get("n_refused", c) == 0
    dut.tr_len.value = 16
    await die.every(one)
    die.quiet_check()


@cocotb.test()
async def test_link_error(dut):
    """LinkError and BUCR 01 / 10 with commands under way: a new session begins, the old one leaves nothing behind."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    dut.tr_wr_pm.value = 300

    async def one(c):
        for how in (("phy", "rough 1"), ("rough 2", "partner"))[c % 2]:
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
                await Timer(rng.randint(1000, 6000), "ns")
                await die.host_down(c)
                await die.host_up(c)
                await die.link_up(c)
            assert die.get("n_lost", c) > lost
            if await die.aon(CAUSE, c) >= 6:
                await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
                await die.enable(c)
            await die.works(c, 300)
            await die.drain(c)
            await registers(die, c)
    await die.every(one)
    die.quiet_check()


@cocotb.test()
async def test_link_start(dut):
    """Some 64 starts of a link and none may hang: after BUCR 01 and 10 and after a loss of the supplies, each with another clock, the NPU's
    end before or after the base die's, while the host reads registers over the sideband. These packets hold up the messages of the
    adapters, so that now one end and now the other is Active first and sends flits to an end that is not Active yet."""
    die = Die(dut)
    watch = Path(os.environ["WORK"]) / "starts.txt"         # start_watch.sv adds a line for every start, at both ends
    await die.power_up()
    rng, busy, done = die.rng, set(die.all), {}
    dut.tr_len.value, dut.tr_wr_pm.value, dut.c_lat.value = 4, 300, 50
    watch.write_text("")

    def clock(c):
        """Half a period of 490 to 510 ps at 1 GHz: the clocks of all channels of test_stack are among them."""
        die.put("l_half", round(rng.randint(490, 510) * SLOW), c)

    async def read(c):
        while c in busy:
            assert await die.aon(VPR, c) == AON[VPR][0]
            await Timer(rng.randint(1, round(400 * SLOW)), "ns")

    async def alive(c, how):
        await die.link_up(c)
        await die.works(c, 4)
        await die.drain(c)
        done[how] = done.get(how, 0) + 1

    async def own_end(c, late):
        """The NPU's end comes up, at once or when the base die waits for it."""
        await Timer(rng.randint(1, late if rng.random() < 0.3 else 50), "ns")
        await die.host_up(c)

    async def resets(c, times):
        for kind in rng.choices((1, 2), (4, 1), k=times):
            sc, _ = await die.wr(c, BUCR, RESET_KEY | kind, mmio=1)
            assert sc == SC_OK, f"BUCR over the sideband: status {sc}"
            die.put("h_adp_on", 0, c)
            await die.until(lambda: die.get("h_state", c) != ST_ACTIVE, 50_000, f"channel {c} of the base die goes down", 20)
            await die.host_down(c)
            clock(c)
            await own_end(c, 2500)
            await die.link_up(c)
            if kind == 2:
                await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
                await die.enable(c)
            await alive(c, f"BUCR {kind:02b}")

    async def supplies():
        dut.resetbd_n.value, dut.vdd_ok.value = 0, 0
        await die.until(lambda: die.one("phy_mb_rst_n") == 0, 3000, "no supplies, but a channel is not held")
        await die.every(die.host_down)
        await Timer(rng.randint(100, 1500), "ns")
        dut.ref_half.value = 2500 if LCLK < 1000 else rng.choice((2500, 3123, 5000))
        for c in die.all:
            clock(c)
        dut.resetbd_n.value = 1
        await die.volts_up()
        ends = [cocotb.start_soon(own_end(c, 4000)) for c in die.all]
        await die.pulse_bd(rng.randint(1000, 1500))
        for t in ends:
            await t
        await die.every(die.link_up)
        await die.until(lambda: die.one("ready"), 60_000, "READY")
        await die.every(die.enable)
        await die.every(lambda c: alive(c, "power-up"))

    readers = [cocotb.start_soon(read(c)) for c in die.all]
    for _ in range(4):
        await die.every(lambda c: resets(c, max(1, 16 // die.n - 1)))
        await supplies()
    busy.clear()
    for t in readers:
        await t
    die.quiet_check()

    # which end was first
    lines, out = [line.split() for line in watch.read_text().splitlines()], {"starts": done}
    for end, name in (("0", "base die"), ("1", "NPU")):
        came = [int(cycles) for e, cycles, _ in lines if e == end]
        assert len(came) == sum(done.values()), f"{name}: {len(came)} starts seen, {done} made"
        out[name] = {"first flit came before Active": sum(n <= 0 for n in came), "after it": sum(n > 0 for n in came),
                     "cycles after Active": [min(came), max(came)]}
    dut._log.info(f"starts of links: {out}")
    f = Path(os.environ["RESULTS"]) / "hbf_die_starts.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    e = d.get(os.environ["DIE_COMMAND"], {})
    if e.get("sources") != os.environ["DIE_SOURCES"]:
        e = {"sources": os.environ["DIE_SOURCES"], "note": "a seed stands here when all its links have started and answered commands", "seeds": {}}
    e["seeds"][os.environ["DIE_SEED"]] = out
    runs = list(e["seeds"].values())
    e["all"] = {"starts": sum(sum(r["starts"].values()) for r in runs),
                **{f"{end}: {what}": sum(r[end][what] for r in runs) for end in ("base die", "NPU")
                   for what in ("first flit came before Active", "after it")}}
    d[os.environ["DIE_COMMAND"]] = e
    f.write_text(json.dumps(d, indent=1) + "\n")


@cocotb.test()
async def test_link_single_writes(dut):
    """Units of 4 KiB as 64 single writes that are answered together: one and two at a time per port come to an end."""
    die = Die(dut)
    await die.power_up()
    dut.c_unit.value = 1

    async def one(c):
        t0, n0 = cocotb.utils.get_sim_time("ns"), die.get("n_wr", c)
        await die.works(c, 64 * 4 * units * 3, 60_000)
        await die.drain(c)
        n, ns = die.get("n_wr", c) - n0, cocotb.utils.get_sim_time("ns") - t0
        dut._log.info(f"channel {c}, {units} units at a time per port: {n} single writes in {ns:.0f} ns")
        assert die.get("n_refused", c) == 0
    for units in (1, 2):
        dut.tr_units.value = units
        await die.every(one)
    die.quiet_check()


@cocotb.test()
async def test_link_rate(dut):
    """Sustained rates, and what the receive buffers of the base die allow through one port."""
    die = Die(dut)
    await die.start(skew=False)                             # at 1 GHz bytes per cycle are GB/s
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    await die.every(die.host_up)
    await die.every(die.link_up)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    await die.every(die.enable)
    # the link is the limit, not the flash and not the number of commands under way
    dut.c_rate.value, dut.c_lat.value, dut.c_prog.value = 8000, 100, 20
    out = {}

    async def measure(name, ports, length, write, lat=8, warm=1500, window=2000):
        dut.cfg_lat.value = lat
        dut.tr_ports.value, dut.tr_len.value, dut.tr_wr_pm.value, dut.tr_mo.value = ports, length, 1000 if write else 0, 16 if length == 64 else 120
        # bursts have a random length up to tr_len; whole pages are always 64
        die.traffic(1)
        warm, window = round(warm * SLOW), round(window * SLOW)
        await Timer(warm, "ns")
        count = (lambda c: die.get("s_beats", c)) if write else (lambda c: die.get("n_beats", c))
        n0 = [count(c) for c in die.all]
        await Timer(window, "ns")
        rate = [(count(c) - n) * 64 / window for c, n in zip(die.all, n0)]
        await die.every(die.drain)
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
    d[os.environ["DIE_COMMAND"]] = {"unit": f"GB/s per channel, {LCLK} MHz, 8 cycles each way in the PHYs unless said otherwise", **out}
    f.write_text(json.dumps(d, indent=1) + "\n")
    assert out["read pages, four ports"] >= GRADE_RATE, out
    # Writes: the buffers of the base die are chosen for 14 GB/s through one port, twice what the flash of a channel can program. The compute die's own end
    # (run.py npu) brings 128 bits per cycle and port, one word for an address and four for a beat: 64 bytes in 5 cycles, a page in 257, and no more.
    for name, beats in (("write pages, one port", 64), ("write single beats, one port", 1)):
        most = 64 * beats / (1 + 4 * beats) if NPU_HOST else 64
        assert out[name] >= min(14, 0.98 * most) / SLOW, f"{name}: {out}"
