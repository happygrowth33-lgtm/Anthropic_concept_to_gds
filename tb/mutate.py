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
    # FP4 tile
    ("FP4 largest code misread", "pe_row_fp4.sv", "3'd7: mag = 4'd12;", "3'd7: mag = 4'd10;", "fp4"),
    ("FP4 small scale taken as normal", "pe_row_fp4.sv", "sig = {c[6:3] != 0, c[2:0]};", "sig = {1'b1, c[2:0]};", "fp4"),
    ("FP4 block sum loses its sign", "pe_row_fp4.sv", "ACC_W'($signed(s_p[o]))", "ACC_W'(s_p[o])", "fp4"),
    ("FP4 scales of the wrong block", "mac_tile_fp4.sv", "assign sel = beat[2:0] - 3'd1;", "assign sel = beat[2:0];", "fp4"),
    # way through HBM, with a ring that holds one expert so that it wraps and fills up
    ("ring space reused under a read", "weight_stage.sv", "end else if (!gone[HA_W]) begin", "end else begin", "m4"),
    ("ring overfilled", "weight_stage.sv", "cfg_stage && ring_room", "cfg_stage", "m4"),
    ("read back without buffer space", "weight_stage.sv", "rs == R_READ && !f_res[FIFO_LG]", "rs == R_READ", "m4"),
    ("staged group misnamed", "weight_stage.sv", "rq[rq_wp] <= {r_i, p_rp[r_i],", "rq[rq_wp] <= {r_i, 6'd0,", "m4"),
    ("staged weights meet wrong tokens", "weight_stage.sv", "sg_x[1]     <= o_x;", "sg_x[1]     <= sg_x[0];", "m4"),
    ("page padding taken as weights", "weight_stage.sv", "else if (cfg_pad[s_kind] != '0)  ss <= S_PAD;", "else if (1'b0)  ss <= S_PAD;", "m4"),
]
ARGS = {"channel": ["BANK_LG=4"], "slice": ["ROWS=16"], "fp4": ["ROWS=8"], "m4": ["ROWS=4", "HA_W=9", "FIFO_LG=5"]}
ENV = {"m4": dict(FUNC="1", SMALL="1", LAYERS="3", EXPERTS="6")}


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
    p = subprocess.run([sys.executable, str(d / "tb/run.py"), kind, *ARGS[kind]], cwd=d, capture_output=True, text=True,
                       env={**os.environ, **ENV.get(kind, {}), "BUILD_ROOT": str(d / "build"), "SIM_OPT": "-O1", "JOBS": "1"}, timeout=600)
    out = p.stdout + p.stderr
    failed = sorted({l.split()[1].split(".")[1] for l in out.splitlines() if " FAIL " in l and l.strip().startswith("**")})
    print(f"{'caught' if failed else 'MISSED'}  {name}: {', '.join(failed) or out[-300:]}", flush=True)
    return not failed


ONLY = os.environ.get("ONLY", "").split(",")             # test sets, all if empty
with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
    sys.exit(sum(ex.map(run, [b for b in BUGS if ONLY == [""] or b[4] in ONLY])))
