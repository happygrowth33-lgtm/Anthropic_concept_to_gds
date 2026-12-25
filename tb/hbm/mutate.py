#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the controller or of the device model; every one must be caught.

  python tb/hbm/mutate.py            all of them
  ONLY=refresh,tag ...               those whose name contains one of the words

A controller bug meets the functional tests first (kind ctrl), then a millisecond of random traffic
(kind soak); a model bug the comparison with trace_check.py (kind pc). A build that fails counts as
a mistake in this list, not as a catch. Verdicts go to results/hbm_mutants.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbm")) / "mutants"
OUT = Path(os.environ.get("RESULTS_DIR", ROOT / "results")) / "hbm_mutants.json"
F, W, C, X, M = "rtl/hbm/hbm_front.sv", "rtl/hbm/hbm_rows.sv", "rtl/hbm/hbm_cols.sv", "rtl/hbm/hbm_ctrl.sv", "tb/hbm/hbm4_pc.sv"
BUGS = [  # name, file, correct text, broken text, settings that show it (default: preset 0)
    # order of requests
    ("read passes an older write", F, "rdep[r_ni]    <= rw_hit;", "rdep[r_ni]    <= '0;"),
    ("read passes a write of the same cycle", F, "if (w_new && same) rdep[r_ni][w_ni] <= 1'b1;", "if (1'b0) rdep[r_ni][w_ni] <= 1'b1;"),
    ("write passes an older read", F, "wdep[w_ni]    <= wr_hit;", "wdep[w_ni]    <= '0;"),
    ("write job grows while a read waits for it", F, "|| (r_new && rw_hit[w_tail]) ||", "||"),
    ("port K passes an older write", F, "kdep[k_free] <= k1_wh & ~w_done_m;", "kdep[k_free] <= '0;"),
    ("same block keeps its row open", F, "!kgot[i][k0_blk]", "!kblk[i][k0_blk]"),
    ("write buffer space is lost", F, "(wfirst[w_rel][OFF_W-1:1]) + 1'b1;", "(wfirst[w_rel][OFF_W-1:1]);"),
    ("division by three wrong for one remainder", "rtl/hbm/hbm_pkg.sv", "part < 4'd6 ? 2'd1", "part < 4'd7 ? 2'd1"),
    # rows and refresh
    ("write recovery forgotten", W, "9'(close_wr ? l_wra : l_rda)", "9'(l_rda)"),
    ("tRC not watched", W, "trc[p] <= l_rc;", "trc[p] <= '0;"),
    ("columns do not wait for tRCD", W, "rcd[p] <= op_wr ? l_rcdw : l_rcdr;", "rcd[p] <= '0;"),
    ("refresh of an open bank", W, "m_idle   <= ~done & idle;", "m_idle   <= ~done;"),
    ("refresh round starts too early", W, "round_cnt <= l_round;", "round_cnt <= '0;"),
    ("refresh never goes first", W, "late     <= debt >= 8'(cfg.ref_max);", "late     <= 1'b0;"),
    ("second refresh of a pair too early", W, "op == ROW_REF ? cfg.t_rref : 5'd2", "op == ROW_REF ? 5'(cfg.t_rrd) : 5'd2"),
    ("activates one cycle too dense", W, "n_act   <= 6'(cfg.t_act) - 1'b1;", "n_act   <= 6'(cfg.t_act) - 2'd2;"),
    ("explicit precharge forgotten", W, "pc_v   <= pre_rq != '0;", "pc_v   <= 1'b0;"),
    ("attention rows open in front of the ring", W, "(k_late || !(k_run ? near[kj[i].pb] : far[kj[i].pb]))", "1'b1"),
    ("reads take the bank pair that a write waits for", W, "((w_waits && wq.pb == rq.pb) ||", "("),
    ("reads open rows in front of the writes", W, "|| (w_open && w_path[rq.pb]))", ")"),
    ("attention rows open while writes are left behind", W, "w_behind && rq_v ? 0 : ", ""),
    ("writes can shut reads out for ever", W, " && !r_held[HELD_W];", ";"),
    ("new read job closed because of the old one", F, " == yield_pb && !r_new;", " == yield_pb;"),
    # columns, data bus, tags
    ("write distances of the stack IDs swapped", C, "e_gap = same ? cfg.g_ww : cfg.g_wx;", "e_gap = same ? cfg.g_wx : cfg.g_ww;"),
    ("read to write one clock short", C, "e_gap = cfg.g_rw;", "e_gap = cfg.g_rw - 7'd1;"),
    ("write to read one clock short", C, "e_gap = cfg.g_wr;", "e_gap = cfg.g_wr - 7'd1;"),
    ("place inside the cycle forgotten", C, "since <= 7'(nck) - 7'(ph);", "since <= 7'(nck);"),
    ("half pair writes both words", C, "m: {!(w_fin && wc_l0[w_sel]), !wc_f1[w_sel]}", "m: 2'b11"),
    ("half pair closes one bank only", C, "ap: w_fin && !wc_l0[w_sel] && !wc_f1[w_sel]", "ap: w_fin"),
    ("tag of another block", C, "kn_tag <= kj_tag[ko_i][ko_b];", "kn_tag <= kj_tag[ko_i][0];"),
    ("return buffer overruns", C, "room_r   <= nx_r <= (RB_LG+2)'(ROOM);", "room_r   <= 1'b1;", "PRESET=1"),
    ("share of port K computed without sign", C, "logic signed [BAL_W-1:0]    share, bal_k;", "logic [BAL_W-1:0]           share, bal_k;"),
    ("due writes cut port K off its share", C, "&& w_want && !k_more &&", "&& w_want &&"),
    ("port K catches up without limit", C, "&& !quiet && k_cnt != 5'(K_MOST);", "&& !quiet;"),
    ("reads get no part while writes are due", C, "(wr_mode ? cfg.w_len : cfg.r_len)", "(wr_mode ? cfg.w_len : 8'd0)"),
    ("writes left behind are forgotten", C, "w_left  <= w_waits;", "w_left  <= 1'b0;"),
    ("read job closed late never ends", C, "assign r_dry  = rs_v && rs_fin && rs_col == rs_lim;", "assign r_dry  = 1'b0;"),
    ("read sent before its second word is asked for", C, "(COL_W+1)'(rl.last[0] || rl.sealed)", "(COL_W+1)'(1'b1)"),
    ("write waits for ever behind reads", C, "w_time[11:4] >= cfg.w_age ||", ""),
    # read data path
    ("words of a pair swapped", "rtl/hbm/hbm_ret.sv", "f_m[0] ? rdata[0 +: DW] : rdata[DW +: DW]", "f_m[0] ? rdata[DW +: DW] : rdata[0 +: DW]"),
    ("end of block one word early", X, "assign kd_last = k_last && k_end;", "assign kd_last = k_last;"),
    # the judge itself
    ("model: tFAW counts three activates", M, "rule(early(faw[3], T.tFAW), V_tFAW);", "rule(early(faw[2], T.tFAW), V_tFAW);"),
    ("model: auto-precharge ignores tRAS", M, "if (t_act[b] + 1 + longint'(T.tRAS) > t_close)", "if (1'b0)"),
    ("model: write to read in one group unchecked", M, "if (i == g) rule(early(g_wr[i], T.WL + T.BL + T.tWTRL), V_tWTRL);", ""),
    ("model: refresh sets of the stack IDs mixed", M, "ref_done[s][{c.bg, c.ba}] = 1'b1;", "ref_done[0][{c.bg, c.ba}] = 1'b1;"),
    ("model: tCCDR one clock short", M, "early(g_rd[i], T.tCCDR)", "early(g_rd[i], T.tCCDR - 1)"),
    ("model: activate counted from its first edge", M, "early(t_act[b] + 1, c.wr", "early(t_act[b], c.wr"),
]


def test(d, kind, args, env):
    """Names of the failing tests or assertions; None if it did not even build."""
    p = subprocess.run([sys.executable, "-B", str(d / "tb/hbm/run.py"), kind, *args], cwd=d, capture_output=True, text=True, timeout=1200,
                       env={**os.environ, "BUILD_ROOT": str(d / "build"), "RESULTS_DIR": str(d / "results"), "SIM_OPT": "-O1", "JOBS": "1", **env})
    out = p.stdout + p.stderr
    if not re.search(r"running test_\w+\.\w+", out):
        return None
    hits = [ln.split()[1].split(".")[1] for ln in out.splitlines() if " FAIL " in ln and ln.strip().startswith("**")]
    hits += [f"assertion {a}" for a in re.findall(r"Assertion failed in \S*?\.(a_\w+)", out)]
    return sorted(set(hits)) if p.returncode else []


def run(bug):
    name, file, good, bad, *more = bug
    d = WORK / re.sub(r"\W+", "_", name)
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl/hbm", "tb/hbm"):
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", d / "rtl")
    text = (d / file).read_text()
    assert text.count(good) == 1, f"{name}: text found {text.count(good)} times"
    (d / file).write_text(text.replace(good, bad))
    args = ["RATE=9375", *more]
    steps = [("pc", args, {})] if file == M else [("ctrl", ["N_PC=1", *args], {}), ("soak", ["N_PC=1", *args], {"US": "1000"})]
    verdict = "MISSED"
    for kind, a, env in steps:
        hits = test(d, kind, a, env)
        if hits is None:
            verdict = f"DOES NOT BUILD ({kind})"
            break
        if hits:
            verdict = f"{kind}: {', '.join(hits)}"
            break
    shutil.rmtree(d, ignore_errors=True)
    print(f"{'caught' if ': ' in verdict else 'NOT CAUGHT'}  {name}: {verdict}", flush=True)
    return verdict


words = [w for w in os.environ.get("ONLY", "").split(",") if w]
todo = [b for b in BUGS if not words or any(w in b[0] for w in words)]
found = json.loads(OUT.read_text()) if words and OUT.exists() else {}
for b in todo:
    found[b[0]] = run(b)
    OUT.write_text(json.dumps(found, indent=1))
missed = [n for n, v in found.items() if ": " not in v]
print(f"{len(found)} bugs, {len(found) - len(missed)} caught, not caught: {missed}")
sys.exit(len(missed))
