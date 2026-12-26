#!/usr/bin/env python3
"""Build and run the tests of the flash end of a channel strip (npu_flash_end) with Verilator + cocotb.

  python tb/npu/run.py                    TESTS=<regular expression> some only, REUSE=1 the last build again,
                                          DEFINES=LAYOUT_NUMBERS the times of the layout instead of the shortened ones
The base die's end comes from LINK, a copy of the repository with the files of the link engineer; ours are those of this tree.
BUILD_ROOT, JOBS and SIM_OPT as in the other runners."""
import os
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
LINK = Path(os.environ.get("LINK", ROOT))
AOU = LINK / "third_party/tt-oca-harness-aou/RTL"
TOP = "tb_flash_end"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET"]
HBF = ["pkg", "mgt_pkg", "csr_pkg", "sbreg_pkg", "sync", "sync_iso", "sync_req", "sync_bus", "sbreg_mux", "sbreg_host", "sbreg", "base_die_fdi"]
NPU = ["npu_link_tx", "npu_rd_lane", "npu_wr_back", "npu_rd_core", "npu_flash_end"]


def main():
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "flash_end"
    build.mkdir(parents=True, exist_ok=True)
    aou = [AOU / "packet_def_pkg.sv"] + sorted(p for p in AOU.rglob("*.*v") if p.stem in ("AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF", "AOU_ACTIVATION_CTRL", "AOU_CORE_SFR", "AOU_SYNC_FIFO_NS1M"))
    link = [p for p in sorted((LINK / "rtl/link").glob("hbf_*.sv")) if p.stem not in ("hbf_link_host", "hbf_link_core")] + sorted((ROOT / "rtl/link").glob("npu_*.sv"))
    ucie = [ROOT / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")]
    rest = [ROOT / f for f in ("rtl/ram_1r1w.sv", "rtl/engine/eng_fifo.sv", "rtl/hbf_rd_lane_ctl.sv", "rtl/hbf_rd_lane_dp.sv")]
    src = aou + [ROOT / f"rtl/hbf/hbf_{n}.sv" for n in HBF] + link + ucie + rest + [ROOT / f"rtl/npu/{n}.sv" for n in NPU]
    src += [ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/npu/phy_model.sv", ROOT / f"tb/npu/{TOP}.sv"]
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench: a public signal costs an evaluation of all behind it
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\nno_inline -module "npu_rd_lane"\nno_inline -module "ucie_adapter_wrap"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
    if not os.environ.get("REUSE"):
        r.build(sources=[LINK / "tb/link/lint.vlt"] + src, hdl_toplevel=TOP, build_dir=build, always=True, defines={d: 1 for d in ["ASSERTION_ON", *os.environ.get("DEFINES", "").split()]},
                build_args=WARN + ["--timescale", "1ns/1ps", "--assert", "-O3", "--unroll-count", "48", "--output-split", "20000", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")])
    if os.environ.get("BUILD_ONLY"): return
    r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module="test_flash_end", build_dir=build, test_filter=os.environ.get("TESTS"),
           extra_env={"PYTHONPATH": str(Path(__file__).parent)}, results_xml=str(build / "results.xml"))
    done, failed = get_results(build / "results.xml")
    if failed or not done: sys.exit(f"{failed} of {done} tests failed")


main()
