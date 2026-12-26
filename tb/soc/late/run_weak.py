#!/usr/bin/env python3
"""Build and run tb_weak.sv: python tb/soc/late/run_weak.py; CASES = JSON list of {tr, rate, n, lane, page, host, take}, OUT = file for the results."""
import os
import re
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
READ = ["hbf_pkg", "hbf_rr", "hbf_fifo", "hbf_ram_bw", "hbf_ecc_dec", "hbf_scr", "hbf_rd_port", "hbf_rd_xbar", "hbf_rd_plane", "hbf_rd_dir", "hbf_rd_sense", "hbf_rd_fill", "hbf_rd_core"]
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-WIDTHEXPAND"]
build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/late")) / "weak"
build.mkdir(parents=True, exist_ok=True)
# The model of the cells with one weak page: its first weak_n read levels fail. Everything else stays as it is in tb/hbf/nand_model.sv.
text = (ROOT / "tb/hbf/nand_model.sv").read_text()
for old, new in (("module nand_model #(", "module nand_weak #("), ("    input  wire                         cfg_use_mem,\n", "    input  wire                         cfg_use_mem,\n    input  wire  [23:0]                 weak_page,\n    input  wire  [2:0]                  weak_n,\n")):
    assert text.count(old) == 1, old
    text = text.replace(old, new)
text, n = re.subn(r"automatic bit          moved  = .*?;", "automatic bit          moved  = {1'b0, page} == weak_page && lvl < weak_n;", text, flags=re.S)
assert n == 1
nand = build / "nand_weak.sv"
if not nand.exists() or nand.read_text() != text:
    nand.write_text(text)
src = [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_root", "bch_dec")] + [ROOT / f"rtl/hbf/{f}.sv" for f in READ]
src += [ROOT / f"rtl/{f}.sv" for f in ("ram_1r1w", "hbf_rd_lane", "hbf_rd_lane_ctl", "hbf_rd_lane_dp", "npu_ramfifo")] + [nand, HERE / "tb_weak.sv"]
vlt = build / "public.vlt"
vlt.write_text('`verilator_config\npublic_flat_rw -module "tb_weak" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in ("bch_dec", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill")))
r = get_runner("verilator")
commands, jobs = r._build_command, os.environ.get("JOBS", "1")
speed = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O2')}", "OPT_SLOW=-O0"]
r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if c[i-1] == "-j" else a for i, a in enumerate(c)] + (speed if c[0] == "make" else []) for c in commands()]
if not os.environ.get("REUSE"):
    r.build(sources=src, hdl_toplevel="tb_weak", build_dir=build, build_args=WARN + ["--assert", "-O3"], always=True)
r.test(hdl_toplevel="tb_weak", hdl_toplevel_lang="verilog", test_module="test_weak", build_dir=build, results_xml=str(build / "results.xml"))
done, failed = get_results(build / "results.xml")
sys.exit(f"{failed} of {done} tests failed" if failed or not done else 0)
