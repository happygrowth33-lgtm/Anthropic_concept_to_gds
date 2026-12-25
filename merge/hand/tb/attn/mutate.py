#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the FP8 tile; every one must be caught.

  python tb/attn/mutate.py                 all bugs -> results/attn_mutants.json
  ONLY=exp,norm python tb/attn/mutate.py   the test sets named
  NAMES=mask python tb/attn/mutate.py      the bugs with this word in their name
  OBJCACHE=ccache python tb/attn/mutate.py compile only what the bug changes, if ccache is there
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "mutants"
OUT = ROOT / "results/attn_mutants.json"
BUGS = [  # name, file, correct text, broken text, test set
    # arithmetic
    ("subnormals read as normal numbers", "attn_pkg.sv", "c[6:3] != 0 ? {1'b1, c[2:0]} : {c[2:0], 1'b0}", "{1'b1, c[2:0]}", "tile"),
    ("sign lost in the sum over beats", "fp8_row_core.sv", "y_old[Y_W-1:S_W+1] - 1'b1", "y_old[Y_W-1:S_W+1]", "tile"),
    ("old sums not shifted", "fp8_row_core.sv", ".en, .d(d_q)", ".en, .d('0)", "tile"),
    ("running sums not cleared for a new job", "fp8_row_core.sv", "assign en = v[3] && b3.vp && !b3.j0;", "assign en = v[3] && b3.vp;", "tile"),
    ("threshold one too high", "attn_exp.sv", "12'd2638", "12'd2639", "exp"),
    ("score rounded towards zero", "attn_exp.sv", "b_s = $signed(b_m[0] + b_m[1]) >>> cfg_k;", "b_s = $signed(b_m[0] + b_m[1]) / $signed(M_W'(1) << cfg_k);", "exp"),
    ("no saturation at the lower end", "attn_exp.sv", "(&b_s[M_W-1:S_W-1] || ~|b_s[M_W-1:S_W-1])", "(b_s[M_W-1] || ~|b_s[M_W-1:S_W-1])", "exp"),
    ("half of the smallest number rounded up", "attn_exp.sv", "I_W'(17): prob = P_W'(nz);", "I_W'(17): prob = P_W'(1);", "exp"),
    ("rise beyond 63 wraps", "attn_exp.sv", "|rise[I_W-1:D_W] ? '1 : rise[D_W-1:0]", "rise[D_W-1:0]", "exp"),
    ("quotient rounded without the remainder", "attn_norm.sv", "st = |y.r || |y.t[T_W-1:ND] || (hi && q[0]);", "st = |y.t[T_W-1:ND] || (hi && q[0]);", "norm"),
    ("empty denominator not caught", "attn_norm.sv", "z2[g] <= a1[g] == '0 || b1 == '0;", "z2[g] <= a1[g] == '0;", "norm"),
    # masks and references
    ("masked token counts in the maximum", "attn_exp.sv", "c_hit    = !c_msk && (", "c_hit    = (", "tile"),
    ("masked token gets a probability", "attn_exp.sv", "q_p[i] <= w_msk[i] ? '0 : prob(", "q_p[i] <= prob(", "tile"),
    ("mask of the block after", "attn_exp.sv", "assign w_msk = {w_mskd, |(go[NT-1:0] & mb)};",
     "assign w_msk = {|(go[NT+2:3] & mb), |(go[NT+1:2] & mb), |(go[NT:1] & mb), |(go[NT-1:0] & mb)};", "exp"),
    ("old maximum survives a new job", "attn_exp.sv", "mr_ok[c_r] && !(c_j0 && c_t == '0);", "mr_ok[c_r];", "tile"),
    # Without effect on a result, the sums are still zero then; the unit test compares the rise itself.
    ("reference of an empty start", "attn_exp.sv", "e_j0 || !mc_ok[e_r] ? '0", "e_j0 ? '0", "exp"),
    # order and time
    ("value pass too early", "attn_pkg.sv", "P_GAP = 26;", "P_GAP = 25;", "tile"),
    ("bank reused before its sums are out", "attn_seq.sv", "(acc_busy | ld_pend)", "ld_pend", "tile"),
    ("job does not wait for its last operand word", "attn_seq.sv", "(acc_busy | ld_pend)", "acc_busy", "tile"),
    ("bank released before the last row is through", "attn_seq.sv", "4'(rel[ROWS+1][i])", "4'(rel[1][i])", "tile"),
    ("outputs follow each other too closely", "attn_seq.sv", "|j.tok[TOK_W-1:2] ? j.tok[5:0] - 1'b1 : 6'd3;", "|j.tok[TOK_W-1:2] ? j.tok[5:0] - 6'd2 : 6'd3;", "tile"),
    ("weights taken before they have come", "attn_seq.sv", "kp != ap && words[kp[SLOT_LG-1:0]][4] &&", "kp != ap && words[kp[SLOT_LG-1:0]][3] &&", "tile"),
    ("words counted over all blocks", "attn_kvbuf.sv", "cnt[kd_slot] <= cnt[kd_slot] + 1'b1;", "cnt <= {(1 << SLOT_LG){cnt[0] + 1'b1}};", "tile"),
    ("last block of the weights one beat short", "attn_seq.sv", "6'(KB - 1) : f_left[5:0] - 1'b1}", "6'(KB - 1) : f_left[5:0] - 6'd2}", "tile"),
    ("sums collide with a load", "attn_load.sv", "localparam int WB = 5;", "localparam int WB = 6;", "tile"),
    # way out
    ("result FIFO overruns", "attn_seq.sv", "assign last_ok  = sp == '0 && room_q;", "assign last_ok  = sp == '0;", "tile"),
    ("room promised twice", "attn_seq.sv", "|j.tok[TOK_W-1:2] ? j.tok[5:0] - 1'b1 : 6'd3;", "j.tok[5:0] - 1'b1;", "ports"),
    ("job names overrun", "attn_yport.sv", "i_wp - i_rp <= 3'd2", "i_wp - i_rp <= 3'd3", "tile"),
    ("partial sums out of order", "attn_yport.sv", "pb_d[0] <= pb_v[1] ? pb_d[1] : p_data;", "pb_d[0] <= p_data;", "tile"),
    ("spare word lost", "attn_fifo.sv", "s_v ? !pop : q_v && m_re && !pop;", "s_v ? !pop : q_v && m_re && pop;", "tile"),
    ("more quotients than room", "attn_norm.sv", "j_wp != j_rp && !used[F_LG] &&", "j_wp != j_rp &&", "norm"),
    ("bank released before its last row is read", "attn_norm.sv", "issue && job_end};", "issue && word == '0 && TOK_W'(row) == jr.tok - 1'b1};", "tile"),
    ("rows counted from the first port on", "attn_seq.sv", "N_W1'(int'(tok) - p * NR)", "N_W1'(tok)", "two"),
    ("long product stays in its bank", "attn_seq.sv", "j.bank ^ (WIDE && ob[XA_W-1]);", "j.bank;", "half"),
    ("forbidden code among the inputs", "tb/attn/ref.py", "if c & 0x7F != 0x7F]", "if c != 0xFF]", "tile"),
    ("value pass reads the wrong tokens", "attn_kvbuf.sv", "rd_vp ? 4'(b) - r0 : r0", "rd_vp ? 4'(b) + r0 : r0", "tile"),
]
ARGS = {"tile": ["tile", "ROWS=4"], "half": ["tile", "ROWS=4", "BANK_LG=6"], "ports": ["tile", "ROWS=8", "NR=8", "YF_LG=4"],
        "two": ["tile", "ROWS=16", "NR=8", "YF_LG=4"],
        "exp": ["exp"], "norm": ["norm", "ROWS=8"]}


def run(bug):
    """-> the assertion or the tests that noticed, None if nothing did"""
    name, file, good, bad, kind = bug
    d = WORK / "copy"                               # always the same place: paths are part of the compiled code
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl/attn", "tb/attn"):
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", d / "rtl")
    src = d / (file if "/" in file else "rtl/attn/" + file)
    text = src.read_text()
    assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
    src.write_text(text.replace(good, bad))
    p = subprocess.run([sys.executable, str(d / "tb/attn/run.py"), *ARGS[kind]], cwd=d, capture_output=True, text=True,
                       env={**os.environ, "BUILD_ROOT": str(d / "build"), "SIM_OPT": "-O1", "JOBS": "1", "FAILFAST": "1"}, timeout=1200)
    out = p.stdout + p.stderr
    table = re.findall(r"\*\* test_attn\w*\.(\w+) +(PASS|FAIL) +([\d.]+)", out)
    if not table:                                   # a bug that does not even build proves nothing
        sys.exit(f"{name}: no simulation\n{out[-3000:]}")
    failed = [n for n, r, ns in table if r == "FAIL" and float(ns) > 0]     # after an assertion or a wrong result the rest does not run
    stop = re.search(r"Assertion failed in \S*?\.(a_\w+)", out)
    shutil.rmtree(d, ignore_errors=True)
    return (f"assertion {stop[1]} in {failed[0]}" if stop else ", ".join(failed)) or None


def main():
    only = [k for k in os.environ.get("ONLY", "").split(",") if k]
    names = [k for k in os.environ.get("NAMES", "").split(",") if k]        # parts of names
    old = json.loads(OUT.read_text())["bugs"] if OUT.exists() else {}
    res = {b[0]: old[b[0]] for b in BUGS if b[0] in old}
    missed = 0
    for b in BUGS:
        if (only and b[4] not in only) or (names and not any(n in b[0] for n in names)):
            continue
        how = run(b)
        missed += how is None
        print(f"{'caught' if how else 'MISSED'}  {b[0]}: {how}", flush=True)
        res[b[0]] = dict(file=b[1], test_set=" ".join(ARGS[b[4]]), caught_by=how)
        OUT.write_text(json.dumps(dict(command="python tb/attn/mutate.py", planted=len(BUGS), run=len(res),
                                       caught=sum(r["caught_by"] is not None for r in res.values()), bugs=res), indent=1) + "\n")
    print(f"{sum(r['caught_by'] is not None for r in res.values())} of {len(BUGS)} planted bugs caught")
    sys.exit(missed)


main()
