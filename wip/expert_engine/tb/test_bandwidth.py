"""Sustained read bandwidth of one channel, measured at the weight stream.

TR=<ns,ns,...> sets the array read times, LAYOUTS=<name,...> the access patterns.
SENSE=<wl>,<blk> adds the shorter times of a page on the open word line and in the
open block. An m4 layout is m4_<requests>_<order>: the experts of MiniMax M4 that
this many requests touch per layer, read in address order or in random order.
WINDOW=<ns> sets the measuring time: with SENSE a bank opens a block only every 634 us.
"""
import json
import os
import random
from pathlib import Path

import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time
from test_channel import command, start

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
BANKS = 4 << P.get("BANK_LG", 4)
OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
# pages per lane of one expert, 3 x 7168 x hidden weights at 0.5 byte over 64 lanes
EXPERTS = {"v3": 84, "v4pro": 126}       # DeepSeek-V3 (hidden 2048), DeepSeek-V4-Pro (3072)
TOUCHED = 82                             # of V3's 256 experts per layer, the ones 32 tokens use (npu_hbf_model.py)
M4_PAGES = 237                           # 15,120 pages of an M4 expert over the 64 lanes of a stack, rounded up
M4_LAYER = 96                            # its 384 experts per layer over 4 stacks
SENSE = [int(v) for v in os.environ.get("SENSE", "0,0").split(",")]
rows = []


async def beats_at(dut, target):
    while int(dut.beats.value) < target:
        await Timer(20, "ns")
    return get_sim_time("ns")


def m4_experts(rng, requests, order):
    """First pages of the experts one stack streams, layer after layer, for ever."""
    p = 1 - (1 - 4 / 384) ** (8 * requests)      # 8 query tokens per request, 4 experts each
    layer = 0
    while True:
        hit = [e for e in range(M4_LAYER) if rng.random() < p]
        if order == "random":
            rng.shuffle(hit)
        yield from ((layer * M4_LAYER + e) * M4_PAGES for e in hit)
        layer = (layer + 1) % 64


async def measure(dut, tr, layout, burst=1):
    await start(dut, cfg_tr=tr, cfg_lat=100, cfg_burst=burst, cfg_tr_wl=SENSE[0], cfg_tr_blk=SENSE[1])
    rng = random.Random(1)
    limit = 400_000 + 1024 * tr // BANKS * 4         # cycles a slow array needs to take 1024 pages per lane

    async def feed():
        page = ptr = 0
        if layout.startswith("m4_"):
            _, requests, order = layout.split("_")
            for first in m4_experts(rng, int(requests), order):
                await command(dut, first, M4_PAGES, limit=limit)
        while True:
            if layout == "stripe":
                await command(dut, page, 512, limit=limit)
                page += 512
                continue
            model, place = layout.split("_")         # whole experts in random order
            n = EXPERTS[model]
            if place == "sched":                     # the driver picks the expert that starts nearest the last one's end
                base = rng.randrange((1 << 21) // (256 * n)) * 256 * n
                left = [base + e * n for e in rng.sample(range(256), TOUCHED)]
                while left:
                    left.sort(key=lambda s: (s - ptr) % (BANKS // 4), reverse=True)
                    ptr = left.pop() + n
                    await command(dut, ptr - n, n, limit=limit)
                continue
            pitch = n if place == "packed" else -(-n // (BANKS // 4)) * (BANKS // 4)
            await command(dut, rng.randrange((1 << 21) // pitch) * pitch, n, limit=limit)

    task = cocotb.start_soon(feed())
    await Timer(4 * tr + 2000, "ns")
    count = lambda: (int(dut.senses.value), int(dut.sense_ns.value), int(dut.opens.value), get_sim_time("ns"))
    b0, c0 = int(dut.beats.value), count()
    if BANKS * 4096 / tr < 192 and layout == "stripe" and not SENSE[0]:
        # The array is the limit: pages arrive in waves, so count whole waves.
        t0 = await beats_at(dut, b0 + 1)
        b0 = int(dut.beats.value)
        t1 = await beats_at(dut, b0 + 12 * BANKS * 64)
        gbs = (int(dut.beats.value) - b0) * 64 / (t1 - t0)
    else:
        window = max(40000, 12 * tr) if layout == "stripe" else 400000 + 12 * tr   # random order needs many experts
        window = int(os.environ.get("WINDOW", window))
        await Timer(window, "ns")
        gbs = (int(dut.beats.value) - b0) * 64 / window
    task.cancel()
    assert int(dut.mismatches.value) == 0 and int(dut.viol.value) == 0
    senses, busy, opens, ns = (b - a for a, b in zip(c0, count()))
    mean = busy / senses if SENSE[0] else tr         # array time of an average page
    ideal = min(192.0, BANKS * 4096 / mean)
    rows.append(dict(banks=BANKS, slots=4 << P.get("SLOT_LG", 6), win=P.get("WIN", 8), tr_ns=tr, tr_wl=SENSE[0], tr_blk=SENSE[1],
                     layout=layout, burst=burst, sense_ns=round(mean, 1), block_opens=round(opens / senses, 4),
                     bank_busy=round(min(1.0, busy / ns / BANKS), 3),       # a sense counts in full when it starts
                     gbs=round(gbs, 1), ideal=round(ideal, 1), stack_tbs=round(gbs * 16 / 1000, 2)))
    OUT.write_text(json.dumps(rows, indent=1))
    dut._log.info(f"BW {rows[-1]}")
    assert gbs <= ideal * 1.01


for _tr in map(int, os.environ.get("TR", "1000,2000,4000").split(",")):
    for _layout in os.environ.get("LAYOUTS", "stripe,v3_packed,v3_aligned,v4pro_packed,v4pro_aligned").split(","):
        def _make(tr=_tr, layout=_layout):
            async def t(dut):
                await measure(dut, tr, layout)
            t.__name__ = t.__qualname__ = f"bw_{layout}_{tr}"
            return cocotb.test()(t)
        globals()[f"bw_{_layout}_{_tr}"] = _make()


@cocotb.test(skip=P.get("SLOT_LG", 6) > 6 or "LAYOUTS" in os.environ)   # single reads have IDs for 64 slots per lane
async def bw_single_reads(dut):
    await measure(dut, 1000, "stripe", burst=0)
