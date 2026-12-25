"""Functional tests of the HBF read path (four lanes against the channel model)."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

P = dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)
WIDE = int(P.get("SLOT_LG", 6)) > 6              # more slots than single reads have IDs for
AGAIN = 1 << int(P.get("LATER_LG", 12))          # ns until a page that was not there is asked for again
GIVE_UP = AGAIN << int(P.get("ROUNDS_LG", 15))
MODEL = hasattr(cocotb.top, "u_hbf")             # tb/hbf_ch_model.sv, which can put pages off for a while; not there when
                                                 # tb/hbf/run.py puts the real read path in its place

DEFAULT = dict(cfg_burst=1, cfg_tr=200, cfg_tr_blk=0, cfg_tr_wl=0, cfg_lat=50, cfg_rate=192, cfg_retry_pm=0, cfg_cecc_pm=0,
               cfg_stall_pm=0, cfg_wstall_pm=0, cfg_bad_page=0xFFFFFF, cfg_shuffle=0)


async def start(dut, later_pm=0, later_ns=0, later_page=0xFFFFFF, **kw):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    if MODEL:
        dut.u_hbf.later_pm.value, dut.u_hbf.later_ns.value, dut.u_hbf.later_page.value = later_pm, later_ns, later_page
        dut.u_hbf.nlater.value = 0
    for k, v in {**DEFAULT, **kw}.items():
        getattr(dut, k).value = v
    dut.cmd_valid.value = 0
    dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


async def command(dut, page, groups, grp_pages=1, replay=1, limit=400_000):
    dut.cmd_page.value, dut.cmd_groups.value = page, groups
    dut.cmd_grp_pages.value, dut.cmd_replay.value = grp_pages, replay
    dut.cmd_valid.value = 1
    for wait in range(limit):
        assert wait < limit - 1, "command never accepted: the read path is stuck"
        await ReadOnly()
        ok = int(dut.cmd_ready.value)
        await RisingEdge(dut.clk)
        if ok:
            break
    dut.cmd_valid.value = 0
    return groups * grp_pages * replay * 64 * 4      # beats on the weight side


async def finish(dut, beats, limit_us=400):
    last, still = -1, 0
    for _ in range(limit_us):
        await Timer(1000, "ns")
        now = int(dut.beats.value)
        still = still + 1 if now == last else 0
        last = now
        if now >= beats or still > 20 + 2 * AGAIN // 1000: # done, or stuck
            break
    await Timer(50, "ns")
    got = {k: int(getattr(dut, k).value) for k in ("cmds", "beats", "mismatches", "fatals", "refreshes", "senses", "viol", "idle")}
    assert got["beats"] == beats, f"expected {beats} beats: {got}"
    assert got["mismatches"] == 0, got
    assert got["viol"] == 0, f"host broke an HBF rule: {got}"
    assert got["idle"] == 1, got
    return got


@cocotb.test()
async def burst_reads(dut):
    await start(dut)
    n = await command(dut, 0, 200)
    got = await finish(dut, n)
    assert got["senses"] == 800 and got["fatals"] == 0


@cocotb.test(skip=WIDE)
async def single_64B_reads(dut):
    """Baseline mode of the spec: 64 reads with different IDs per page."""
    await start(dut, cfg_burst=0)
    got = await finish(dut, await command(dut, 7, 150))
    assert got["senses"] == 600


@cocotb.test()
async def replay_groups(dut):
    """Each 3-page group is streamed 5 times but sensed once."""
    await start(dut)
    got = await finish(dut, await command(dut, 5, 20, grp_pages=3, replay=5))
    assert got["senses"] == 240


@cocotb.test()
async def full_buffer_group(dut):
    await start(dut)
    await finish(dut, await command(dut, 9, 3, grp_pages=64, replay=2))


@cocotb.test()
async def retry_and_refresh(dut):
    await start(dut, cfg_retry_pm=200, cfg_cecc_pm=100)
    got = await finish(dut, await command(dut, 100, 200))
    assert got["senses"] > 800 and got["refreshes"] > 0 and got["fatals"] == 0


@cocotb.test()
async def dead_page_is_reported(dut):
    """An unrecoverable page raises one event and does not hang the stream."""
    await start(dut, cfg_bad_page=(33 << 2) | 2)
    got = await finish(dut, await command(dut, 0, 100))
    assert got["fatals"] == 1


@cocotb.test(skip=not MODEL)
async def pages_not_there_yet(dut):
    """Pages that are being written again: asked for again without haste, nothing is lost, nothing is wrong."""
    wait = 5 * AGAIN
    await start(dut, later_pm=150, later_ns=wait)
    got = await finish(dut, await command(dut, 300, 100), limit_us=4000)
    n = int(dut.u_hbf.nlater.value)
    pages = got["senses"] - n
    assert pages == 400 and got["fatals"] == 0, got
    most = wait // AGAIN + 2                      # questions of one page: the first and one per round
    assert 20 <= n <= 0.25 * pages * most, f"{n} answers of the kind 'later'"


@cocotb.test(skip=not MODEL)
async def later_and_retry_mixed(dut):
    await start(dut, later_pm=200, later_ns=2 * AGAIN, cfg_retry_pm=300, cfg_cecc_pm=100, cfg_stall_pm=100, cfg_shuffle=1)
    got = await finish(dut, await command(dut, 5000, 60), limit_us=4000)
    assert got["fatals"] == 0 and got["refreshes"] > 0 and int(dut.u_hbf.nlater.value) > 20, got


@cocotb.test(skip=not MODEL or GIVE_UP > 100_000)
async def page_that_never_comes(dut):
    """One page stays away: one event with its status, the stream goes on."""
    page = (41 << 2) | 1
    await start(dut, later_page=page, later_ns=1_000_000_000, cfg_bad_page=page)
    got = await finish(dut, await command(dut, 0, 100), limit_us=1000)
    assert got["fatals"] == 1 and int(dut.ev_code.value) in (0x2, 0x9, 0xA), (got, int(dut.ev_code.value))


@cocotb.test(skip=not MODEL or GIVE_UP > 100_000)
async def channel_that_never_comes(dut):
    """No page comes any more, as after a shut-down of the flash: a lane says so for all pages after one waiting time."""
    pages = 12
    await start(dut, later_pm=1001, later_ns=1_000_000_000)
    await command(dut, 0, pages)
    at = []                                      # when the k-th page of every lane had been given up
    for now in range(1, (pages + 4) * GIVE_UP // 1000 + 2):
        await Timer(1000, "ns")
        lost = int(dut.fatals.value) // 4
        at += [now] * (lost - len(at))
        if lost == pages:
            break
    dut._log.info(f"waiting time {GIVE_UP / 1000} us, pages given up at {at} us")
    assert len(at) == pages and at[-1] < 3 * GIVE_UP / 1000, at

    # The flash is back, but busy: the next command gets the whole patience again.
    lost = int(dut.fatals.value)
    await Timer(200, "ns")
    dut.u_hbf.later_ns.value = 3 * AGAIN
    await RisingEdge(dut.clk)                    # stay aligned, or a command is taken twice
    beats = await command(dut, 1000, 50)
    for _ in range(1000):
        await Timer(1000, "ns")
        if int(dut.idle.value) == 1:
            break
    assert int(dut.fatals.value) == lost, f"{int(dut.fatals.value) - lost} pages given up although they came"
    assert int(dut.beats.value) == pages * 256 + beats and int(dut.idle.value) == 1


@cocotb.test()
async def random_stress(dut):
    rng = random.Random(20261224)
    total = 0
    await start(dut, cfg_burst=rng.randrange(2) or int(WIDE), cfg_tr=100, cfg_lat=20, cfg_retry_pm=60, cfg_cecc_pm=40,
                cfg_stall_pm=200, cfg_wstall_pm=150, cfg_shuffle=1, later_pm=20, later_ns=AGAIN)
    for _ in range(60):
        gp = rng.choice([1, 1, 2, 3, 7, 16])
        total += await command(dut, rng.randrange(1 << 21), rng.randrange(1, 40 // gp + 2), gp, rng.choice([1, 1, 2, 3]))
        if rng.random() < 0.3:
            await Timer(rng.randrange(1, 800), "ns")
            await RisingEdge(dut.clk)            # stay aligned, or a command is taken twice
    got = await finish(dut, total)
    dut._log.info(f"stress: {got}")


@cocotb.test(skip=WIDE)
async def random_stress_single_reads(dut):
    rng = random.Random(7)
    total = 0
    await start(dut, cfg_burst=0, cfg_tr=100, cfg_lat=20, cfg_retry_pm=60, cfg_stall_pm=100, cfg_wstall_pm=50, cfg_shuffle=1)
    for _ in range(40):
        total += await command(dut, rng.randrange(1 << 21), rng.randrange(1, 30), 1, rng.choice([1, 2]))
    await finish(dut, total)
