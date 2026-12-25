#!/usr/bin/env python3
"""What the head of rtl/hbf/hbf_scr.sv says about its patterns, for all 2**24 inputs -> results/hbf_wr_scr.json.

  python tb/hbf_wr/scr_check.py
  RTL=<folder>        hbf_scr.sv from there; nothing is stored

Builds hbf_scr by itself with Verilator and puts every input on it (scr_check.cpp). The pattern is also compared with the
one in ref_wr.py, by which the bench judges what lies in the array.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import ref_wr

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tb/hbf_wr"
RTL = Path(os.environ.get("RTL", ROOT / "rtl/hbf")) / "hbf_scr.sv"
FILES = [RTL, HERE / "scr_check.cpp", HERE / "scr_check.py", HERE / "ref_wr.py"]
CELLS, KEY = 512, 24
HEAD = {"inputs_per_cell_most": 8, "two_pages_differ": [136, 371], "ones_in_a_pattern": [198, 314], "equal_in_a_row_of_pages_most": 4}


def main():
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_wr")) / "scr"
    build.mkdir(parents=True, exist_ok=True)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", os.environ.get("JOBS", "1"), "-Wall", "-O3", "-CFLAGS", "-O2",
                    "--top-module", "hbf_scr", "-Mdir", str(build), str(RTL), str(HERE / "scr_check.cpp")],
                   check=True, stdout=subprocess.DEVNULL)
    lines = subprocess.run([build / "Vhbf_scr"], check=True, capture_output=True, text=True).stdout.split("\n")
    zero, *cells = (int(x, 16) for x in lines[:1 + KEY])
    wrong, *n = map(int, lines[1 + KEY].split())
    taps = [sum((cells[b] >> j & 1) << b for b in range(KEY)) for j in range(CELLS)]
    row = {"command": "python tb/hbf_wr/scr_check.py", "sources": hashlib.sha256(b"".join(f.read_bytes() for f in FILES)).hexdigest()[:8],
           "inputs": 1 << KEY, "not_constant_xor_cells_per_input": wrong,
           "same_as_ref_wr": taps == ref_wr.TAPS.tolist() and [zero >> j & 1 for j in range(CELLS)] == ref_wr.CONST.tolist(),
           "inputs_per_cell_most": max(t.bit_count() for t in taps),
           "any_two_differ": n[0:2], "two_pages_differ": n[2:4], "two_planes_differ": n[4:6], "two_beats_differ": n[6:8],
           "ones_in_a_pattern": n[8:10], "equal_in_a_row_of_pages_most": n[10]}
    good = not wrong and row["same_as_ref_wr"] and row["any_two_differ"][0] > 0 and all(row[k] == v for k, v in HEAD.items())
    row["as_the_head_says"] = good
    print(json.dumps(row, indent=1))
    if "RTL" not in os.environ:
        (ROOT / "results/hbf_wr_scr.json").write_text(json.dumps(row, indent=1) + "\n")
    sys.exit(not good)


if __name__ == "__main__":
    main()
