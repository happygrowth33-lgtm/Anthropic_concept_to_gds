"""The complete base die (run.py whole): real flash channels, link cores and adapters in every channel; only the PHYs and the
core dies are models. Shows what the benches with stand-ins cannot: the real link core and the real flash channel together.
"""
import cocotb
from cocotb.triggers import Timer

from host import BUCSTS, CAUSE, DIE, SC_OK, ST_ACTIVE, Die

ORDERED = 3                                                             # tr_units: whole pages one after the other
SCRATCH = 0x3F8


async def begin(die, skew=True):
    """From no supply to channels that take commands. Returns the mark that each channel got in its register for the host."""
    d, rng = die.dut, die.rng
    await die.start(skew=skew)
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
    d._log.info(f"READY {t} ns after the links")
    assert await die.every(lambda c: die.main_reg(c, 0, BUCSTS)) == [(0, 1)] * die.n
    await die.every(die.enable)
    return mark


async def fill(die, c, pages):
    await die.works(c, pages, 1_000_000)
    await die.drain(c, 400_000)


async def read(die, channels, count=60):
    die.dut.tr_wr_pm.value = 0
    old = [die.get("n_refused", c) for c in die.all]
    await die.every(lambda c: fill(die, c, count), channels)
    assert [die.get("n_refused", c) for c in die.all] == old, "a page cannot be read"


@cocotb.test()
async def test_whole(dut):
    """Power-up, data through all channels at once, a BUCR of another type in up to three of them while the rest works on, and
    every page is still there."""
    die = Die(dut)
    d, rng = dut, die.rng
    mark = await begin(die)
    await die.every(lambda c: fill(die, c, 24))
    await read(die, die.all)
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
    await read(die, die.all, 80)                                           # also what was written before the reset
    d.tr_wr_pm.value = 1000
    await die.every(lambda c: fill(die, c, 8))
    await read(die, die.all, 20)
    assert [die.get("n_refused", c) for c in die.all] == [0] * die.n, "a command was refused"
    dut._log.info("pages written %s, reads %s" % ([die.get("n_wr", c) for c in die.all], [die.get("n_rd", c) for c in die.all]))
    die.quiet_check()


@cocotb.test()
async def test_whole_severe(dut):
    """9.2, l. 4679 to 4684: in severe throttling the commands under way are answered, and then the base die gives the NPU no credit any
    more until CATTRIP falls; after that all of them come back. Counted in the headers of its flits, with an NPU that never stops asking."""
    die = Die(dut)
    await begin(die)
    now = lambda: cocotb.utils.get_sim_time("ns")
    given, sent = (lambda c: die.fields("n_crd", c)), (lambda c: die.fields("n_sent", c))      # write requests, read requests, write data
    answers = lambda c: die.get("n_rd", c) + die.get("n_wr", c) + die.get("n_refused", c)
    await die.every(lambda c: fill(die, c, 24))
    for turn in range(2):
        await Timer(5, "us")
        before = [(given(c), sent(c)) for c in die.all]
        dut.tr_wr_pm.value = 300
        await die.every(lambda c: die.works(c, 40, 1_000_000))
        dut.tj.value = 200                                              # 100 C
        await die.until(lambda: die.one("cattrip"), 20_000, "CATTRIP", 10)
        hot = now()
        seen = [(given(c), answers(c)) for c in die.all]
        last = [[hot, hot] for _ in die.all]                            # credit, answer
        while now() - max(max(x) for x in last) < 12_000:
            assert now() - hot < 400_000, "the ports are never closed"
            await Timer(50, "ns")
            for c in die.all:
                new = (given(c), answers(c))
                last[c] = [now() if a != b else t for a, b, t in zip(seen[c], new, last[c])]
                seen[c] = new
        dut._log.info("after CATTRIP: last credit, last answer " + ", ".join(f"{a - hot:.0f} ns, {b - hot:.0f} ns" for a, b in last))
        assert all(a <= b + 500 for a, b in last), "credits after the last answer"
        assert all(die.get("n_open", c) for c in die.all), "the NPU wants nothing any more: this shows nothing"
        await Timer(30, "us")
        assert [(given(c), answers(c)) for c in die.all] == seen, "a credit during severe throttling"
        assert all(die.get("h_state", c) == ST_ACTIVE for c in die.all) and await die.aon(DIE) >> 1 & 7 == 5
        dut.tj.value = 100
        cool = await die.until(lambda: not die.one("cattrip"), 20_000, "CATTRIP falls", 10)
        t = await die.until(lambda: all(given(c) != seen[c][0] for c in die.all), 20_000, "credits come again", 10)
        dut._log.info(f"CATTRIP falls {cool} ns after the temperature, credits come {t} ns later")
        await die.every(lambda c: die.works(c, 40, 1_000_000))
        await die.every(lambda c: die.drain(c, 1_000_000))
        await Timer(5, "us")
        for c, (g0, s0) in enumerate(before):
            g, s = ([b - a for a, b in zip(x, y)] for x, y in ((g0, given(c)), (s0, sent(c))))
            assert g == [3 * s[0], 3 * s[1], 14 * s[2]], f"channel {c}: {s} requests and beats sent, credits for {g} granules came back"
            assert die.get("n_lost", c) == 0
        await read(die, die.all)
    die.quiet_check()
