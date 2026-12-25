"""What the attention tiles get from an HBM4 port while the ring takes the flash stream at 192 GB/s: one row of hbm_share.json per value of k_share, the part of
the controller's time that is kept for port K. Blocks of 4 KiB, k_seq = 0: at random places, 1: one after the other; asked for as fast as possible.

  MODULE=hbm_share MODULE_PATH=model/step US=24 RESULTS_DIR=model/step python tb/hbm/run.py eff N_PC=1 RATE=9375 PRESET=0

rtl/hbm with the HBM4 model of tb/hbm; one pseudo-channel, results for a port of eight. The rows are written one by one, so an interrupted run goes on.
"""
import json
import os
from pathlib import Path

import cocotb
from bench import clean, cycles, rates, snap, start
from test_eff import K, R192, W, clear, fresh

OUT = Path(os.environ["RESULTS"]) / "hbm_share.json"
N = 1000 * int(os.environ.get("US", "24"))


@cocotb.test()
async def share(dut):
    await start(dut)
    out = json.loads(OUT.read_text()) if OUT.exists() else []
    for seq in (0, 1):
        for s in (0, 32, 64, 96, 128, 160, 192, 224, 255):
            if any((r["k_share"], r["k_seq"]) == (s, seq) for r in out):
                continue
            await fresh(dut, on=W | K, w_rate=R192, k_seq=seq, o_k_share=s)
            await cycles(5000)
            await clear(dut)
            a = snap(dut)
            await cycles(N)
            b = snap(dut)
            clean(b, f"share {s}")
            out.append(dict(k_share=s, k_seq=seq, w_rate=192, **rates(a, b, N)))
            OUT.write_text("[" + ",\n ".join(json.dumps(r) for r in out) + "]\n")
