"""Tests of the base die's end against a model of the NPU's end written from the specification (host_model.sv).

The model packs messages in ways the open core does not, and can announce another profile. Everything else as in
test_link.py, whose tests run with the model too (HOST=model python tb/link/run.py func).
"""
import cocotb
import numpy as np
from cocotb.triggers import RisingEdge, Timer

from link_lib import *
from test_link import random_cmds, random_run

MIX = dict(cfg_shuffle=1, cfg_holes=60, cfg_grants=30, cfg_nops=200)


@cocotb.test()
@cocotb.parametrize(seed=[1, 2, 3, 4])
async def any_packing(dut, seed):
    """Messages at any granule, in any order, credits in messages and headers, empty flits, broken flits."""
    await random_run(dut, 200 + seed, n=300, cfg_shuffle=1, cfg_holes=[0, 20, 200, 600][seed - 1], cfg_grants=[0, 10, 50, 5][seed - 1],
                     cfg_nops=[0, 300, 100, 500][seed - 1], cfg_err=[0, 0, (1 << 32) // 60, (1 << 32) // 200][seed - 1],
                     hr_pm=[0, 100, 0, 300][seed - 1], dq_pm=[0, 100, 300, 0][seed - 1], cfg_w_lead=3)


@cocotb.test()
async def dense_requests(dut):
    """Single reads and writes only: up to 16 requests in one flit, for any port and channel."""
    await reset(dut, cfg_shuffle=1, cfg_mlat=30, cfg_mjit=20, cfg_ilv=4, cfg_max_rd=1000, cfg_max_wr=1000, cfg_same_id=1)
    rng = np.random.default_rng(31)
    ar, aw = [[random_cmds(rng, 600, high=h, single=1.0) for _ in range(4)] for h in (False, True)]
    for c in ar + aw:
        c["len"] = 0
    log, ar, aw = await play(dut, ar, aw)
    check(log, ar, aw)
    check_credits(log)


@cocotb.test()
async def stopped_requests(dut):
    """The same, while the base die takes no request for a while: all buffers full, then emptied at once."""
    await reset(dut, cfg_shuffle=1, cfg_mlat=5, cfg_ilv=2, cfg_max_rd=1000, cfg_max_wr=1000, cfg_same_id=1, cfg_w_lead=100,
                dq_pm=[1000, 1000, 1000, 0])
    rng = np.random.default_rng(32)
    ar, aw = [[random_cmds(rng, 400, high=h, single=0.9) for _ in range(4)] for h in (False, True)]
    since = await start(dut, ar, aw)
    await Timer(1500, "ns")
    for pm in ([1000, 0, 1000, 0], [0, 0, 1000, 500], [0, 0, 0, 0]):
        await configure(dut, dq_pm=pm)
        await Timer(400, "ns")
    await finish(dut, ar, aw)
    log = await logs(dut, since)
    check(log, ar, aw)
    check_credits(log)


@cocotb.test()
async def other_profile(dut):
    """The other die announces another profile for one port: this end stays shut, says so, and software can read what it was."""
    await reset(dut, wait_up=False, cfg_profile=0x0200001)      # {ID 1, revision 0, options 1}
    rng = np.random.default_rng(33)
    await start(dut, *[[random_cmds(rng, 6, high=h) for _ in range(4)] for h in (False, True)])     # rule a_shut: nothing comes out
    for _ in range(3000):
        await RisingEdge(dut.clk)
        assert not (int(dut.link_ready.value) >> 1) & 1, "ready with a partner that speaks another profile"
    assert int(dut.link_ready.value) == 1 and int(dut.n_flits[0].value) > 3, "no request was on its way"
    assert (int(dut.link_error.value) >> 1) & 1, "nothing was reported"
    assert [await csr(dut, 1, 0x110 + 4 * p) & 0x3FFFFFF for p in range(4)] == [0, 0, 1 << 10 | 1, 0]        # {options, revision, ID}
    assert await csr(dut, 1, 0x08) & 0b100, "activated, or the profile would not be known"
    dut.run.value = 0


@cocotb.test()
@cocotb.parametrize(kind=[1, 2, 3, 4, 5, 6, 7])
async def wrong_message(dut, kind):
    """Messages that a base die cannot use (kinds in host_model.sv): reported, and not before."""
    await reset(dut, cfg_shuffle=1, cfg_holes=0 if kind == 6 else 100)     # without holes no CrdtGrant can begin in the last granule
    rng = np.random.default_rng(34 + kind)
    ar, aw = [[random_cmds(rng, 40, high=h) for _ in range(4)] for h in (False, True)]
    log, ar, aw = await play(dut, ar, aw)
    check(log, ar, aw)
    assert not int(dut.err_seen.value), "reported without a reason"
    await configure(dut, cfg_wrong=kind, cfg_grants=1000 if kind == 6 else 0)
    if kind == 6:                               # credits to give are only there while something runs
        await start(dut, ar, aw)
    await Timer(300, "ns")
    assert (int(dut.link_error.value) >> 1) & 1, "not reported"
    dut.run.value = 0
