#!/usr/bin/env python3
"""Build and run one test configuration of the FP8 tile with Verilator + cocotb.

  python tb/attn/run.py exp                      scores -> probabilities, every fraction and exponent
  python tb/attn/run.py norm                     drain and division, against exact quotients
  python tb/attn/run.py trunk                    both clock phases, reset and every result bit
  python tb/attn/run.py tile ROWS=8              matrix products and attention, bit for bit
  python tb/attn/run.py tile ROWS=8 BANK_LG=6    the same with half the operand RAM
  python tb/attn/run.py tile ROWS=16 NR=8 YF_LG=4    two result ports with short FIFOs
  python tb/attn/run.py perf ROWS=128            product size at full rate -> results/attn_performance.json
  TESTCASE=<name> python tb/attn/run.py ...      one test of a set
  NETLIST=<1_2_yosys.v of fp8_row_core> CELLS=<folder with models of the kit's cells> python tb/attn/run.py tile ROWS=4
                                                 the synthesised row in place of its RTL
"""
import os
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SETS = {"trunk": ("attn_trunk", "test_trunk"),
        "exp": ("tb_attn_exp", "test_attn_exp"),
        "norm": ("tb_attn_norm", "test_attn_norm"),
        "tile": ("tb_attn", "test_attn"),
        "perf": ("tb_attn", "test_attn_perf"), "ports": ("tb_attn", "test_ports")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    tag = "_".join([top] + [f"{k}{v}" for k, v in params.items()])
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / tag
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # As in tb/run.py: only the bench's own ports are public, the rest stays optimised.
    # A group of eight rows is compiled once and used ROWS / 8 times (hierarchical build).
    hier = top == "tb_attn"
    vlt = build / "public.vlt"
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n' + 'hier_block -module "attn_group"\n' * hier)
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    swap = {"--public-flat-rw": str(vlt), "Vtop.mk": "Vtop_hier.mk" if hier else "Vtop.mk"}
    r._build_command = lambda: [[jobs if jobs and c[i-1] == "-j" else swap.get(a, a) for i, a in enumerate(c)] for c in commands()]
    rtl = ROOT / "rtl/attn"
    src = [rtl / "attn_pkg.sv"] + sorted(set(rtl.glob("*.sv")) - {rtl / "attn_pkg.sv"}) + [ROOT / "rtl/ram_1r1w.sv", HERE / f"{top}.sv"]
    if kind == "trunk": src = [rtl / "attn_pkg.sv", rtl / "attn_trunk.sv"]
    # Seen from outside, every output of a hierarchical block may depend on every input, so two groups in a row look like a loop. All of them are registers.
    warn = WARN + ["-Wno-UNOPTFLAT"] * hier
    if "NETLIST" in os.environ:
        cells = Path(os.environ["CELLS"])
        src = [f for f in src if f.stem not in ("fp8_row_core", "fp8_dot16")]
        src = src[:1] + [cells / "cells.vlt", *sorted(cells.glob("*.v")), Path(os.environ["NETLIST"])] + src[1:]
    r.build(sources=src, hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
            build_args=warn + ["--hierarchical"] * hier + ["--assert", "--x-initial", "unique", "--x-assign", "unique",
                                                           "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
    env = {"PYTHONPATH": str(HERE), "RESULTS": str(out), "WORK": str(build),
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    # What has no reset starts with random contents, RAMs too.
    r.test(hdl_toplevel=top, test_module=module, build_dir=build, extra_env=env,
           plusargs=["+verilator+rand+reset+2", "+verilator+seed+" + os.environ.get("SEED", "1")],
           testcase=os.environ.get("TESTCASE"), results_xml=str(build / f"results_{kind}.xml"))
    if get_results(build / f"results_{kind}.xml")[1]:   # test() returns quietly when a test has failed
        sys.exit(1)


main()
