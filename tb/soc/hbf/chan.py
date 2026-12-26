#!/usr/bin/env python3
"""One real channel of the base die (rtl/hbf/hbf_channel.sv, core dies of nand_full) and the processor's end of the wires at its registers: the tests of
tb/hbf_top run as they are, while the processor reads registers without a pause. Whatever the host sees of the flash has to be what it saw without it.

  CASE='erase_under_reads$' python tb/soc/hbf/chan.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4        environment as for tb/hbf_top/run.py
  PLUS=+nomcu ...                                                                                the same circuit, but the processor is silent
"""
import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("top_run", ROOT / "tb/hbf_top/run.py")
top = importlib.util.module_from_spec(spec)
spec.loader.exec_module(top)
OUT = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_hbf")).resolve()
MCU = ["hbf_mcu_pkg", "hbf_sync", "hbf_sync_rst", "hbf_sync_iso", "hbf_sync_req", "hbf_mcu_link", "hbf_mcu_ch"]
PORT = ".s_valid(sb_valid), .s_q({sb_we, sb_mmio, sb_addr, sb_wdata}), .s_ack(sb_ack), .s_a({sb_err, sb_rdata})"
files = top.sources()


def channel():
    """hbf_channel with the processor's end behind its pins sb_*."""
    text = (ROOT / "rtl/hbf/hbf_channel.sv").read_text()
    assert text.count(PORT) == 1, "the register port of hbf_channel is not where it was"
    a = text.rindex("\n", 0, text.index(PORT)) + 1
    text = text[:a] + """    logic mb_valid, mb_ack, mb_we, mb_mmio, mb_err;
    logic [19:0] mb_addr;
    logic [31:0] mb_wdata, mb_rdata;
    mcu_beside u_mcu (.clk, .rst_n, .irq, .h_valid(sb_valid), .h_ack(sb_ack), .h_we(sb_we), .h_mmio(sb_mmio), .h_addr(sb_addr), .h_wdata(sb_wdata), .h_rdata(sb_rdata), .h_err(sb_err),
        .sb_valid(mb_valid), .sb_ack(mb_ack), .sb_we(mb_we), .sb_mmio(mb_mmio), .sb_addr(mb_addr), .sb_wdata(mb_wdata), .sb_rdata(mb_rdata), .sb_err(mb_err));
""" + text[a:].replace(PORT, PORT.replace("sb_", "mb_"), 1)
    out = OUT / "chan_rtl"
    out.mkdir(parents=True, exist_ok=True)
    new = out / "hbf_channel.sv"
    if not new.exists() or new.read_text() != text:
        new.write_text(text)
    return new


def sources():
    out = []
    for f in files:
        if f.name == "hbf_channel.sv":
            out += [ROOT / f"rtl/hbf/{m}.sv" for m in MCU] + [HERE / "chan_mcu.sv", channel()]
        else:
            out.append(f)
    return out


top.sources = sources
top.RES = OUT / "chan_tests.json"                       # not into the results of the channel itself
os.environ["BUILD_ROOT"] = str(OUT / "chan")
(OUT / "chan").mkdir(parents=True, exist_ok=True)
if __name__ == "__main__":
    sys.exit(top.main())
