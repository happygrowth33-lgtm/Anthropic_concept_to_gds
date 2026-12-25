"""Long random runs of tb_ecc_stat. The bench checks every answer itself; this only sets it
up, lets it run one word per cycle and writes the counts to results/ecc_stat.json."""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

P = dict(p.split("=") for p in os.environ.get("HBF_PARAMS", "").split(",") if p)
NH = 32


def fields(v, n):
    v = int(v)
    return [v >> (32 * i) & 0xFFFFFFFF for i in range(n)]


@cocotb.test()
async def test_stat(dut):
    mode, w, mw = int(P.get("MODE", 0)), int(P.get("W", 7)), int(P.get("MW", 0))
    words, seed = int(float(P.get("WORDS", 100000))), int(P.get("SEED", 1))
    p32 = round(float(P.get("P", 0)) * 2**32)
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    dut.mode.value, dut.w.value, dut.mw.value, dut.p32.value, dut.seed.value = mode, w, mw, p32, seed
    dut.run.value = 0
    dut.rst_n.value = 0
    await Timer(3, "ns")
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await FallingEdge(dut.clk)
    dut.run.value = 1
    await Timer(words, "ns")                    # one word per cycle
    dut.run.value = 0
    await Timer(40, "ns")
    res = {k: int(getattr(dut, k).value) for k in ("n_words", "n_ok", "n_uecc", "n_mis", "n_erased", "n_bad")}
    hist = {k: fields(getattr(dut, k).value, NH) for k in ("hist_n", "hist_uecc", "hist_mis")}
    res.update(mode=mode, seed=seed, **({"w": w, "mw": mw} if mode == 0 else {"p32": p32, "p": p32 / 2**32}))
    res.update({k: v for k, v in hist.items()} if mode == 1 else {})
    path = Path(os.environ["RESULTS"]) / "ecc_stat.json"
    allr = json.loads(path.read_text()) if path.exists() else {}
    allr[os.environ["TAG"]] = res
    path.write_text(json.dumps(allr, indent=1) + "\n")
    print({k: v for k, v in res.items() if not k.startswith("hist")})
    assert res["n_words"] == words, "words lost"
    assert res["n_bad"] == 0, f"{res['n_bad']} answers the code does not allow"
