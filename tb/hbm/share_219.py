"""As model/step/hbm_share.py, with a ring that takes the flash stream at 219.4 GB/s (878 words of 256 bytes in 1,024 cycles): what is left for the attention tiles?"""
import json
import os
from pathlib import Path

import cocotb
from bench import clean, cycles, rates, snap, start
from test_eff import K, W, clear, fresh

OUT = Path(os.environ["RESULTS"]) / "hbm_share_219.json"
N = 1000 * int(os.environ.get("US", "24"))


@cocotb.test()
async def share(dut):
    await start(dut)
    out = []
    for s in (32, 64, 0, 96, 128, 160):
        await fresh(dut, on=W | K, w_rate=878, k_seq=0, o_k_share=s)
        await cycles(5000)
        await clear(dut)
        a = snap(dut)
        await cycles(N)
        b = snap(dut)
        clean(b, f"share {s}")
        out.append(dict(k_share=s, k_seq=0, w_rate=219.4, **rates(a, b, N)))
        dut._log.info("SHARE " + json.dumps(out[-1]))
        OUT.write_text("[" + ",\n ".join(json.dumps(r) for r in out) + "]\n")
