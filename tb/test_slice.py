"""HBF model -> read path -> MAC tile, compared with numpy bit for bit."""
import json
import os
from pathlib import Path

import cocotb
import numpy as np
import slice_data
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
ROWS = P.get("ROWS", 16)
WORK = Path(os.environ["WORK"])
seen = 0
report = []


async def run_case(dut, c, **cfg):
    global seen
    exp, x, tok = slice_data.expected(c, ROWS)
    blk, per = c["din"] // 16, 32 if c["int4"] else 16
    base = dict(cfg_burst=1, cfg_int4=c["int4"], cfg_shuffle=1, cfg_din_blk=blk, cfg_unit_grps=c["unit"],
                cfg_replay=c["rep"], cfg_tok=tok, cfg_tr=1000, cfg_lat=100, cfg_rate=192, cfg_retry_pm=0, cfg_stall_pm=0)
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    for k, v in {**base, **cfg}.items():
        getattr(dut, k).value = v
    dut.cmd_valid.value = dut.x_we.value = dut.rst_n.value = 0
    await Timer(5, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    xb = (x & 255).astype(np.uint8).reshape(c["rep"], tok, blk, 16)
    dut.x_we.value = 1
    for r in range(c["rep"]):
        for t in range(tok):
            for i in range(blk):
                dut.x_row.value, dut.x_addr.value = t, r * blk + i
                dut.x_data.value = int.from_bytes(xb[r, t, i].tobytes(), "little")
                await RisingEdge(dut.clk)
    dut.x_we.value = 0
    unit_beats = c["unit"] * blk
    assert unit_beats % 64 == 0, "a replay unit must fill whole pages"
    dut.cmd_page.value = c["base"]
    dut.cmd_groups.value = c["dout"] // per // c["unit"]
    dut.cmd_grp_pages.value = unit_beats // 64
    dut.cmd_valid.value = 1
    for wait in range(1000):
        assert wait < 999, "command never accepted"
        await ReadOnly()
        ok = int(dut.cmd_ready.value)
        await RisingEdge(dut.clk)
        if ok:
            break
    dut.cmd_valid.value = 0
    for _ in range(300):
        await Timer(500, "ns")
        if int(dut.ny.value) >= len(exp):
            break
    await Timer(300, "ns")
    assert int(dut.viol.value) == 0 and int(dut.ev_fatal.value) == 0
    lines = (WORK / "y.hex").read_text().split()
    got = np.array([np.frombuffer(bytes.fromhex(l)[::-1], "<i4") for l in lines[seen:]])
    seen = len(lines)
    assert got.shape == exp.shape, f"{got.shape} vs {exp.shape}"
    assert (got == exp).all(), f"{(got != exp).sum()} of {exp.size} results differ"
    span = int(dut.t_last.value) - int(dut.t_first.value) + 1
    report.append(dict(case=c["name"], rows=ROWS, tokens=tok * c["rep"], results=int(exp.size),
                       weight_beats=int(dut.nw.value), cycles=span))
    (Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json").write_text(json.dumps(report, indent=1))
    dut._log.info(f"OK {report[-1]}")


def _make(c, name, **cfg):
    async def t(dut):
        await run_case(dut, c, **cfg)
    t.__name__ = t.__qualname__ = name
    return cocotb.test()(t)


for _c in slice_data.CASES:
    globals()["t_" + _c["name"]] = _make(_c, "t_" + _c["name"])
globals()["t_int4_with_retries"] = _make(slice_data.CASES[2], "t_int4_with_retries", cfg_retry_pm=300, cfg_stall_pm=300, cfg_burst=0)


@cocotb.test()
async def t_sustained(dut):
    """Who is the bottleneck? One pass per weight: HBF. Two or more: the MACs."""
    out = []
    for passes in (1, 2, 4):
        cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
        for k, v in dict(cfg_burst=1, cfg_int4=1, cfg_shuffle=0, cfg_din_blk=64, cfg_unit_grps=1, cfg_replay=passes,
                         cfg_tok=ROWS, cfg_tr=1000, cfg_lat=100, cfg_rate=192, cfg_retry_pm=0, cfg_stall_pm=0,
                         cmd_valid=0, x_we=0, rst_n=0).items():
            getattr(dut, k).value = v
        await Timer(5, "ns")
        await RisingEdge(dut.clk)
        dut.rst_n.value = 1
        await RisingEdge(dut.clk)
        dut.cmd_page.value, dut.cmd_groups.value, dut.cmd_grp_pages.value = 0, 4000, 1
        dut.cmd_valid.value = 1
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        dut.cmd_valid.value = 0
        await Timer(6000, "ns")
        a = int(dut.nw.value)
        await Timer(12000, "ns")
        rate = (int(dut.nw.value) - a) / 12000              # weight blocks per cycle
        out.append(dict(passes=passes, mac_busy=round(rate, 3), hbf_gbs=round(rate * 256 / passes, 1)))
        dut._log.info(f"SUSTAINED {out[-1]}")
        assert int(dut.viol.value) == 0
    assert out[0]["hbf_gbs"] > 185 and out[1]["mac_busy"] > 0.98 and out[2]["mac_busy"] > 0.98
    (Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}_sustained.json").write_text(json.dumps(out, indent=1))
