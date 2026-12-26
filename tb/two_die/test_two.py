"""Both dies of one flash stack in one simulation (tb_two.sv, run.py): see README.md for what is real in it.

A test is a cold start of both dies, the experts written into the flash, and a scene. test_two_faults.py plays the same scenes with planted faults."""
import os

import cocotb
from cocotb.triggers import Timer
from streams import rng

from two import BUCR, CAUSE, COUNTERS, DOWN, ERROR, FROM_BASE, LINK, NCH, READY, RESET_KEY, STAT, Two, now, small

# Core dies that are fast. A cold start takes some 140 us all the same: the base die looks for a copy of its tables in 16 pages, 64 words of 119 ns each.
QUICK = dict(f_tr=200, f_tprog=300, f_ters=200)
# Wrong cells in the flash, pages whose read level has moved, core dies and a PHY that make the others wait.
WORN = dict(f_rber=int(1e-4 * 2**32), f_shift_pm=50, f_stall_pm=100, w_trdy_pm=50)
FLIPS = (1 << 32) // 100                                                # one flit of a hundred is damaged on the wires, in both directions


async def up(dut, stream, **wires):
    t = Two(dut)
    await t.begin(**wires)
    t.network(rng(stream, cocotb.RANDOM_SEED), **small())
    await t.cold_start()
    return t


# ---------------------------------------------------------------- scenes
async def layers(t):
    """Three layers of six experts, each fed with the sums of the one before."""
    await t.run()


async def errors(t):
    """The same with errors everywhere, now and then two damaged flits together, now and then a link that is trained anew."""
    for name, value in {**WORN, "w_err": FLIPS}.items():
        getattr(t.dut, name).value = value
    await t.every(lambda c: t.open_channel(c, retry_host=cocotb.RANDOM_SEED & 1))       # who repeats a read that failed: the base die, or the lane of the compute die

    async def trouble():
        while True:
            await Timer(t.rng.randrange(1000, 4000), "ns")
            c = t.rng.randrange(NCH)
            what = t.rng.choice(("bad_n", "bad_d", "do_retrain"))
            if what == "do_retrain":
                t.put(what, 1, c)
                await Timer(3, "ns")
                t.put(what, 0, c)
            else:
                t.turn(what, c)                                         # the next flit with something in it
    task = cocotb.start_soon(trouble())
    await t.run()
    task.cancel()
    for c in t.all:
        here = await t.counters(c)
        there = [await t.rd(c, LINK + 4 * k, mmio=0) for k in range(8)]
        t.log(f"channel {c}: compute die {here}; base die: wrong check sums {there[1]}, wrong numbers {there[2]}, repeats {there[3]}, retrains {there[4]}, "
              f"flits {there[6]} out, {there[7]} in; cells corrected in {t.get('n_fixed', c)} words, {t.get('n_uecc', c)} words not correctable at first, "
              f"{t.get('senses', c)} pages sensed, {t.get('n_refresh', c)} pages with advice to refresh")
        assert set(here) == set(COUNTERS) and here["crc errors"] and here["replays"] and there[1] and there[3] and here["retrains"], "nothing to repair on the wires"
        assert t.get("n_fixed", c) and t.get("n_uecc", c), "nothing to repair in the flash"


async def lost(t, how="link", warned=True, repaired=bool(os.environ.get("PATCH"))):
    """Pages of one channel are under way when its link ends (`how` = "link") or the channel is reset by the host ("channel").

    With the circuits as they are the lanes wait for ever, and only a reset of the whole engine helps. With a proposed repair (PATCH) the layers have to go on
    by themselves as soon as the link of the channel is back, and their sums have to be right."""
    dut, c = t.dut, t.rng.randrange(NCH)
    await t.quiet()
    assert not t.get("irq"), "an interrupt without a cause"
    dut.cfg_layers.value = t.n_layers

    async def all_layers():
        for i in range(t.n_layers):
            await t.layer(i, patience=300_000)
    task = cocotb.start_soon(all_layers())
    each = 256 * t.nf * sum(t.shape.pages)                              # words of a layer on a channel; the lanes are up to two layers ahead of the tiles
    goal = t.rng.randrange(each // 4, t.n_layers * each - each // 2)
    await t.until(lambda: t.get("n_words", c) >= goal and 64 * t.get("n_orders", c) > t.get("n_words", c), 100_000, "words from the lanes", 10)
    t0, at = now(), t.get("n_words", c)
    if how == "link":
        t.put("do_linkerror", 1, c)
        await Timer(3, "ns")
        t.put("do_linkerror", 0, c)
    else:
        await t.wr(c, BUCR, RESET_KEY | 2)
    await t.standstill(10_000)
    assert not task.done(), "the layers came to their end without the link"
    came, ordered = t.get("n_words", c), 64 * t.get("n_orders", c)
    s = await t.reg(c, STAT)
    t.log(f"channel {c}, {how}, STAT {s:#x}: {at} words had come when it happened, {came} of {ordered} ordered ones when nothing moved any more; "
          f"{t.get('n_done')} sums are out")
    assert s & (DOWN | ERROR) and not s & READY and t.get("irq"), f"the compute die has not noticed it: STAT {s:#x}, interrupt {t.get('irq')}"
    if how == "link":                                                   # a reset of the channel takes its mask of causes with it
        assert s & FROM_BASE, "no word of it from the base die"
        await t.quiet()
        assert t.get("irq"), "with the causes in the base die cleared the lost link raises no interrupt of its own"
    # the link alone
    ns, cause = await t.new_link(c, 1 if how == "link" else None)
    await t.standstill(20_000)
    s, more = await t.reg(c, STAT), t.get("n_words", c) - came
    t.log(f"channel {c}: link up again after {ns:.0f} ns, cause {cause:#x}, STAT {s:#x}; then {more} words came; causes of the interrupt {[hex(x) for x in await t.quiet()]}")
    assert cause == (5 if how == "link" else 6) and t.get("n_wrong") == 0 and not t.get("irq")
    if repaired:
        assert more and task.done(), "the lanes do not ask again for what the lost link has swallowed"
        await task                                                      # compares the sums
        t.check_words(t.n_layers)
        t.log(f"RESULT {how} of channel {c}, circuits with the proposal: the layers went on by themselves and all sums came out right")
        return
    assert not more, "the lanes went on by themselves: notes and README want a correction"
    task.cancel()
    # the documented way out: the lanes are reset with everything else on the compute die, and the step is repeated
    ns = await t.new_engine(warned)
    t.log(f"engine and both links again after {ns:.0f} ns, causes {[hex(await t.rd(i, CAUSE, mmio=0)) for i in t.all]}")
    await t.run()
    t.log(f"RESULT {how} of channel {c}: the engine stood still for ever with the link repaired alone; after a reset of the whole engine all layers came out right, "
          f"{(now() - t0) / 1000:.0f} us after the loss")


# ---------------------------------------------------------------- tests
@cocotb.test(timeout_time=3, timeout_unit="ms")
async def cold_start_and_layers(dut):
    """Both dies from no supply; the links come up by themselves, the base die says READY, the firmware opens the channels; experts are written into the
    flash through the compute die's end of the link; then the layers."""
    t = await up(dut, 700)
    await t.load()
    await layers(t)
    await Timer(1, "us")


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def layers_with_errors(dut):
    """Start, writing and layers with errors on the wires and in the flash."""
    t = await up(dut, 701, **QUICK | WORN)
    dut.w_err.value = FLIPS
    await t.load()
    await errors(t)


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def link_lost_under_reads(dut):
    """A LinkError on one channel in the middle of a layer."""
    t = await up(dut, 702, **QUICK)
    await t.load()
    await lost(t, "link", warned=bool(cocotb.RANDOM_SEED & 1))


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def channel_reset_under_reads(dut):
    """The host resets one channel of the base die (BUCR type 10) in the middle of a layer."""
    t = await up(dut, 703, **QUICK)
    await t.load()
    await lost(t, "channel", warned=not cocotb.RANDOM_SEED & 1)
