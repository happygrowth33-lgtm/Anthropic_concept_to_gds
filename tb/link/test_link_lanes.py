"""End to end: four hbf_rd_lane, the link, the HBF channel model.

The bench compares every 64-byte word with the contents of the page it was asked
for; here only the counters are read. python tb/link/run.py lanes WITH_LINK=0
gives the same runs without the link, for comparison.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
RES = json.loads(OUT.read_text()) if OUT.exists() else {
    "parameters": os.environ.get("LINK_PARAMS", ""), "clock_GHz": 1.0, "cases": {}}        # every test runs on its own
OFF = 0xFFFFFF                                      # no bad page


async def reset(dut, **kw):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    cfg = dict(cfg_burst=1, cfg_tr=200, cfg_lat=30, cfg_rate=512, cfg_retry_pm=0, cfg_cecc_pm=0, cfg_stall_pm=0, cfg_wstall_pm=0,
               cfg_bad_page=OFF, cfg_shuffle=1, cfg_wire=11, cfg_err=0)
    for k, v in {**cfg, **kw}.items():
        getattr(dut, k).value = v
    dut.cmd_valid.value = 0
    dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(2000):
        await RisingEdge(dut.clk)
        if int(dut.link_up.value):
            return
    assert False, "the link does not come up"


async def run(dut, groups, commands=2, limit=60_000):
    """Every lane reads `groups` pages per command. Returns bytes per cycle at the outputs of the lanes, between a
    quarter and nine tenths of the run, and from the first to the last word."""
    want = 4 * 64 * groups * commands
    for i in range(commands):
        dut.cmd_page.value, dut.cmd_groups.value, dut.cmd_valid.value = 1000 * i, groups, 1
        while True:
            await RisingEdge(dut.clk)
            if int(dut.cmd_ready.value):
                break
        dut.cmd_valid.value = 0
        await RisingEdge(dut.clk)
    marks, seen, still = {}, -1, 0
    for _ in range(limit // 10):
        await Timer(10, "ns")
        n = int(dut.beats.value)
        for k, share in (("first", 0), ("lo", 0.25), ("hi", 0.9), ("last", 1)):
            if k not in marks and n > 0 and n >= share * want:
                marks[k] = (int(dut.cycles.value), n)
        if n >= want:
            break
        still = still + 10 if n == seen else 0
        seen = n
        assert still < 20_000, f"stuck at {n} of {want} beats"
    await Timer(300, "ns")
    assert int(dut.beats.value) == want, f"{int(dut.beats.value)} of {want} beats"
    assert int(dut.mismatches.value) == 0, "wrong data"
    assert int(dut.viol.value) == 0, "a rule of the HBF channel was broken"
    assert not int(dut.err_seen.value), "the link reported an error"
    def rate(a, b):
        return round(64 * (marks[b][1] - marks[a][1]) / (marks[b][0] - marks[a][0]), 2)
    return dict(steady_GBps=rate("lo", "hi"), whole_run_GBps=rate("first", "last"), beats=n)


def save(name, **kw):
    RES["cases"][name] = kw
    OUT.write_text(json.dumps(RES, indent=1) + "\n")
    cocotb.log.info(f"{name}: {kw}")


@cocotb.test()
async def fast_nand(dut):
    """Bursts, NAND never the limit: what the link leaves of the lanes' rate."""
    await reset(dut)
    save("bursts_tR_200ns", **await run(dut, 150))


@cocotb.test()
async def slow_nand(dut):
    """Bursts with 3 us of tR: 64 page slots per lane cover it if there are enough banks."""
    await reset(dut, cfg_tr=3000)
    save("bursts_tR_3us", **await run(dut, 200))


@cocotb.test()
async def single_reads(dut):
    """The same pages as 64 single reads each: the requests in service at the base die are the limit."""
    await reset(dut, cfg_burst=0)
    save("singles_tR_200ns", **await run(dut, 24, commands=1))


@cocotb.test()
async def rough(dut):
    """Read retries, corrected errors, a lost page, stalls on all sides, broken flits."""
    await reset(dut, cfg_retry_pm=50, cfg_cecc_pm=20, cfg_stall_pm=100, cfg_wstall_pm=100, cfg_err=(1 << 32) // 100, cfg_bad_page=4 * 1010 + 2)
    save("rough", whole_run_GBps=(await run(dut, 60))["whole_run_GBps"], replays=int(dut.replays.value),
         fatals=int(dut.fatals.value), refreshes=int(dut.refreshes.value))     # retried pages come late, then many at once
    assert int(dut.fatals.value) == 1 and int(dut.refreshes.value) > 0
    assert int(dut.replays.value) > 0 or "WITH_LINK=0" in os.environ.get("LINK_PARAMS", "")
