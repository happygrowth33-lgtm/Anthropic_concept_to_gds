#!/usr/bin/env python3
"""Build and run one test configuration of the expert engine with Verilator + cocotb.

  python tb/engine/run.py lists                       choices of a layer -> one chain per expert
  python tb/engine/run.py dispatch NCH=2 ROWS=4       lots, spaces, commands, against a model of the channels
  python tb/engine/run.py out                         down results -> BF16 -> store -> sums over the experts
  python tb/engine/run.py engine NCH=2 ROWS=4         the whole engine with flash and HBM models, layer after layer
  MODEL=m4 python tb/engine/run.py speed              the same with the timing of the product, without arithmetic, see test_speed.py
  REUSE=1 ...                                         run the last build of this configuration again
  MODULE=test_speed MODEL=small ... engine NCH=2 ROWS=4    a speed run on the real tiles and memories, to check the stand-ins
"""
import os
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
SETS = {"lists": ("tb_lists", "test_lists"), "dispatch": ("tb_dispatch", "test_dispatch"), "out": ("tb_out", "test_out"), "engine": ("tb_engine", "test_engine"),
        "speed": ("tb_engine", "test_speed")}
PRODUCT = dict(NCH=16, ROWS=32, XA_W=12, PART_LG=7, HA_W=20, HAD_W=24, FIFO_LG=9, BUF_LG=5)
SPEED = {**PRODUCT, "NCH": 4, "MEM_LG": 10, "STORE_LG": 4}      # four channels are enough, see test_speed.py
# Compiled once, however often they stand in the design; and a change in one of them leaves the others in the compiler cache.
SHARED = ["npu_strip", "npu_rd_lane", "npu_act_seg", "npu_edge_a", "npu_mid_core", "npu_edge_b", "npu_hbm_end", "eng_fadd", "vec_fix2f", "swiglu_lane", "mac_tile_fp4_core", "pe_row_fp4"]
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    module = os.environ.get("MODULE", module)
    if kind == "speed":
        params = {**{k: str(v) for k, v in SPEED.items()}, **params}
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items() if kind != "speed" or str(SPEED.get(k)) != v])
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/engine")) / tag
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # cocotb makes every signal public, which stops Verilator from optimising: expose the bench alone.
    vlt = build / "public.vlt"
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in SHARED))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    pkg = ROOT / "rtl/engine/eng_pkg.sv"
    src = [pkg] + [f for f in sorted((ROOT / "rtl/engine").glob("*.sv")) if f != pkg]
    src += sorted((ROOT / "rtl/vec").glob("*.sv")) + sorted((ROOT / "rtl").glob("*.sv")) + sorted((ROOT / "rtl/npu").glob("*.sv")) + [ROOT / "tb/engine/ch_model.sv", ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/hbm_model.sv", ROOT / f"tb/engine/{top}.sv"]
    if kind == "speed":                                 # stand-ins of the same name, see there
        src = [f for f in src if f.name not in ("pe_row_fp4.sv", "mac_tile_fp4.sv", "swiglu_q4.sv", "hbm_model.sv")] + [ROOT / "tb/engine/fast_models.sv"]
    if not os.environ.get("REUSE"):
        r.build(sources=src, hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()}, defines={d: 1 for d in os.environ.get("DEFINES", "").split()},
                build_args=WARN + ["--assert", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
    for p in ("tb/vec", "tb"):                          # streams.py, ref.py, m4.py; the runner hands sys.path to the simulation
        sys.path.insert(1, str(ROOT / p))
    env = {"RESULTS": str(out), "WORK": str(build), "STANDINS": str(int(kind == "speed")), "ENG_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, plusargs=[f"+work={build}", *os.environ.get("PLUS", "").split()],
           test_filter=os.environ.get("TESTS"), results_xml=str(build / "results.xml"))
    done, failed = get_results(build / "results.xml")   # with a file name given, the runner does not look at it
    if failed or not done:
        sys.exit(f"{failed} of {done} tests failed")


if __name__ == "__main__":
    main()
