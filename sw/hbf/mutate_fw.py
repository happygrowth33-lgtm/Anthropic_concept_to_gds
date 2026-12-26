#!/usr/bin/env python3
"""Planted faults for the programs of the base die: each has to be found by the named test of test_fw.py.

  python sw/hbf/mutate_fw.py --iss <folder with rv32.py> [--only text]
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# what it means, file, pattern, how often it stands there, what stands there instead, test, options
FAULTS = [
    ("the timer's high word stays 0", "main.c", r"\(int\)\(next - now\) > 0 \? hi \+ \(next < now\) : 0", 1, "0 * (hi + now)", "clock"),
    ("the alarm of the timer is one turn too late", "main.c", r"hi \+ \(next < now\)", 1, "hi + 1", "clock"),
    ("the sum of the image is never looked at", "main.c", r"ok = crc == w\[words\];", 1, "", "turned"),
    ("no sign of life while a sum is made", "common.c", r"if \(!\(words & 1023\)\) WD_FEED = WD_KEY;", 1, "", "full", "--bank", "15"),
    ("an image is never confirmed", "main.c", r"M_IMAGE = CONFIRM; ", 1, "", "image_runs"),
    ("CATTRIP is taken back when it is cool again", "main.c", r"if \(max >= trip && !tripped\) \{", 1,
     "if (max < trip && tripped) { tripped = 0; M_TRIP = HEAT(0); } if (max >= trip && !tripped) {", "heat"),
    ("the ROM starts an image without looking at its sum", "rom.c", r"<= TRIES && image_good\(\)", 1, "<= TRIES", "back"),
    ("the ROM tries for ever", "rom.c", r"\(sts >> 8 & 15\) <= TRIES && ", 1, "", "back"),
    ("the memory test never looks for a zero", "rom.S", r"    bnez a1, 8f\n", 3, "", "ram_bad"),
    ("the memory test never looks for a one", "rom.S", r"    bne a1, a[02], 8f\n", 2, "", "ram_bad"),
    ("the last pass of the memory test is missing", "rom.S", r"6:  lw a1, 0\(a0\)\n    bnez a1, 8f\n", 1, "6:\n", "ram_bad"),
    ("the memory test leaves out the last word", "rom.S", r"add sp, s1, t2 .*", 1, "add sp, s1, t2; addi sp, sp, -4", "ram_bad"),
    ("the program goes on over a bad cell", "rom.S", r"j 7b", 1, "j 9f", "ram_bad"),
]

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--iss", required=True)
ap.add_argument("--only", default="", help="only faults whose text contains this")
A = ap.parse_args()
left = 0
for what, name, old, n, new, test, *opt in FAULTS:
    if A.only not in what: continue
    with tempfile.TemporaryDirectory() as t:
        sw = Path(t) / "sw/hbf"
        shutil.copytree(HERE, sw, ignore=shutil.ignore_patterns("__pycache__"))
        text, k = re.subn(old, new, (sw / name).read_text())
        assert k == n, f"{what}: stands there {k} times, not {n}"
        (sw / name).write_text(text)
        r = subprocess.run([sys.executable, "-B", sw / "test_fw.py", "--iss", A.iss, *opt, test], capture_output=True, text=True)
    says = [x for x in (r.stdout + r.stderr).splitlines() if x.startswith("FAILED")]
    left += not (r.returncode and says)
    print(f"found: {what}: {says[0][8:140]}" if r.returncode and says else f"NOT FOUND: {what}" if not r.returncode else f"DOES NOT RUN: {what}: {(r.stderr or r.stdout)[-300:]}", flush=True)
print(f"{left} planted faults not found")
sys.exit(left > 0)
