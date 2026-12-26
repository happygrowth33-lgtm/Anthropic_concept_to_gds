#!/usr/bin/env python3
"""Late flash channels: build and run the expert engine with tb_late.sv (Verilator, cocotb).

  python tb/soc/late/run.py time NCH=4              timing of the product: real sizes, tiles without arithmetic (tb/engine/fast_models.sv), see test_time.py
  python tb/soc/late/run.py sums NCH=2 ROWS=4       small experts with real tiles, every sum bit for bit, see test_sums.py
  RTL=<folder>      another copy of rtl/ (the circuits as they were, or with a planted fault)
  PORTS=<file>      lines that connect ports which only the new circuit has (.name(signal),); default: ports.svh beside this file if RTL is not given
  REUSE=1           run the last build again      BUILD_ONLY=1  no run, STEP=1 only Verilator, STEP=2 only the compiler
                        BUILD_ROOT, RESULTS, TESTS, JOBS, SIM_OPT, DEFINES  as in tb/engine/run.py
"""
import os
import shutil
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tb/engine"))
from run import PRODUCT, SHARED, WARN  # noqa: E402

E = os.environ.get
TIME = {**PRODUCT, "NCH": 4, "MEM_LG": 10, "STORE_LG": 4}


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    fast = kind == "time"
    if fast:
        params = {**{k: str(v) for k, v in TIME.items()}, **params}
    rtl = Path(E("RTL", ROOT / "rtl")).resolve()
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items() if not fast or str(TIME.get(k)) != v])
    build = Path(E("BUILD_ROOT", ROOT / "build/late")) / tag
    out = Path(E("RESULTS", ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    ports = Path(E("PORTS", "/dev/null" if "RTL" in os.environ else HERE / "ports.svh"))
    (build / "inc").mkdir(exist_ok=True)
    text = ports.read_text() if ports.exists() else ""
    if not (build / "inc/new_ports.svh").exists() or (build / "inc/new_ports.svh").read_text() != text:
        (build / "inc/new_ports.svh").write_text(text)
    vlt = build / "public.vlt"                          # cocotb makes every signal public, which stops Verilator from optimising: expose the bench alone
    vlt.write_text('`verilator_config\npublic_flat_rw -module "tb_late" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in SHARED))
    r = get_runner("verilator")
    commands, jobs = r._build_command, E("JOBS")
    speed = [f"OPT_FAST={E('SIM_OPT', '-O2')}", "OPT_SLOW=-O0"]     # the slow half of the files runs once, at the start
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] + (speed if c[0] == "make" else []) for c in commands() if E("STEP", "") != ("2" if c[0] != "make" else "1")]
    pkg = rtl / "engine/eng_pkg.sv"
    src = [pkg] + [f for d in ("engine", "vec", ".", "npu") for f in sorted((rtl / d).glob("*.sv")) if f != pkg]
    src += [ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/hbm_model.sv", HERE / "tb_late.sv"]
    if fast:
        # stand-ins: tiles without arithmetic, activations that nobody stores; and the strip without its check that no tile asks for a word on its way (test_sums.py has it)
        strip = build / "inc/npu_strip_plain.sv"
        text = (rtl / "npu/npu_strip.sv").read_text()
        assert text.count("`ifndef SYNTHESIS") == 1
        text = text[:text.index("`ifndef SYNTHESIS")] + "endmodule\n`default_nettype wire\n"
        if not strip.exists() or strip.read_text() != text:
            strip.write_text(text)
        gone = ("pe_row_fp4.sv", "mac_tile_fp4.sv", "swiglu_q4.sv", "hbm_model.sv", "npu_act_seg.sv", "npu_strip.sv")
        src = [f for f in src if f.name not in gone] + [strip, ROOT / "tb/engine/fast_models.sv", HERE / "fast_seg.sv"]
    if not E("REUSE"):
        r.build(sources=src, hdl_toplevel="tb_late", build_dir=build, includes=[build / "inc"], parameters={k: int(v) for k, v in params.items()},
                defines={d: 1 for d in E("DEFINES", "").split()}, build_args=WARN + ["--assert", "-O3"], always=True)
    if E("BUILD_ONLY"):
        return
    work = Path(E("WORK_DIR", build))                   # several runs of one build at the same time need folders of their own
    work.mkdir(parents=True, exist_ok=True)
    for p in ("tb/vec", "tb", "tb/engine"):
        sys.path.insert(1, str(ROOT / p))
    env = {"RESULTS": str(out), "WORK": str(work), "STANDINS": str(int(fast)), "ENG_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    r.test(hdl_toplevel="tb_late", hdl_toplevel_lang="verilog", test_module=E("MODULE", "test_time" if fast else "test_sums"), build_dir=build, test_dir=work, extra_env=env,
           plusargs=[f"+work={work}", *E("PLUS", "").split()], test_filter=E("TESTS"), results_xml=str(work / "results.xml"))
    done, failed = get_results(work / "results.xml")
    if failed or not done:
        sys.exit(f"{failed} of {done} tests failed")


if __name__ == "__main__":
    main()
