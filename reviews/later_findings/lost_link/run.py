#!/usr/bin/env python3
"""The read lanes of the compute die after a lost link, on the bench of the flash end (tb/npu).

  python reviews/later_findings/lost_link/run.py          builds the bench of tb/npu if it is not there, then runs both files
  BUILD_ROOT, JOBS and SIM_OPT as in tb/npu/run.py; REUSE=1 takes the last build

Expected with the circuits of 26 December 2026: nothing_under_way and reset_of_all pass, reads_under_way fails with "the lanes stand still".
Once the lanes give up the pages of a lost link, all three have to pass; then they belong into tb/npu/test_flash_end.py."""
import os
import subprocess
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BENCH = ROOT / "tb/npu"
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build")).resolve()

if not os.environ.get("REUSE"):
    subprocess.run([sys.executable, str(BENCH / "run.py")], check=True, cwd=ROOT, env={**os.environ, "BUILD_ONLY": "1", "BUILD_ROOT": str(BUILD)})
sys.path[:0] = [str(HERE), str(BENCH)]
bad = 0
for module in ("test_lost", "test_all"):
    r = get_runner("verilator")
    out = BUILD / "flash_end" / f"{module}.xml"
    r.test(hdl_toplevel="tb_flash_end", hdl_toplevel_lang="verilog", test_module=module, build_dir=BUILD / "flash_end",
           extra_env={"PYTHONPATH": f"{HERE}{os.pathsep}{BENCH}"}, results_xml=str(out))
    done, failed = get_results(out)
    print(f"{module}: {done} tests, {failed} failed")
    bad += failed
sys.exit(1 if bad else 0)
