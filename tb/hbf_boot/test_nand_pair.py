"""Old and new core-die model side by side (tb_nand_pair.sv makes the traffic and compares), and their speed."""
import json
import os
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer

P = dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)
SPEED = os.environ["KIND"] == "speed"


def settings(dut, **cfg):
    for k, v in {**dict(cfg_tr=300, cfg_tr_blk=0, cfg_tr_wl=0, cfg_tprog=400, cfg_ters=600, cfg_write_pm=0, cfg_drop_pm=0, cfg_seq=0, cfg_idle=0), **cfg}.items():
        getattr(dut, k).value = v


async def start(dut, **cfg):
    settings(dut, **cfg)
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    dut.rst_n.value = 0
    await Timer(5, "ns")
    dut.rst_n.value = 1


@cocotb.test(skip=SPEED)
async def same_pins(dut):
    """Three kinds of traffic without a reset in between: what a reset cuts short differs on purpose."""
    await start(dut)
    was = [0] * 4
    for cfg in (dict(cfg_write_pm=150, cfg_drop_pm=300), dict(cfg_seq=1, cfg_write_pm=30, cfg_tr=500, cfg_tr_blk=350, cfg_tr_wl=250),
                dict(cfg_tr=40, cfg_tprog=20, cfg_ters=30, cfg_write_pm=300, cfg_drop_pm=100)):
        settings(dut, **cfg)
        await Timer(60, "us")
        new = [int(getattr(dut, n).value) for n in ("n_pages", "n_progs", "n_words", "n_diff")]
        pages, progs, words, diff = (n - w for n, w in zip(new, was))
        was = new
        dut._log.info(f"{cfg}: {pages} pages read, {progs} programmed, {words} answers compared, {diff} differences")
        assert pages > 300 and progs > 10 and words > 30 * pages and diff == 0


@cocotb.test(skip=not SPEED)
async def speed(dut):
    """Simulated cycles per second of computing time: full load at 2 us per sense, no traffic, no power."""
    await start(dut, cfg_tr=2000, cfg_seq=1)
    await Timer(5, "us")
    out, pages = {}, int(dut.n_pages.value)
    for what, us in (("load", 200), ("idle", 300), ("off", 300)):
        dut.cfg_idle.value = what != "load"
        dut.rst_n.value = what != "off"
        t = time.process_time()
        await Timer(us, "us")
        out[what] = round(us * 1000 / (time.process_time() - t))
        if what == "load":
            out["pages_per_us"] = round((int(dut.n_pages.value) - pages) / us, 1)
    dut._log.info("cycles per second " + json.dumps(out))
