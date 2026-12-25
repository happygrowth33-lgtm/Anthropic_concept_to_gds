"""The complete base die (run.py whole): real flash channels, link cores and adapters in every channel; only the PHYs and the
core dies are models. Shows what the benches with stand-ins cannot: the real link core and the real flash channel together.
"""
import cocotb
from cocotb.triggers import Timer

from host import BUCSTS, CAUSE, SC_OK, Die

ORDERED = 3                                                             # tr_units: whole pages one after the other
SCRATCH = 0x3F8


@cocotb.test()
async def test_whole(dut):
    """Power-up, data through all channels at once, a BUCR of another type in up to three of them while the rest works on, and
    every page is still there."""
    die = Die(dut)
    d, rng = dut, die.rng
    await die.start()
    d.ref_half.value = 2500
    d.tr_units.value, d.tr_wr_pm.value, d.tr_mo.value, d.tr_len.value = ORDERED, 1000, 8, 64
    await die.pins_up()
    mark = [rng.getrandbits(32) for _ in die.all]                       # only the sideband is alive
    assert await die.every(lambda c: die.wr(c, 0x018, mark[c])) == [(SC_OK, 0)] * die.n
    assert await die.every(lambda c: die.aon(0x018, c)) == mark, "a register of another channel"
    await die.volts_up()
    await die.pulse_bd()
    await die.every(die.host_up)
    await die.every(die.link_up)
    assert not die.one("ready"), "READY before the channels have started"
    t = await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    dut._log.info(f"READY {t} ns after the links")
    assert await die.every(lambda c: die.main_reg(c, 0, BUCSTS)) == [(0, 1)] * die.n
    await die.every(die.enable)

    async def fill(c, pages):
        await die.works(c, pages, 1_000_000)
        await die.drain(c, 400_000)

    async def read(channels, count=60):
        d.tr_wr_pm.value = 0
        await die.every(lambda c: fill(c, count), channels)
        assert [die.get("n_refused", c) for c in die.all] == [0] * die.n, "a command was refused"

    await die.every(lambda c: fill(c, 24))
    await read(die.all)
    # traffic of both kinds in all channels; then some are reset, each in another way, and the others do not notice
    who = dict(zip(rng.sample(list(die.all), min(3, max(1, die.n - 1))), rng.sample(range(3), 3)))      # channel: type of BUCR
    others = [c for c in die.all if c not in who]
    starts = [die.get("s_starts", c) for c in die.all]
    dut._log.info(f"BUCR: {who}")
    assert await die.every(lambda c: die.wr(c, SCRATCH, mark[c], mmio=1), who) == [(SC_OK, 0)] * len(who)
    d.tr_wr_pm.value = 300
    for c in others:
        die.traffic(1, c)
    before = {c: die.get("n_rd", c) + die.get("n_wr", c) for c in others}
    await die.every(lambda c: die.bucr(c, who[c], main=bool(rng.getrandbits(1))), who)
    assert await die.every(lambda c: die.aon(CAUSE, c), who) == [4 + k for k in who.values()]
    assert die.one("ready"), "READY belongs to the stack and stays"
    for c, kind in who.items():
        assert die.get("s_starts", c) == starts[c] + (kind == 2)
        assert kind == 2 or await die.rd(c, SCRATCH, mmio=1) == (SC_OK, mark[c]), "a register of the channel is lost"
        if kind == 2:
            await die.until(lambda: die.get("s_run", c), 400_000, "the channel runs again")
            await die.enable(c)
    for c in others:
        await die.until(lambda: die.get("n_rd", c) + die.get("n_wr", c) > before[c] + 20, 400_000, f"channel {c} works on")
        assert die.get("s_starts", c) == starts[c] and die.get("n_lost", c) == 0
        await die.drain(c, 400_000)
    await read(die.all, 80)                                             # also what was written before the reset
    d.tr_wr_pm.value = 1000
    await die.every(lambda c: fill(c, 8))
    await read(die.all, 20)
    dut._log.info("pages written %s, reads %s" % ([die.get("n_wr", c) for c in die.all], [die.get("n_rd", c) for c in die.all]))
    die.quiet_check()
