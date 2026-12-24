"""Sustained read bandwidth of one channel, measured at the weight stream."""
import json
import os
import random
from pathlib import Path

import cocotb
from cocotb.triggers import Timer
from test_channel import command, start

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
BANKS = 4 << P.get("BANK_LG", 4)
OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
# pages per lane of one expert, 3 x 7168 x hidden weights at 0.5 byte over 64 lanes
EXPERTS = {"v3": 84, "v4pro": 126}       # DeepSeek-V3 (hidden 2048), DeepSeek-V4-Pro (3072)
rows = []


async def measure(dut, tr, layout, burst=1):
    await start(dut, cfg_tr=tr, cfg_lat=100, cfg_burst=burst)
    rng = random.Random(1)

    async def feed():
        page = 0
        while True:
            if layout == "stripe":
                await command(dut, page, 512)
                page += 512
                continue
            model, place = layout.split("_")         # whole experts in random order
            n = EXPERTS[model]
            pitch = n if place == "packed" else -(-n // (BANKS // 4)) * (BANKS // 4)
            await command(dut, rng.randrange((1 << 21) // pitch) * pitch, n)

    task = cocotb.start_soon(feed())
    await Timer(4 * tr + 2000, "ns")
    b0 = int(dut.beats.value)
    window = max(40000, 12 * tr) if layout == "stripe" else 400000      # random order needs many experts
    await Timer(window, "ns")
    gbs = (int(dut.beats.value) - b0) * 64 / window
    task.cancel()
    assert int(dut.mismatches.value) == 0 and int(dut.viol.value) == 0
    ideal = min(192.0, BANKS * 4096 / tr)
    rows.append(dict(banks=BANKS, win=P.get("WIN", 8), tr_ns=tr, layout=layout, burst=burst,
                     gbs=round(gbs, 1), ideal=round(ideal, 1), stack_tbs=round(gbs * 16 / 1000, 2)))
    OUT.write_text(json.dumps(rows, indent=1))
    dut._log.info(f"BW {rows[-1]}")
    assert gbs <= ideal * 1.01


for _tr in (1000, 2000, 4000):
    for _layout in ("stripe", "v3_packed", "v3_aligned", "v4pro_packed", "v4pro_aligned"):
        def _make(tr=_tr, layout=_layout):
            async def t(dut):
                await measure(dut, tr, layout)
            t.__name__ = t.__qualname__ = f"bw_{layout}_{tr}"
            return cocotb.test()(t)
        globals()[f"bw_{_layout}_{_tr}"] = _make()


@cocotb.test()
async def bw_single_reads(dut):
    await measure(dut, 1000, "stripe", burst=0)
