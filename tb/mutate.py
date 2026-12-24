#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the RTL; every one must be caught."""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "mutants"
BUGS = [  # name, file, correct text, broken text, test set
    ("three pages per bank", "hbf_rd_lane.sv", "!bank_cnt[win_page[i][BANK_LG-1:0]][1]", "!(&bank_cnt[win_page[i][BANK_LG-1:0]])", "channel"),
    ("retry status ignored", "hbf_rd_lane.sv", "assign cp_done = cp_v && (cp_fatal || cp_give_up || !cp_retry);", "assign cp_done = cp_v;", "channel"),
    ("retry stage not copied", "hbf_rd_lane.sv", "retry_v ? retry_stage[retry_slot] : 3'd0", "3'd0", "channel"),
    ("slot freed on first pass", "hbf_rd_lane.sv", "assign slot_free    = dr_pg_end && dr_last_pass;", "assign slot_free    = dr_pg_end;", "channel"),
    ("output FIFO overruns", "hbf_rd_lane.sv", "2'(pop)) < 2'd2;", "2'(pop)) < 2'd3;", "channel"),
    ("INT4 low nibble unsigned", "pe_row.sv", "{neg[o*NIN+i], w[3:0]}", "{1'b0, w[3:0]}", "slice"),
    ("accumulator not cleared", "pe_row.sv", "y_hi[o] <= (s_first ? '0 : y_hi[o])", "y_hi[o] <= y_hi[o]", "slice"),
    ("wrong token batch on replay", "mac_tile.sv", "x_base <= pass_end ? '0 : xa + 1'b1;", "x_base <= '0;", "slice"),
]


def run(bug):
    name, file, good, bad, kind = bug
    d = WORK / name.replace(" ", "_")
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl", "tb"):
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    src = d / "rtl" / file
    text = src.read_text()
    assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
    src.write_text(text.replace(good, bad))
    arg = "BANK_LG=4" if kind == "channel" else "ROWS=16"
    p = subprocess.run([sys.executable, str(d / "tb/run.py"), kind, arg], cwd=d, capture_output=True, text=True,
                       env={**os.environ, "BUILD_ROOT": str(d / "build"), "SIM_OPT": "-O1"}, timeout=600)
    out = p.stdout + p.stderr
    failed = sorted({l.split()[1].split(".")[1] for l in out.splitlines() if " FAIL " in l and l.strip().startswith("**")})
    print(f"{'caught' if failed else 'MISSED'}  {name}: {', '.join(failed) or out[-300:]}", flush=True)
    return not failed


with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
    sys.exit(sum(ex.map(run, BUGS)))
