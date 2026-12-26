#!/usr/bin/env python3
"""Any bench of this repository with other start values of its registers, without a change of the bench.

  python reviews/later_findings/scripts/randrun.py MODE SEED tb/<name>/run.py [its arguments]

MODE  0, 1: all registers start at this value; 2: at random values; -: nothing is changed
SEED  a number, or a range a-b: one run after the other, one line for each
TF=<regular expression>  only these tests, for benches that have no switch for it
NB=1  no build, take the program that is there

It adds only what is missing: --x-initial unique and --x-assign unique for the build, +verilator+rand+reset+MODE and the seed for the start."""
import os
import re
import runpy
import sys
import tempfile
from pathlib import Path

from cocotb_tools.runner import Verilator

if len(sys.argv) < 4:
    sys.exit(__doc__)
mode, seed = sys.argv[1], sys.argv[2]
old_build, old_test = Verilator.build, Verilator.test


def build(self, *a, build_args=(), **k):
    b = list(build_args)
    for x in ("--x-initial", "--x-assign"):
        if x not in b and mode != "-":
            b += [x, "unique"]
    if os.environ.get("NB"):
        self._build_command = lambda: []
    return old_build(self, *a, build_args=b, **k)


def test(self, *a, plusargs=(), **k):
    p = [x for x in plusargs if mode == "-" or not str(x).startswith(("+verilator+rand+reset+", "+verilator+seed+"))]
    if mode != "-":
        p.append(f"+verilator+rand+reset+{mode}")
    if os.environ.get("TF"):
        k["test_filter"] = os.environ["TF"]
        k.pop("testcase", None)
    if "-" not in seed:
        return old_test(self, *a, plusargs=p + ([f"+verilator+seed+{seed}"] if mode != "-" else []), **k)
    lo, hi = map(int, seed.split("-"))
    good = 0
    for s in range(lo, hi + 1):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "run.log"
            try:
                old_test(self, *a, plusargs=[*p, f"+verilator+seed+{s}"], **{**k, "log_file": log})
            except (SystemExit, RuntimeError):
                pass
            t = log.read_text(errors="replace") if log.exists() else ""
        sums = re.findall(r"\*\* TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", t)
        ok = bool(sums) and sums[-1][2] == "0" and sums[-1][1] != "0"
        good += ok
        print(f"seed {s}: {'pass' if ok else 'STOP'} {sums} {sorted(set(re.findall(r'Assertion failed in [^:]*', t)))[:4]}", flush=True)
    print(f"{good} of {hi - lo + 1} starts pass", flush=True)
    sys.exit(0)


Verilator.build, Verilator.test = build, test
run = Path(sys.argv[3]).resolve()
sys.argv = sys.argv[3:]
sys.path.insert(0, str(run.parent))
runpy.run_path(str(run), run_name="__main__")
