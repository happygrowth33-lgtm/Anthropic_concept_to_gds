#!/usr/bin/env python3
"""Build and run one test configuration with Verilator + cocotb.

  python tb/run.py channel  BANK_LG=4            functional tests of the read path
  python tb/run.py bandwidth BANK_LG=5           sustained bandwidth sweep; TR, SENSE, LAYOUTS and
                                                 NAME=<suffix of the result file> narrow it down
  python tb/run.py slice    ROWS=16              weights from HBF -> matrix product, vs numpy
  python tb/run.py fp4      ROWS=8               FP4 tile for MiniMax M4 experts, vs exact integers
  FUNC=1 MODEL=small python tb/run.py m4 ROWS=4  flash -> (HBM) -> FP4 tile, functional tests; small32: a scale per 32
  MODEL=m4 python tb/run.py m4 ROWS=2            the same with the experts of MiniMax M4 (v41f: DeepSeek-V4.1-Flash)
  PACK=48 MODEL=v4pro LAYERS=4 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17 MEM_LG=21    other open models, names in tb/m4.py
  GATES=<run dir>/gates python tb/run.py channel BANK_LG=4   lane 2 as gates, the rest RTL
  GATES=<run dir>/gates python tb/run.py pe_gates            MAC row, gates against RTL
  python tb/run.py stage                         weight_stage alone: order at the HBM port, reuse of slot numbers
  CEIL=SG3 python tb/run.py roofline ROWS=64     measured roofline (CEIL: SG3, SG2, NAND)
  HIER=pe_row_fp4 ...                            compile that module once for all rows: with ROWS=32 the build
                                                 takes minutes instead of most of an hour
"""
import hashlib
import os
import re
import sys
import time
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent
SETS = {"channel": ("tb_channel", "test_channel"),
        "bandwidth": ("tb_channel", "test_bandwidth"),
        "slice": ("tb_slice", "test_slice"),
        "roofline": ("tb_slice", "test_roofline"),
        "pe_gates": ("tb_pe_gates", "test_pe_gates"),
        "fp4": ("tb_fp4", "test_fp4"),
        "m4": ("tb_m4", "test_m4"),
        "stage": ("tb_stage", "test_stage")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def digest(files):
    """Eight digits that stand for these sources; comments and line breaks do not count, so only a changed circuit or bench changes them."""
    texts = [re.sub(r"//[^\n]*|/\*.*?\*/|\s+", " ", f.read_text(), flags=re.S).split() for f in sorted(files, key=lambda f: f.name)]
    return hashlib.sha256(repr(texts).encode()).hexdigest()[:8]


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items()])
    name = os.environ.get("NAME")
    result = f"{tag}_{name}" if name else tag
    gates = os.environ.get("GATES")            # folder written by flow/gates.sh
    if gates:
        tag, result = tag + "_gates", result + "_gates"
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / tag
    out = Path(os.environ.get("RESULTS_DIR", ROOT / "results"))
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # cocotb makes every signal public, which stops Verilator from optimising.
    # The tests only touch the bench's own ports, so expose that module alone.
    vlt = build / "public.vlt"
    hier = os.environ.get("HIER")              # modules compiled once for all their instances: quick builds with many rows
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n'
                   + "".join(f'hier_block -module "{m}"\n' for m in (hier or "").split(",") if m))
    commands = r._build_command
    jobs = os.environ.get("JOBS")              # compiler processes, default all cores
    def build_command():
        verilate, compile = [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
        if not hier:
            return [verilate, compile]
        compile = ["Vtop_hier.mk" if a == "Vtop.mk" else a for a in compile]
        first = ["1" if compile[i-1] == "-j" else a for i, a in enumerate(compile)] + ["hier_verilation"]
        # a module compiled once counts as one combinational block: rows that pass weights down and
        # results up look like a loop, although every output on that way is a register
        return [verilate + ["--hierarchical", "-Wno-UNOPTFLAT"], first, compile]      # its rule for a block has two targets: with more jobs the block is translated twice at once
    r._build_command = build_command
    src = [ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/hbm_model.sv", ROOT / f"tb/{top}.sv"] + sorted((ROOT / "rtl").glob("*.sv")) + [ROOT / "rtl/engine/eng_fifo.sv"]
    warn, defines, opt = WARN, {}, "-O2"
    if gates:
        src += sorted(Path(gates).glob("*.v"))
        warn, defines, opt = ["-Wno-fatal", "-Wno-lint", "-Wno-style"], {"GATES": 1}, "-O1"
    r.build(sources=src, hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
            build_args=warn + ["--assert", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", opt)], always=True, defines=defines)
    env = {"PYTHONPATH": str(ROOT / "tb"), "RESULTS": str(out), "TAG": result, "WORK": str(build),
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items()),
           # go into every stored row: which circuit and which bench it was, and when
           "SOURCES": f"rtl {digest([f for f in src if f.is_relative_to(ROOT / 'rtl')])}, bench {digest([f for f in src if f.parent.name == 'tb'])}",
           "SLOTS": str(1 << int(params.get("PART_LG", 7))),               # as in rtl/weight_stage.sv
           "DATE": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
    plus = [f"+y={build}/y.hex", f"+mem={build}/mem.hex"]
    sys.path.insert(0, str(ROOT / "tb"))
    if top == "tb_slice":                       # the weight image must exist before time zero
        import slice_data
        slice_data.write_mem(build / "mem.hex")
    if top == "tb_m4":
        import m4
        m4.write_mem(build / "mem.hex")
        m4.write_res(build / "res.hex")
        plus.append(f"+res={build}/res.hex")
    r.test(hdl_toplevel=top, test_module=module, build_dir=build, extra_env=env, plusargs=plus,
           results_xml=str(build / "results.xml"))
    if get_results(build / "results.xml")[1]:   # test() returns quietly when a test has failed
        sys.exit(1)


main()
