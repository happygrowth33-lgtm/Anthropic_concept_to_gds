#!/usr/bin/env python3
"""One short run of the tests of every block, for somebody who has just cloned the repository.

  python tb/quick.py                 all of them, two at a time
  python tb/quick.py hbf_csr link    only the blocks whose name starts like that
  python tb/quick.py --list          show the commands
  JOBS=4 python tb/quick.py          four at a time (each one compiles with one process)

Prints one line per run and writes results/quick.json (with the commit it was made on). The complete lists of tests, with many seeds, planted bugs and
full sizes, are in tb/<block>/run.py and tb/<block>/mutate.py.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not shutil.which("verilator"):                       # the Python package keeps the program in a folder of its own
    pkg = importlib.util.find_spec("verilator")
    if not pkg: sys.exit("verilator is missing, see section 3 of REVIEW.md")
    os.environ["PATH"] = str(Path(pkg.origin).parent / "bin") + os.pathsep + os.environ["PATH"]
git = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
RUNS = {  # name: (command, environment)
    # the way of the weights through the NPU
    "npu_reader": ("tb/run.py channel BANK_LG=4 LATER_LG=9 ROUNDS_LG=4", {}),
    "npu_tile_int": ("tb/run.py slice ROWS=16", {}),
    "npu_tile_fp4": ("tb/run.py fp4 ROWS=8", {}),
    "npu_ring": ("tb/run.py stage", {}),
    "npu_ring_hbm": ("tb/hbm/run.py stage N_PC=1 k_load=1024 k_share=51", {"SHAPE": "small", "PARTS": "400", "LATE": "600"}),
    "npu_experts": ("tb/run.py m4 ROWS=4 HA_W=9 FIFO_LG=5", {"FUNC": "1", "MODEL": "small"}),
    # HBF base die
    "hbf_read": ("tb/hbf/run.py read PL_LG=4", {"DEC": "sw"}),
    "hbf_read_npu": ("tb/hbf/run.py client BANK_LG=4", {}),
    "hbf_ecc": ("tb/hbf_ecc/run.py func", {}),
    "hbf_blk": ("tb/hbf_blk/run.py blk PL_LG=4", {}),
    "hbf_blk_cmd": ("tb/hbf_blk/run.py cmd PL_LG=4 STAGES=4", {}),
    "hbf_csr_regs": ("tb/hbf_csr/run.py regs PL_LG=4", {}),
    "hbf_csr_cmd": ("tb/hbf_csr/run.py cmd PL_LG=4", {}),
    "hbf_csr_route": ("tb/hbf_csr/run.py route PL_LG=4", {}),
    "hbf_csr_log": ("tb/hbf_csr/run.py log PL_LG=4", {}),
    "hbf_boot": ("tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2", {}),
    "hbf_boot_heat": ("tb/hbf_boot/run.py therm", {}),
    "hbf_die": ("tb/hbf_die/run.py func NCH=2", {}),
    "hbf_channel": ("tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4", {"WR": "easy"}),
    # between the dies
    "link": ("tb/link/run.py func", {}),
    "ucie_adapter": ("tb/ucie/adapter/run.py func", {}),
    # HBM model, attention, functions
    "hbm_device": ("tb/hbm/run.py pc RATE=9375 PRESET=0", {}),
    "attn_exp": ("tb/attn/run.py exp", {}),
    "attn_tile": ("tb/attn/run.py tile ROWS=8", {}),
    "vec_swiglu": ("tb/vec/run.py swiglu", {}),
    "vec_norm": ("tb/vec/run.py norm", {}),
    "vec_topk": ("tb/vec/run.py topk", {}),
    "vec_router": ("tb/vec/run.py router", {}),
}


def run(name):
    cmd, env = RUNS[name]
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "quick" / name
    build.mkdir(parents=True, exist_ok=True)
    t = time.time()
    p = subprocess.run([sys.executable, *cmd.split()], cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, **env, "BUILD_ROOT": str(build), "JOBS": "1", "SIM_OPT": os.environ.get("SIM_OPT", "-O1")})
    out = p.stdout + p.stderr
    (build / "quick.log").write_text(out)
    sums = re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", out)
    n, good, bad, skip = (sum(int(s[i]) for s in sums) for i in range(4))
    failed = sorted({m for m in re.findall(r"\*\* (\S+)\s+FAIL", out)})
    row = dict(commit=git, command=" ".join([f"{k}={v}" for k, v in env.items()] + ["python", cmd]), exit_code=p.returncode, tests=n, passed=good, failed=bad,
               skipped=skip, failed_tests=failed, seconds=round(time.time() - t))
    print(f"{'ok  ' if p.returncode == 0 and not bad else 'FAIL'} {name:14s} {good:3d} of {n - skip:3d} tests, {row['seconds']:5d} s   {row['command']}"
          + (f"\n       {', '.join(failed) or out.strip().splitlines()[-1][:200]}   (log: {build}/quick.log)" if p.returncode or bad else ""), flush=True)
    return name, row


names = [a for a in sys.argv[1:] if not a.startswith("-")]
picked = [n for n in RUNS if not names or any(n.startswith(a) for a in names)]
if "--list" in sys.argv:
    for n in picked:
        print(f"{n:14s} " + " ".join([f"{k}={v}" for k, v in RUNS[n][1].items()] + ["python", RUNS[n][0]]))
    sys.exit(0)
with ThreadPoolExecutor(int(os.environ.get("JOBS", 2))) as ex:
    rows = dict(ex.map(run, picked))
out = ROOT / "results/quick.json"
old = json.loads(out.read_text()) if out.exists() else {}
out.write_text(json.dumps({k: {**old, **rows}[k] for k in RUNS if k in {**old, **rows}}, indent=1) + "\n")
sys.exit(sum(1 for r in rows.values() if r["exit_code"] or r["failed"]))
