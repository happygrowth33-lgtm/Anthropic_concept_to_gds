"""Roofline measured on the RTL: one HBF channel feeding one MAC tile.

Each point streams INT4 weights that n tokens share. Weight blocks are counted
at the MAC array over a steady window; x is ops per HBF byte, y is TOPS of a
16-channel stack at 1 GHz.
"""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)}
ROWS = P.get("ROWS", 16)
CEIL = os.environ.get("CEIL", "SG3")
TR, RATE = {"SG3": (1000, 192), "SG2": (1000, 96), "NAND": (4000, 192)}[CEIL]
REUSE = [int(n) for n in os.environ.get("REUSE", "1,2,4,8,16,32,64,128,256").split(",")]


@cocotb.test()
async def roofline(dut):
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    out = []
    for n in REUSE:
        passes, tok = max(1, n // ROWS), min(n, ROWS)
        for k, v in dict(cfg_burst=1, cfg_int4=1, cfg_shuffle=0, cfg_din_blk=64, cfg_unit_grps=1, cfg_replay=passes,
                         cfg_tok=tok, cfg_tr=TR, cfg_lat=100, cfg_rate=RATE, cfg_retry_pm=0, cfg_stall_pm=0,
                         cmd_valid=0, x_we=0, rst_n=0).items():
            getattr(dut, k).value = v
        await Timer(5, "ns")
        await RisingEdge(dut.clk)
        dut.rst_n.value = 1
        await RisingEdge(dut.clk)
        dut.cmd_page.value, dut.cmd_groups.value, dut.cmd_grp_pages.value = 0, 60000, 1
        dut.cmd_valid.value = 1
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        dut.cmd_valid.value = 0
        await Timer(4000 + 2 * TR, "ns")
        window = max(8000, 3 * TR)
        a = int(dut.nw.value)
        await Timer(window, "ns")
        blocks = (int(dut.nw.value) - a) / window            # 256-byte weight blocks per cycle
        hbf = blocks * 256 / passes                          # bytes per cycle from the channel
        ops = blocks * 512 * tok * 2                         # multiply and add
        out.append(dict(ceiling=CEIL, rows=ROWS, tokens=n, ops_per_byte=4 * n, hbf_tbs=round(hbf * 16 / 1000, 3),
                        tops=round(ops * 16 / 1000, 1), mac_busy=round(blocks * tok / ROWS, 3)))
        dut._log.info(f"ROOF {out[-1]}")
        assert int(dut.viol.value) == 0
        (Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}_{CEIL}.json").write_text(json.dumps(out, indent=1))
