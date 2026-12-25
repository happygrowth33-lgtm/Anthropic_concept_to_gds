#!/usr/bin/env python3
"""Start of hbm_ctrl with unknown register contents, which two-state simulation cannot show.

  python tb/hbm/x_start.py                 rtl/hbm, once as read ("cells") and once mapped to gates ("gates")
  python tb/hbm/x_start.py cells           one of the two
  RTL=<folder> python tb/hbm/x_start.py    another version of the controller

The netlist of x_start.sv is simulated by yosys with four-state values: every register that the reset does not
reach starts as x, and a gate with an unknown input gives x unless the other one decides. From the reset on no control
output may be x, and all requests have to be answered. IMAGE: container with a yosys that has the slang front end.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RTL = Path(os.environ.get("RTL", ROOT / "rtl/hbm")).resolve()
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbm")).resolve() / "x_start"
YOSYS = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"
CYCLES = 450


def samples(vcd):
    """Values of the ports in the second half of every cycle, when the gates have settled."""
    names, now = {}, {}
    for ln in vcd.open():
        ln = ln.strip()
        if ln.startswith("$var"):
            _, _, _, code, name, *_ = ln.split()
            names[code] = name.lstrip("\\")
        elif ln.startswith("#"):
            if now.get("clk") == "0":
                yield dict(now)
        elif re.match(r"b[01xz]+ ", ln):
            bits, code = ln[1:].split()
            now[names[code]] = bits
        elif re.match(r"[01xz]\S+$", ln):
            now[names[ln[1:]]] = ln[0]


def check(kind, steps):
    files = [f"/rtl/{f}.sv" for f in ("hbm_pkg", "hbm_front", "hbm_rows", "hbm_cols", "hbm_ret", "hbm_ctrl")]
    script = (f"read_slang --top x_start {files[0]} /proj/tb/hbm/hbm4_cfg_pkg.sv {' '.join(files[1:])} /proj/tb/hbm/x_start.sv; "
              f"hierarchy -check -top x_start; proc; flatten; {steps}; rename -hide w:*; "
              f"stat; sim -clock clk -resetn rst_n -rstlen 4 -n {CYCLES} -vcd /work/{kind}.vcd x_start")
    p = subprocess.run(["docker", "run", "--rm", "--cpus", os.environ.get("CPUS", "1"), "-v", f"{ROOT}:/proj:ro", "-v", f"{RTL}:/rtl:ro", "-v", f"{WORK}:/work",
                        os.environ.get("IMAGE", "openroad/orfs:latest"), YOSYS, "-m", "slang", "-p", script], capture_output=True, text=True)
    (WORK / f"{kind}.log").write_text(p.stdout + p.stderr)
    assert p.returncode == 0, (p.stdout + p.stderr)[-3000:]
    unknown, first, cols, rows, end = 0, None, 0, 0, None
    for t, s in enumerate(samples(WORK / f"{kind}.vcd")):
        if s.get("rst_n") != "1" or s.get("up") != "1":
            continue
        bad = [n for n in ("done", "ctl", "col", "row") if "x" in s[n]]
        unknown += bool(bad)
        if bad and first is None:
            first = f"cycle {t}: {', '.join(f'{n} = {s[n]}' for n in bad)}"
        cols += s["ctl"].zfill(18)[-3] == "1"
        rows += s["ctl"].zfill(18)[-2] == "1"
        if end is None and s["done"] == "1":
            end = t
    print(f"{kind}: {cols} column and {rows} row commands, all requests answered {'never' if end is None else f'in cycle {end}'}, "
          f"{unknown} cycles with unknown control outputs{f', the first one in {first}' if first else ''}")
    return unknown == 0 and end is not None


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    steps = {"cells": "opt -full; memory; opt -full", "gates": "opt -full; memory; opt -full; techmap; opt; abc -g AND,OR,XOR,MUX; opt_clean"}
    sys.exit(not all([check(kind, steps[kind]) for kind in sys.argv[1:] or steps]))


main()
