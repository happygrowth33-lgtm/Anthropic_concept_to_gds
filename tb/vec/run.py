#!/usr/bin/env python3
"""Build and run one test configuration of the function units with Verilator + cocotb.

  python tb/vec/run.py fn                     single functions against ref.py, every input
  python tb/vec/run.py swiglu                 SiLU(gate) * up -> FP4 blocks
  python tb/vec/run.py expert ROWS=4          FP4 tile + swiglu_q4: a whole expert, down part included
  python tb/vec/run.py norm                   RMSNorm, rotary embedding, E4M3 or FP4
  python tb/vec/run.py topk                   index scores -> best 128 blocks
  python tb/vec/run.py router                 expert scores -> top 4, gate weights, token lists

TESTS=<regular expression> picks tests, SEED=<n> changes the random numbers, LONG=1 adds the long runs.
GATES=<file>[:<file>] puts synthesised netlists (tb/vec/gates.sh) in the place of the modules they are named after.
HIER=pe_row_fp4 compiles the repeated row once for large expert tests.
"""
import os
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
SETS = {"fn": ("tb_fn", "test_fn"),
        "swiglu": ("tb_swiglu", "test_swiglu"),
        "expert": ("tb_expert", "test_expert"),
        "norm": ("tb_norm", "test_norm"),
        "topk": ("tb_topk", "test_topk"),
        "router": ("tb_router", "test_router")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items()] + ["gates"] * bool(os.environ.get("GATES")))
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/vec")) / tag
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # cocotb makes every signal public, which stops Verilator from optimising: expose the bench alone.
    vlt = build / "public.vlt"
    hier = os.environ.get("HIER") if kind == "expert" else None
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n'
                   + (f'hier_block -module "{hier}"\n' if hier else ""))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    def build_command():
        steps = [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                  for i, a in enumerate(c)] for c in commands()]
        if not hier:
            return steps
        # As in tb/run.py, translate each block once before compiling in parallel.
        verilate, make = steps
        make = ["Vtop_hier.mk" if a == "Vtop.mk" else a for a in make]
        first = ["1" if make[i-1] == "-j" else a for i, a in enumerate(make)] + ["hier_verilation"]
        return [verilate + ["--hierarchical", "-Wno-UNOPTFLAT"], first, make]
    r._build_command = build_command
    src = sorted((ROOT / "rtl/vec").glob("*.sv")) + [ROOT / "rtl/ram_1r1w.sv", ROOT / f"tb/vec/{top}.sv"]
    args = WARN + ["--assert", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")]
    if kind == "expert":
        src += [ROOT / "rtl/pe_group_fp4.sv", ROOT / "rtl/mac_tile_fp4.sv", ROOT / "rtl/pe_row_fp4.sv"]
        args += ["-DTILE_HAS_S32"] * ("cfg_s32" in src[-2].read_text())     # newer tiles take both scale formats
    gates = [Path(g) for g in os.environ.get("GATES", "").split(":") if g]
    src = [f for f in src if f.stem not in [g.stem for g in gates]] + gates
    r.build(sources=src, hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
            build_args=args, always=True)
    sys.path.insert(1, str(ROOT / "tb"))                # m4.py; the runner hands sys.path to the simulation
    env = {"RESULTS": str(out), "WORK": str(build), "VEC_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    r.test(hdl_toplevel=top, test_module=module, build_dir=build, extra_env=env, plusargs=[f"+work={build}"],
           test_filter=os.environ.get("TESTS"), results_xml=str(build / "results.xml"))
    if get_results(build / "results.xml")[1]:   # test() returns quietly when a test has failed
        sys.exit(1)


main()
