"""Functional tests of the HBF link: NPU end, die-to-die model, base-die end.

Every test ends in link_lib.check (requests, data, responses, order, compared on
both sides of the link and against the contents of the addressed memory) and
check_credits (read from the flits).
"""
import os

import cocotb
import numpy as np
from cocotb.triggers import RisingEdge, Timer

from link_lib import *

WITH_REGISTERS = [1] if os.environ.get("HOST") == "model" else [0, 1]      # sides, 0: the NPU's
HIGH = 1 << 35                                      # writes stay in the upper half, reads below


def random_cmds(rng, n, high=False, gap=0, single=0.3):
    """Any ID, any user bits, any length that stays inside a 4 KiB page."""
    page = rng.integers(0, 1 << 23, n).astype(np.uint64)
    first = rng.integers(0, 64, n)
    length = np.where(rng.random(n) < single, 0, rng.integers(0, 64, n))
    whole = rng.random(n) < 0.3
    first, length = np.where(whole, 0, first), np.where(whole, 63, length)
    length = np.minimum(length, 63 - first)
    return cmds(n, gap=rng.integers(0, gap + 1, n), id=rng.integers(0, 1 << 14, n), user=rng.integers(0, 512, n), len=length,
                addr=page * np.uint64(4096) + first.astype(np.uint64) * np.uint64(64) + np.uint64(HIGH if high else 0))


@cocotb.test()
@cocotb.parametrize(late=[0, 1])
async def bring_up(dut, late):
    """No die says ready before it has heard from the other one, whose flits come before the own FDI is Active; early requests wait and are not lost."""
    lat = 30
    await reset(dut, wait_up=False, cfg_lat=lat, cfg_skew=100, cfg_late=late, cfg_fill=1)
    ar = [pages(8, p) for p in range(4)]
    none = [cmds(0)] * 4
    since = await start(dut, ar, none)
    ready, talks = {}, {}                               # first cycle in which a side says ready, sends a flit
    for t in range(3000):
        await RisingEdge(dut.clk)
        for s in range(2):
            if (int(dut.link_ready.value) >> s) & 1:
                ready.setdefault(s, t)
            if int(dut.n_flits[s].value):
                talks.setdefault(s, t)
        if len(ready) == 2:
            break
    for s in range(2):
        assert s in ready and 1 - s in talks and ready[s] > talks[1 - s] + lat, f"ready {ready}, first flits {talks}"
    await finish(dut, ar, none)
    log = await logs(dut, since)
    check(log, ar, none)
    check_credits(log)
    assert not int(dut.err_seen.value)
    for side in WITH_REGISTERS:
        assert await csr(dut, side, 0x00) == 0x00010000, "version register"
        for p in range(4):
            assert await csr(dut, side, 0x20 + 0x18 * p) == 0xFFFF, "burst limits"
        assert await csr(dut, side, 0x04) == 0x800 | DEPTH["CREDIT_GAP"] << 12, "flit mode"
        init = await csr(dut, side, 0x08)
        assert init & 0b1100 == 0b0100, f"side {side} is not activated: {init:x}"
        # what software writes is kept, but not where it would hide errors (interrupt masks) or hold requests (check of response IDs)
        for addr in [0x0C] + [0x34 + 0x18 * p for p in range(4)]:
            await csr(dut, side, addr, 0x4007FC)
            assert await csr(dut, side, addr) == 0, f"software has changed register {addr:#x}"
        await csr(dut, side, 0x1C, 0x50003)         # a timer that is not used
        assert await csr(dut, side, 0x1C) == 0x50003


@cocotb.test()
async def starts(dut):
    """300 starts: either side up to 80 cycles late, so that the first flits come before or after the own FDI is Active, wires of 1 to 60
    cycles, with and without empty flits in the idle cycles. Every tenth time some pages are read as well."""
    rng = np.random.default_rng(16)
    for n in range(300):
        case = dict(cfg_lat=int(rng.integers(1, 61)), cfg_skew=int(rng.integers(0, 81)), cfg_late=int(rng.integers(2)), cfg_fill=int(rng.integers(2)))
        try:
            await reset(dut, **case)
            if n % 10 == 0:
                check(*await play(dut, [pages(2, p) for p in range(4)]))
        except AssertionError as e:
            raise AssertionError(f"start {n}, {case}: {e}") from None
        assert not int(dut.err_seen.value) and not int(dut.link_down.value)


@cocotb.test(skip=WITH_REGISTERS != [0, 1])
async def second_session(dut):
    """Software ends the session at both ends and starts another one, four times, with empty flits all the time."""
    await reset(dut, cfg_lat=20, cfg_fill=1)
    rng = np.random.default_rng(17)
    for n in range(4):
        check(*await play(dut, [random_cmds(rng, 40) for p in range(4)], [random_cmds(rng, 20, high=True) for p in range(4)]))
        for what, order, bit in (("stopped", 2, 3), ("activated", 1, 2)):
            for side in (n % 2, 1 - n % 2):
                await csr(dut, side, 0x08, order)
            for side in (0, 1):
                for _ in range(300):
                    if await csr(dut, side, 0x08) >> bit & 1:
                        break
                else:
                    assert False, f"session {n}: side {side} is not {what}: {await csr(dut, side, 0x08):x}"
    check(*await play(dut, [pages(10, p) for p in range(4)]))
    assert not int(dut.err_seen.value) and int(dut.link_ready.value) == 3


@cocotb.test()
async def registers_before_the_link(dut):
    """The other die never answers: software can still read why, and nothing is taken from the AXI ports."""
    await reset(dut, wait_up=False, cfg_skew=255, cfg_lat=255)
    first = WITH_REGISTERS[0]
    assert await csr(dut, first, 0x00) == 0x00010000
    assert await csr(dut, first, 0x08) & 0b100 == 0 and int(dut.link_ready.value) == 0, "read too late to prove anything"
    assert await csr(dut, 1, 0x38) == 0xFFFF
    for _ in range(3000):
        await RisingEdge(dut.clk)
        if int(dut.link_ready.value) == 3:
            break
    assert int(dut.link_ready.value) == 3, "the register accesses kept the link from coming up"


@cocotb.test()
async def pages_out_of_order(dut):
    """Page bursts as hbf_rd_lane sends them, mixed beat by beat. Four slots share the low ten ID bits."""
    await reset(dut, cfg_ilv=8, cfg_mlat=40, cfg_mjit=200, cfg_meta=1)
    log, ar, aw = await play(dut, [pages(96, p, user=0b000000100) for p in range(4)])
    check(log, ar, aw, meta_on=True)
    check_credits(log)
    low = port(log.d_r, 0)["id"] & 0x3FF
    assert (low[1:] == low[:-1]).mean() < 0.9, "the test did not mix the beats"


@cocotb.test()
async def equal_low_ids(dut):
    """Requests that differ only in the four ID bits the core does not know, answered in any order."""
    await reset(dut, cfg_ilv=16, cfg_mlat=5, cfg_mjit=100, cfg_meta=1)
    rng = np.random.default_rng(1)
    ar = [random_cmds(rng, 200, single=0.5) for _ in range(4)]
    for c in ar:
        c["id"] = ((np.arange(200) % 16) << 10) | 0x155
    log, ar, aw = await play(dut, ar)
    check(log, ar, aw, meta_on=True)
    r = port(log.h_r, 0)
    assert (np.diff(r["id"][r["last"] == 1].astype(int)) < 0).sum() > 30, "the test did not overtake"


@cocotb.test()
async def same_id_in_order(dut):
    """Many requests with one ID come back in the order they were sent."""
    await reset(dut, cfg_ilv=8, cfg_same_id=1, cfg_mlat=10, cfg_mjit=60, cfg_meta=1)
    rng = np.random.default_rng(2)
    ar = [random_cmds(rng, 150) for _ in range(4)]
    for c in ar:
        c["id"] = rng.integers(0, 3, 150) * 0x1041
    log, ar, aw = await play(dut, ar)
    check(log, ar, aw, meta_on=True)


@cocotb.test()
async def deep_memory(dut):
    """A slow memory: all 64 page slots of a lane are in service at the base die at the same time."""
    await reset(dut, cfg_mlat=1500, cfg_ilv=8, cfg_mjit=100, cfg_max_rd=1000, cfg_same_id=1)       # the NPU asks for more than that
    log, ar, aw = await play(dut, [pages(150, p) for p in range(4)])
    check(log, ar, aw)
    for p in range(4):
        first = port(log.d_r, p)["t"][0]
        n = int((port(log.d_ar, p)["t"] < first).sum())
        assert n == 64, f"port {p}: {n} reads in service at the base die"


@cocotb.test()
async def page_in_single_writes(dut):
    """One page per port, written line by line, and not one answer before its last line is there: 64 open writes per port.

    Software has tried to switch on the core's check of response IDs, which would hold the 33rd write at the NPU."""
    await reset(dut, cfg_mlat=5000)
    for side in WITH_REGISTERS:
        for p in range(4):
            await csr(dut, side, 0x34 + 0x18 * p, 1 << 22)
    ar, aw = [cmds(0)] * 4, [singles(64, p, first=HIGH >> 14) for p in range(4)]
    since = await start(dut, ar, aw)
    await finish(dut, ar, aw, quiet=12000)
    log = await logs(dut, since)
    check(log, ar, aw)
    check_credits(log)
    for p in range(4):
        first = port(log.d_b, p)["t"][0]
        n = [int((port(x, p)["t"] < first).sum()) for x in (log.d_aw, log.d_w)]
        assert n == [64, 64], f"port {p}: {n} addresses and lines at the base die before the first answer"
    assert not int(dut.err_seen.value)


@cocotb.test()
async def many_open_writes(dut):
    """200 single writes to four pages in turns through one port, and nothing is answered before all have arrived.

    hbf_wr_core answers a write only when its page is complete, so the link must not limit the open ones: with a limit of
    128 the four pages of 64 lines would never fill up."""
    n = 200
    await reset(dut, cfg_mlat=2500, cfg_max_wr=1000)
    k = np.arange(n)
    aw = [cmds(n if p == 1 else 0) for p in range(4)]
    aw[1]["id"] = ((k % 4) << 6) | (k // 4)
    aw[1]["addr"] = HIGH + (k % 4).astype(np.uint64) * np.uint64(4096) + (k // 4).astype(np.uint64) * np.uint64(64)
    since = await start(dut, [cmds(0)] * 4, aw)
    await finish(dut, [cmds(0)] * 4, aw, quiet=6000)
    log = await logs(dut, since)
    check(log, [cmds(0)] * 4, aw)
    check_credits(log)
    first = log.d_b["t"][0]
    assert int((log.d_aw["t"] < first).sum()) == n and int((log.d_w["t"] < first).sum()) == n, "not all writes were open at once"


async def random_run(dut, seed, n=220, **kw):
    rng = np.random.default_rng(seed)
    await reset(dut, cfg_meta=1, cfg_ilv=6, cfg_mlat=20, cfg_mjit=80, **kw)
    ar = [random_cmds(rng, n, gap=int(rng.integers(0, 12))) for _ in range(4)]
    aw = [random_cmds(rng, n // 2, high=True, gap=int(rng.integers(0, 24))) for _ in range(4)]
    log, ar, aw = await play(dut, ar, aw)
    check(log, ar, aw, meta_on=True)
    check_credits(log)
    assert not int(dut.err_seen.value), "the core reported an error"
    return log


@cocotb.test()
async def random_free(dut):
    """Reads and writes at random, nobody waits."""
    await random_run(dut, 10)


@cocotb.test()
async def random_stalls(dut):
    """The same with every ready and valid coming and going."""
    await random_run(dut, 11, hr_pm=300, dq_pm=300, cfg_idle_pm=300, cfg_trdy_pm=200, cfg_w_lead=3)


@cocotb.test()
async def random_slow_npu(dut):
    """Read data and responses are hardly taken: the buffers fill up, the credits run out."""
    log = await random_run(dut, 12, n=120, hr_pm=[850, 0, 850, 500])


@cocotb.test()
async def responses_wait(dut):
    """The NPU takes no response for a while: no more of them leave the base die than the NPU has places for."""
    await reset(dut, cfg_mlat=5, cfg_ilv=2, cfg_max_wr=1000, b_pm=1000)
    ar, aw = [cmds(0)] * 4, [singles(150, p, first=HIGH >> 14) for p in range(4)]
    since = await start(dut, ar, aw)
    await Timer(1500, "ns")
    assert max(int(dut.n_b[p].value) for p in range(4)) == 0, "the test did not hold anything back"
    await configure(dut, b_pm=0)
    await finish(dut, ar, aw)
    log = await logs(dut, since)
    check(log, ar, aw)
    check_credits(log)


@cocotb.test()
async def random_slow_die(dut):
    """The base die hardly takes requests."""
    await random_run(dut, 13, n=120, dq_pm=[850, 0, 500, 850], cfg_w_lead=4)


@cocotb.test()
async def write_then_read(dut):
    """Pages and single lines written, answered, then read back over other ports."""
    await reset(dut, cfg_ilv=4, cfg_mlat=20, cfg_mjit=30, cfg_w_lead=2)
    aw = [np.concatenate([pages(20, p, first=(HIGH >> 14) + 100), singles(128, p, first=(HIGH >> 14) + 900)]) for p in range(4)]
    log, _, _ = await play(dut, None, aw)
    check(log, [cmds(0)] * 4, aw)
    lines = np.concatenate([(c["addr"][:, None] // np.uint64(64) + np.arange(64, dtype=np.uint64)[None])[
        np.arange(64)[None] <= c["len"][:, None]] for c in aw])
    ar = [aw[(p + 1) % 4].copy() for p in range(4)]
    log, ar, aw = await play(dut, ar)
    check(log, ar, aw, written=lines)
    check_credits(log)


@cocotb.test()
async def blocked_port(dut):
    """One port stops taking read data, another one's requests are not taken: the other two do not notice."""
    await reset(dut, cfg_mlat=10)
    n = 120
    ar = [pages(n, p) for p in range(4)]
    aw = [pages(6, p, first=HIGH >> 14) for p in range(4)]
    await configure(dut, hr_pm=[1000, 0, 0, 0], dq_pm=[0, 1000, 0, 0])
    since = await start(dut, ar, aw)
    await finish(dut, ar, aw, ports=(2, 3))
    stuck = [int(dut.n_r[p].value) for p in range(4)]
    assert stuck[0] == 0 and stuck[1] == 0, "the test did not block the ports"
    await configure(dut, hr_pm=0, dq_pm=0)
    await finish(dut, ar, aw)
    log = await logs(dut, since)
    check(log, ar, aw)
    check_credits(log)
    free = [port(log.h_r, p) for p in (2, 3)]
    rate = sum(len(d["t"]) for d in free) * 64 / (max(d["t"][-1] for d in free) - min(d["t"][0] for d in free))
    dut._log.info(f"two free ports next to two blocked ones: {rate:.1f} bytes per cycle")
    assert rate > 120, f"the free ports were slowed down: {rate:.1f} of 128 bytes per cycle"


@cocotb.test()
@cocotb.parametrize(stuck=["ar_pm", "r_pm", "aw_pm", "w_pm", "b_pm"])
async def blocked_channel(dut, stuck):
    """One channel of all four ports stands still: reads pass stuck writes, writes pass stuck reads."""
    await reset(dut, cfg_mlat=10, cfg_max_wr=16, **{stuck: 1000})
    ar = [pages(30, p) for p in range(4)]
    aw = [pages(30, p, first=HIGH >> 14) for p in range(4)]
    reads = stuck in ("aw_pm", "w_pm", "b_pm")
    since = await start(dut, ar, aw)
    await finish(dut, ar, aw, reads=reads, writes=not reads)
    other = [int((dut.n_b if reads else dut.n_r)[p].value) for p in range(4)]
    assert max(other) == 0, f"the test did not block anything: {other}"
    await configure(dut, **{stuck: 0})
    await finish(dut, ar, aw)
    log = await logs(dut, since)
    check(log, ar, aw)
    check_credits(log)


@cocotb.test()
async def lost_flits(dut):
    """One flit in 60 arrives broken and is repeated."""
    log = await random_run(dut, 14, cfg_err=(1 << 32) // 60, hr_pm=100, dq_pm=100)
    n = [int(dut.n_replays[d].value) for d in range(2)]
    assert min(n) > 5, f"too few losses to prove anything: {n}"


@cocotb.test()
async def lost_flits_full_rate(dut):
    """The same with page bursts at full rate."""
    await reset(dut, cfg_err=(1 << 32) // 100, cfg_mlat=10)
    log, ar, aw = await play(dut, [pages(60, p) for p in range(4)])
    check(log, ar, aw)
    check_credits(log)
    assert int(dut.n_replays[1].value) > 10


@cocotb.test()
async def retrain(dut):
    """The PHY trains again in the middle of the traffic, twice."""
    await reset(dut, cfg_mlat=10, cfg_meta=1, cfg_ilv=4, cfg_mjit=50)
    rng = np.random.default_rng(15)
    ar = [np.concatenate([pages(40, p), random_cmds(rng, 60)]) for p in range(4)]
    aw = [random_cmds(rng, 60, high=True) for p in range(4)]
    since = await start(dut, ar, aw)
    for _ in range(2):
        await Timer(700, "ns")
        assert int(dut.fdi_active.value)
        dut.do_retrain.value = 1
        await RisingEdge(dut.clk)
        dut.do_retrain.value = 0
        for _ in range(500):
            await RisingEdge(dut.clk)
            if not int(dut.fdi_active.value):
                break
        else:
            assert False, "the link never left Active"
        assert int(dut.link_ready.value) == 3, "a retrain must not end the session"
    await finish(dut, ar, aw)
    log = await logs(dut, since)
    check(log, ar, aw, meta_on=True)
    check_credits(log)
    assert not int(dut.link_down.value) and not int(dut.err_seen.value)


@cocotb.test()
@cocotb.parametrize(state=[10, 9, 12, 0])
async def link_lost(dut, state):
    """A dead link is reported on both dies within four cycles and stays reported, whatever software has written; a reset brings it back.

    The FDI shows LinkError, LinkReset, Disabled or Reset."""
    await reset(dut, cfg_mlat=10, cfg_lost=state)
    for side in WITH_REGISTERS:
        await csr(dut, side, 0x0C, 0x7FC)           # all interrupts of the core masked, if it could
    ar, none = [pages(100, p) for p in range(4)], [cmds(0)] * 4
    await start(dut, ar, none)
    await Timer(500, "ns")
    dut.do_linkerror.value = 1
    await RisingEdge(dut.clk)
    dut.do_linkerror.value = 0
    for _ in range(5):                              # one of them until the FDI shows it
        await RisingEdge(dut.clk)
    assert int(dut.link_down.value) == 3 and int(dut.link_ready.value) == 0, f"down {dut.link_down.value}, ready {dut.link_ready.value}"
    await Timer(500, "ns")
    assert int(dut.link_down.value) == 3 and int(dut.link_ready.value) == 0
    await reset(dut, cfg_mlat=10)
    assert int(dut.link_down.value) == 0
    log, ar, aw = await play(dut, [pages(10, p) for p in range(4)])
    check(log, ar, aw)


@cocotb.test()
@cocotb.parametrize(lat=[1, 40, 90], skew=[-7, 7])
async def other_latencies(dut, lat, skew):
    """Short and long wires, the dies not coming up at the same moment."""
    await random_run(dut, 100 + lat, n=60, cfg_lat=lat, cfg_skew=abs(skew), cfg_late=int(skew > 0))
