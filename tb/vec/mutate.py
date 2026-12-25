#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the function units; every one must be caught.
Then let the bench break one rule of the ports at a time; the assertion for that rule must fire.
Last, ask for sizes that a module cannot have; the build has to stop.

  python tb/vec/mutate.py            all of them
  ONLY=norm,topk PICK=<regular expression>          these test sets, names that match
  BUILD_ROOT is the place to work in; SIM_OPT=-O0 compiles faster and simulates slower

The unchanged copy runs first in every configuration: its tests have to pass there. Writes results/vec_bugs.json;
what did not run keeps its entry, "runs" tells what ran when.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/vec")) / "mutants"
BUGS = [  # name, file, correct text, broken text, test set
    # single functions
    ("halfway cases always rounded up", "vec_fix2f.sv", "up = half && (odd || m1[W-MW-2:0] != '0);", "up = half;", "fn"),
    ("negative sum without its plus one", "vec_fix2f.sv", "up = half || odd;", "up = half;", "fn"),
    ("sigmoid of large numbers", "vec_sigmoid.sv", "e1 > 8'd133 ? '1", "e1 > 8'd134 ? '1", "fn"),
    ("one table entry off by one", "vec_tables.sv", "7'd37: {base, slope} = 23'h", "7'd37: {base, slope} = 23'h400 + 23'h", "fn"),
    ("SiLU below the smallest number", "vec_silu.sv", "e > 0 && a[20]", "e >= 0 && a[20]", "fn"),
    ("E4M3 rounds up to its NaN code", "vec_e4m3.sv", "c >= 8'h7f", "c > 8'h7f", "fn"),
    ("odd FP4 code wins a tie", "fp4_quant.sv", "{b5[k], k % 2 == 1}", "{b5[k], 1'b0}", "fn"),
    ("a border between two scales", "fp4_quant.sv", "8'(f >= 7'd87)", "8'(f >= 7'd88)", "fn"),
    ("sign of the cosine in one quadrant", "rope_angles.sv", "q6[1] ^ q6[0]", "q6[1]", "fn"),
    # swiglu_q4
    ("gate meets the up number of its neighbour", "swiglu_lane.sv", ".a(y1[k+4])", ".a(y1[(k+1)%4+4])", "swiglu"),
    ("up number a cycle too early", "swiglu_lane.sv", "16'({1'b1, ud[7][6:0]})", "16'({1'b1, ud[6][6:0]})", "swiglu"),
    ("side band runs ahead of its word", "swiglu_q4.sv", ".ready(x_valid && x_ready)", ".ready(x_ready)", "swiglu"),
    ("one place too many in a queue", "vec_queue.sv", "free  <= (LG+1)'(1 << LG);", "free  <= (LG+1)'(1 << LG) + 1'b1;", "swiglu"),
    ("a word pushes out the one that waits", "vec_queue.sv", "assign pull = n != '0 && (!valid || ready);", "assign pull = n != '0;", "swiglu"),
    ("queue too short for the bursts of the tile", "swiglu_q4.sv", "parameter int Q_LG = 5", "parameter int Q_LG = 1", "expert"),
    # norm_rope_q8
    ("d*eps left out", "norm_rope_q8.sv", "first8 ? A_W'({m8, 16'd0}) : acc", "first8 ? '0 : acc", "norm"),
    ("exponent of the vector before", "norm_rope_q8.sv", "first[7] ? dp[7][15:8] : ea;", "ea;", "norm"),
    ("small beat not moved down", "norm_rope_q8.sv", "ds     <= at_most_31(ea_n - em7);", "ds     <= '0;", "norm"),
    ("gains run on where they should repeat", "norm_rope_q8.sv", "m_new  <= oc_pop || (m_end && o_same);", "m_new  <= oc_pop;", "norm"),
    ("angles given back one word early", "norm_rope_q8.sv", "m_vec == o_vecs && m_beat == AW'(7)", "m_vec == o_vecs && m_beat == AW'(6)", "norm"),
    ("next position while the angles of the last are made", "norm_rope_q8.sv", "!nxt_v && oc_room && ang_ready &&", "!nxt_v && oc_room &&", "norm"),
    ("rotation with a wrong sign", "norm_rope_q8.sv", "assign ycn = ys7 ^ cs[p][13];", "assign ycn = !(ys7 ^ cs[p][13]);", "norm"),
    ("vector buffer overrun", "norm_rope_q8.sv", "run && space != '0 && nq_room", "run && nq_room", "norm"),
    ("FP4 queue without a place", "norm_rope_q8.sv", "&& room8 && room4;", "&& room8;", "norm"),
    # block_topk
    ("sums compared without sign", "block_topk.sv", "typedef logic signed [IW-1:0] sum_t;", "typedef logic [IW-1:0] sum_t;", "topk"),
    ("maximum starts a head late", "block_topk.sv", "first[2] ? m2[b]", "first[1] ? m2[b]", "topk"),
    ("one local block too many", "block_topk.sv", "gap < (BN_W+1)'(n_local)", "gap <= (BN_W+1)'(n_local)", "topk"),
    ("insertion while the top leaves", "block_topk.sv", "kv[r] && (rp[r] ? above[1] : above[0])", "kv[r] && above[0]", "topk"),
    ("next list comes before there is room", "block_topk.sv", "x_v && !done && (!busy || pop || lead != '0)", "x_v && !done", "topk"),
    ("wrong key handed to the next row", "block_topk.sv", "above[CELLS-1] ? ck[CELLS-1] : kk[r]", "ck[CELLS-1]", "topk"),
    ("end of a list overtakes its last key", "block_topk.sv", "kf[r+1] <= kf[r];", "kf[r+1] <= r == 0 ? flip : kf[r];", "topk"),
    ("last key under the tag of the next query", "block_topk.sv", ".d({qu2.tag, key2, len2, last2})", ".d({o_qu.tag, key2, len2, last2})", "topk"),
    ("nine codes from a beat of eight", "block_topk.sv", "if (load) left <= (B_LG+1)'(BLK);", "if (load) left <= (B_LG+1)'(BLK + 1);", "topk"),
    ("list in rising order", "block_topk.sv", "kk[r] > ck[i]", "kk[r] < ck[i]", "topk"),
    ("length taken from the next query", "block_topk.sv", "key2[BN_W-1:0] == qu2.own ? qu2.len", "key2[BN_W-1:0] == n_qu.own ? n_qu.len", "topk"),
    ("subnormal scores", "vec_score16.sv", "assign down = 10'sd1 - e;", "assign down = 10'sd0 - e;", "topk"),
    # router_top4 and expert_lists
    ("higher number wins a tie", "router_top4.sv", "return {c.sum, c.not_e};", "return {c.sum, ~c.not_e};", "router"),
    ("best four of the token before", "router_top4.sv", "old = first[13] ? '0 : best;", "old = best;", "router"),
    ("bias of the beat before", "router_top4.sv", "assign b_raddr = bn[7];", "assign b_raddr = bn[8];", "router"),
    ("sum of tiny gates vanishes", "router_top4.sv", "8'(at[0].n - n_min)", "at[0].n", "router"),
    ("next token too early for the divider", "router_top4.sv", "pace <= 6'(WAIT);", "pace <= '0;", "router"),
    ("divider gets five cycles too few", "router_top4.sv", "localparam int GATES = 45;", "localparam int GATES = 40;", "router"),
    ("pass does not end", "expert_lists.sv", "none || one || row == '1", "none || one", "router"),
    ("list read from the bank being filled", "expert_lists.sv", "assign e_raddr = {eb, id};", "assign e_raddr = {fb, id};", "router"),
    ("table not cleared behind the reader", "expert_lists.sv", "assign x_we    = fill_wr || es == WIPE;", "assign x_we    = fill_wr;", "router"),
    ("two readers of the table at once", "expert_lists.sv", "ASK:     if (!fill_rd) es <= GET;", "ASK:     es <= GET;", "router"),
]
RULES = [  # assertion, what the neighbour does, bench, correct text, broken text, test set
    ("a_cfg", "a setting changes under way", "tb_swiglu.sv", "dut (.*);", "dut (.cfg_exp_i(dut.v != '0 && !y_valid ? ~cfg_exp_i : cfg_exp_i), .*);", "swiglu"),
    ("a_walk", "a word right behind a new setting", "tb_swiglu.sv", "dut (.*);", "dut (.cfg_exp_o(y_valid ? cfg_exp_o : ~cfg_exp_o), .*);", "swiglu"),
    ("a_cfg", "a setting changes under way", "tb_norm.sv", "dut (.*);", "dut (.cfg_exp_i(x_valid ? cfg_exp_i : ~cfg_exp_i), .*);", "norm"),
    ("a_x", "numbers change while they wait", "tb_norm.sv", "dut (.*);", "dut (.x_data(x_ready ? x_data : ~x_data), .*);", "norm"),
    ("a_cmd", "a command changes while it waits", "tb_norm.sv", "dut (.*);", "dut (.cmd_pos(cmd_ready ? cmd_pos : ~cmd_pos), .*);", "norm"),
    ("a_fp4", "odd number of beats for FP4", "tb_norm.sv", "dut (.*);", "dut (.cmd_beats(cmd_beats & ~AW'(cmd_fp4)), .*);", "norm"),
    ("a_rope", "rotation of a vector that is too short", "tb_norm.sv", "dut (.*);", "dut (.cmd_beats(cmd_rope ? AW'(5) : cmd_beats), .*);", "norm"),
    ("a_out", "command without an output format", "tb_norm.sv", "dut (.*);", "dut (.cmd_e4m3(1'b0), .*);", "norm"),
    ("a_in", "BF16 input that is no number", "tb_norm.sv", "dut (.*);", "dut (.x_data(x_data | {8{52'h7f80}}), .*);", "norm"),
    ("a_g", "gain that is no number", "tb_norm.sv", "dut (.*);", "dut (.gw_data(gw_data | {8{16'h7c00}}), .*);", "norm"),
    ("a_cmd", "the start value changes while a command waits", "tb_norm.sv", "dut (.*);", "dut (.cmd_deps(cmd_ready ? cmd_deps : ~cmd_deps), .*);", "norm"),
    ("a_cfg", "a setting changes under way", "tb_topk.sv", ".s_data({s1_data, s0_data}),", ".s_data({s1_data, s0_data}), .cfg_exp_i(s0_valid ? cfg_exp_i : ~cfg_exp_i),", "topk"),
    ("a_hold", "scores change while they wait", "tb_topk.sv", ".s_data({s1_data, s0_data})", ".s_data({s1_data, s0_ready ? s0_data : ~s0_data})", "topk"),
    ("a_query", "a query changes while it waits", "tb_topk.sv", ".s_data({s1_data, s0_data}),", ".s_data({s1_data, s0_data}), .q_tag(q_ready ? q_tag : ~q_tag),", "topk"),
    ("a_cfg", "a setting changes under way", "tb_router.sv", "dut (.*);", "dut (.cfg_bf16(l_valid ? cfg_bf16 : !cfg_bf16), .*);", "router"),
    ("a_share", "the experts of the stack change under way", "tb_router.sv", "dut (.*);", "dut (.cfg_first(l_valid ? cfg_first : '0), .*);", "router"),
    ("a_hold", "logits change while they wait", "tb_router.sv", "dut (.*);", "dut (.l_data(l_ready ? l_data : ~l_data), .*);", "router"),
    ("a_in", "logit that is no number", "tb_router.sv", "dut (.*);", "dut (.l_data(l_data | {8{52'h7f80}}), .*);", "router"),
    ("a_range", "experts of the stack in the wrong order", "tb_router.sv", "dut (.*);", "dut (.cfg_last(cfg_first - 1'b1), .*);", "router"),
]
REFUSED = ["topk K=24", "topk K=8", "topk K=32 Q_LG=2", "topk K=32 BN_W=3", "router EXPERTS=36", "router EXPERTS=32",
           "router EXPERTS=40 ROWS=24", "norm AW=3", "norm FW=35", "swiglu Q_LG=0"]         # sizes the modules cannot have
LIMIT = 7200            # seconds for one run; a loaded machine can need twenty minutes for what takes one
ARGS = {"fn": [], "swiglu": [], "expert": ["ROWS=4"], "norm": ["AW=7"], "topk": ["K=32"], "router": ["EXPERTS=40", "TOK_W=4", "ROWS=4"]}


def run(name, file, good, bad, kind):
    """What went wrong: names of failed tests and assertions."""
    d = WORK / name.replace(" ", "_").replace("*", "")
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl", "tb"):
        shutil.copytree(ROOT / sub / "vec", d / sub / "vec", ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("rtl/ram_1r1w.sv", "rtl/mac_tile_fp4.sv", "rtl/pe_group_fp4.sv", "rtl/pe_row_fp4.sv", "tb/m4.py"):
        shutil.copy(ROOT / f, d / f)
    if file:
        src = d / ("tb/vec" if file.startswith("tb_") else "rtl/vec") / file
        text = src.read_text()
        assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
        src.write_text(text.replace(good, bad))
    p = subprocess.run([sys.executable, str(d / "tb/vec/run.py"), kind, *ARGS[kind]], cwd=d, capture_output=True, text=True,
                       env={**os.environ, "BUILD_ROOT": str(d / "build"), "RESULTS": str(d / "results"), "SIM_OPT": os.environ.get("SIM_OPT", "-O1"), "JOBS": "1"}, timeout=LIMIT)
    out = p.stdout + p.stderr
    rows = [l.split() for l in out.splitlines() if l.strip().startswith("** test_")]
    rules = set(re.findall(r"Assertion failed in [\w.\[\]]*?\b(a_\w+)", out))
    if not rows and not rules:
        print(out[-1500:])
        raise SystemExit(f"{name}: no test ran")
    shutil.rmtree(d, ignore_errors=True)
    return sorted(r[1].split(".")[1] for r in rows if r[2] == "FAIL") + sorted(f"assertion {a}" for a in rules)


ONLY = [k for k in os.environ.get("ONLY", "").split(",") if k]
PICK = os.environ.get("PICK", "")


def picked(entries, kind, name):
    return [e for e in entries if (not ONLY or kind(e) in ONLY) and re.search(PICK, name(e))]


bugs, rules = picked(BUGS, lambda b: b[4], lambda b: b[0]), picked(RULES, lambda r: r[5], lambda r: r[1])
sizes = picked(REFUSED, lambda z: z.split()[0], str)
start = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
missed, caught_by, fired, stopped = 0, {}, {}, {}
for k in [k for k in ARGS if k in {b[4] for b in bugs} | {r[5] for r in rules}]:
    failed = run(f"unchanged {k}", None, "", "", k)
    print(f"{'FAILED' if failed else 'passed'}  unchanged design, {k} {' '.join(ARGS[k])}: {', '.join(failed) or 'all tests'}", flush=True)
    missed += bool(failed)
for bug in bugs:
    failed = run(*bug)
    caught_by[f"{bug[1]}: {bug[0]}"] = failed
    print(f"{'caught' if failed else 'MISSED'}  {bug[4]:7} {bug[0]}: {', '.join(failed)}", flush=True)
    missed += not failed
print(f"{len(bugs)} bugs planted, {sum(not f for f in caught_by.values())} missed")
for rule, name, file, good, bad, kind in rules:
    found = run(name, file, good, bad, kind)
    ok = f"assertion {rule}" in found
    fired[f"{file[3:-3]} {rule}: {name}"] = ok
    print(f"{'fired ' if ok else 'SILENT'}  {kind:7} {rule}: {name}" + ("" if ok else f", instead: {', '.join(found) or 'nothing'}"), flush=True)
    missed += not ok
print(f"{len(rules)} rules broken, {sum(not v for v in fired.values())} without a word")
for size in sizes:
    p = subprocess.run([sys.executable, str(ROOT / "tb/vec/run.py"), *size.split()], capture_output=True, text=True,
                       env={**os.environ, "BUILD_ROOT": str(WORK / "refused"), "RESULTS": str(WORK / "refused"), "JOBS": "1"}, timeout=LIMIT)
    stopped[size] = p.returncode != 0 and "size not supported" in p.stdout + p.stderr
    print(f"{'refused' if stopped[size] else 'BUILT'}  {size}", flush=True)
    missed += not stopped[size]
shutil.rmtree(WORK / "refused", ignore_errors=True)

file = Path(os.environ.get("RESULTS", ROOT / "results")) / "vec_bugs.json"
old = json.loads(file.read_text()) if (ONLY or PICK) and file.exists() else {}


def merged(part, new, order):
    both = {**old.get(part, {}), **new}
    return {k: both[k] for k in order if k in both}


b = merged("caught_by", caught_by, [f"{b[1]}: {b[0]}" for b in BUGS])
r = merged("rules", fired, [f"{r[2][3:-3]} {r[0]}: {r[1]}" for r in RULES])
z = merged("sizes", stopped, REFUSED)
log = old.get("runs", []) + [dict(start=start, only=",".join(ONLY), pick=PICK, bugs=len(bugs), rules=len(rules), sizes=len(sizes))]
file.write_text(json.dumps(dict(command="python tb/vec/mutate.py", planted=len(b), caught=sum(map(bool, b.values())), rules_broken=len(r), assertion_fired=sum(r.values()),
                                impossible_sizes=len(z), refused=sum(z.values()), runs=log, caught_by=b, rules=r, sizes=z), indent=1) + "\n")
sys.exit(bool(missed))
