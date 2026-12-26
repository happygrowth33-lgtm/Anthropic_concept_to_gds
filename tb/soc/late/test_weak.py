"""One weak page in the full stream of a channel: how long does the taker stand still? See tb_weak.sv.

Expected, before asking the circuit: a page is asked for 64 pages of its lane before it is needed, that is 256 x 4 KiB / link rate = 5.46 us at 192 GB/s and 4.78 us at
219.4 GB/s. It normally needs tR; a repeat costs tR again, and the first repeat has to wait until the other page that its plane has begun is sensed.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

OUT = Path(os.environ["OUT"])
WARM, END = 125, 290            # pages of every lane: from the first on the time without a word is noted, the second ends the run


async def step(dut, **v):
    await FallingEdge(dut.clk)
    for k, x in v.items():
        getattr(dut, k).value = int(x)


async def reset(dut, **v):
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    for k, x in v.items():
        getattr(dut, k).value = int(x)
    await Timer(200, "ps")          # no clock edge sees the circuits before their first reset
    dut.rst_n.value = 0


@cocotb.test()
async def weak(dut):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    cases = json.loads(os.environ["CASES"])
    for c in cases:
        tr, rate, n, lane, page, host = c["tr"], c["rate"], c["n"], c.get("lane", 1), c.get("page", 200), c.get("host", 0)
        await reset(dut, cmd_valid=0, cfg_tr=tr, cfg_rate=round(rate * 1000), cfg_retry_host=host, weak_page=page << 2 | lane, weak_n=n, take_from=c.get("take", [1, 1])[0], take_of=c.get("take", [1, 1])[1],
                   cmd_page=0, cmd_pages=END + 90, clr=0)
        await Timer(20, "ns")
        await step(dut, rst_n=1)
        await step(dut, cmd_valid=1)
        while not int(dut.cmd_ready.value):
            await FallingEdge(dut.clk)
        await step(dut, cmd_valid=0)
        while int(dut.n_words.value) < WARM * 64:       # the stream is steady
            await Timer(50, "ns")
        await step(dut, clr=1)
        await step(dut, clr=0)
        t0, w0 = int(dut.cycles.value), int(dut.n_words.value)
        while int(dut.n_words.value) < END * 64:
            await Timer(50, "ns")
        t1 = int(dut.cycles.value)
        res = dict(c, us=round((t1 - t0) / 1000, 3), gbs=round((int(dut.n_words.value) - w0) * 256 / (t1 - t0), 1), gap_us=round(int(dut.gap.value) / 1000, 3), dry_us=round(int(dut.dry.value) / 1000, 3),
                   sense_to_good_us=round((int(dut.t_good.value) - int(dut.t_first.value)) / 1000, 3), fatal=int(dut.n_fatal.value), wrong=int(dut.n_wrong.value))
        dut._log.info(f"WEAK {res}")
        assert res["fatal"] == 0 and res["wrong"] == 0, res
        with open(OUT, "a") as f:
            f.write(json.dumps(res) + "\n")
