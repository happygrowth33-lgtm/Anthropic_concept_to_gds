#!/usr/bin/env python3
"""Plant one bug at a time in the controller or in the device model; every one must be caught.

  python tb/hbm/mutate.py            all of them, after a run without any
  ONLY=refresh,tag ...               those whose name contains one of the words

All bugs sit in one copy of the design, each behind a switch, and a run turns on exactly one
(+planted=<number>). So one program per kind and preset is enough. A controller bug meets the test
that ought to see it, then all functional tests (kinds ctrl and pieces), then a millisecond of random
traffic (kind soak); a model bug the comparison with trace_check.py (kind pc); a mistake in the reference
(tb_hbm.sv, test_ctrl.py) has to fail on a controller that is right. With no bug turned on the same
programs have to pass everything. Verdicts go to results/hbm_mutants.json.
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
P, F, W, C = (f"rtl/hbm/hbm_{n}.sv" for n in ("pkg", "front", "rows", "cols"))
M, B, Y = "tb/hbm/hbm4_pc.sv", "tb/hbm/tb_hbm.sv", "tb/hbm/test_ctrl.py"      # device model, bench, Python client
SMALL = "address_map|odd_pieces|newest_value|random_mix"        # short tests with traffic of every kind
BUGS = [  # name, file, correct text, broken text (statements end with a semicolon, others are expressions), first test (kind ctrl, or kind:test), settings
    # order of requests
    ("read passes an older write", F, "rdep[r_ni]    <= rw_hit;", "rdep[r_ni]    <= '0;", "newest_value"),
    ("read passes a write of the same cycle", F, "if (w_new && same) rdep[r_ni][w_ni] <= 1'b1;", "", "newest_value"),
    ("read passes a write that waits at the port", F, "w_room && rj_cnt <= (RJ_LG+1)'(RJ - 3)", "rj_cnt <= (RJ_LG+1)'(RJ - 3)", "read_behind_a_waiting_write"),
    ("write passes an older read", F, "wdep[w_ni]    <= wr_hit;", "wdep[w_ni]    <= '0;", "newest_value"),
    ("write job grows while a read waits for it", F, "(r_new && rw_hit[w_tail])", "1'b0", "newest_value|random_mix"),
    ("port K passes an older write", F, "kdep[k_free] <= k1_wh & ~w_done_m;", "kdep[k_free] <= '0;", "random_mix"),
    ("same block keeps its row open", F, "!kgot[i][k0_blk]", "!kblk[i][k0_blk]", "refresh_keeps_up"),
    ("write buffer space is lost", F, "(COL_W+1)'(wfirst[w_rel][OFF_W-1:1]) + 1'b1", "(COL_W+1)'(wfirst[w_rel][OFF_W-1:1])", "odd_pieces"),
    ("division by three wrong for one remainder", P, "part < 4'd6", "part < 4'd7", "address_map"),
    ("new read job closed because of the old one", F, "r_yield <= yield_v && ract[r_tail] && rplace[r_tail][ROW_W +: PB_W] == yield_pb && !r_new;",
     "r_yield <= yield_v && ract[r_tail] && rplace[r_tail][ROW_W +: PB_W] == yield_pb;", "random_mix"),
    # rows and refresh
    ("write recovery forgotten", W, "9'(close_wr ? l_wra : l_rda)", "9'(l_rda)", "odd_pieces"),
    ("tRC not watched", W, "trc[p] <= l_rc;", "trc[p] <= '0;", SMALL),
    ("columns do not wait for tRCD", W, "rcd[p] <= op_wr ? l_rcdw : l_rcdr;", "rcd[p] <= '0;", "address_map"),
    ("refresh of an open bank", W, "m_idle   <= ~done & idle;", "m_idle   <= ~done;", "refresh_keeps_up"),
    ("refresh round starts too early", W, "round_cnt <= l_round;", "round_cnt <= '0;", "refresh_keeps_up"),
    ("refresh never goes first", W, "late     <= debt >= 8'(cfg.ref_max);", "late     <= 1'b0;", "refresh_keeps_up"),
    ("second refresh of a pair too early", W, "op == ROW_REF ? cfg.t_rref : 5'd2", "op == ROW_REF ? 5'(cfg.t_rrd) : 5'd2", "address_map|random_mix"),
    ("activates one cycle too dense", W, "n_act   <= 6'(cfg.t_act) - 1'b1;", "n_act   <= 6'(cfg.t_act) - 6'd2;", "sustained_rates"),
    ("explicit precharge forgotten", W, "pc_v   <= pre_rq != '0;", "pc_v   <= 1'b0;", "odd_pieces"),
    ("attention rows open in front of the ring", W, "(k_late || !(k_run ? near[p] : far[p]))", "1'b1", "ring_comes_first"),
    ("attention rows open in the way of a write phase", W, "if (w_open) near[p] <= 1'b1;", "", "flash_never_waits"),
    ("attention rows open while writes are left behind", W, "w_behind && rq_v", "1'b0", "flash_never_waits"),
    ("reads take the bank pair that a write waits for", W, "(w_waits && wq.pb == rq.pb)", "1'b0", "nobody_is_shut_out|flash_never_waits"),
    ("reads open rows in front of the writes", W, "(w_open && w_path[rq.pb])", "1'b0", "flash_never_waits"),
    ("writes can shut reads out for ever", W, "r_way && !r_held[HELD_W]", "r_way", "nobody_is_shut_out"),
    ("last rows of the streams outlive a reset", W, "{w_at, r_at} <= '0;", "", "reset_forgets_everything"),
    # columns, data bus, tags
    ("write distances of the stack IDs swapped", C, "e_gap = same ? cfg.g_ww : cfg.g_wx;", "e_gap = same ? cfg.g_wx : cfg.g_ww;", "sustained_rates"),
    ("read to write one clock short", C, "e_gap = cfg.g_rw;", "e_gap = cfg.g_rw - 7'd1;", "newest_value|random_mix"),
    ("write to read one clock short", C, "e_gap = cfg.g_wr;", "e_gap = cfg.g_wr - 7'd1;", "newest_value|random_mix"),
    ("place inside the cycle forgotten", C, "since <= 7'(nck) - 7'(ph);", "since <= 7'(nck);", "address_map|sustained_rates"),
    ("half pair writes both words", C, "{!(w_fin && wc_l0[w_sel]), !wc_f1[w_sel]}", "2'b11", "odd_pieces"),
    ("half pair closes one bank only", C, "w_fin && !wc_l0[w_sel] && !wc_f1[w_sel]", "w_fin", "odd_pieces"),
    ("tag of another block", C, "kn_tag <= ko_tag[ko_b];", "kn_tag <= ko_tag[0];", "tags"),
    ("return buffer overruns", C, "room_r   <= nx_r <= (RB_LG+2)'(ROOM);", "room_r   <= 1'b1;", "sustained_rates", "PRESET=1"),
    ("share of port K compared without sign", C, "bal_k < -$signed(BAL_W'(SPENT))", "$unsigned(bal_k) < $unsigned(-$signed(BAL_W'(SPENT)))", "share_of_port_k"),
    ("due writes cut port K off its share", C, "!k_more", "1'b1", "share_of_port_k"),
    ("port K catches up without limit", C, "!quiet && k_cnt != 8'(K_MOST)", "!quiet", "share_of_port_k"),
    ("reads get no part while writes are due", C, "(wr_mode ? cfg.w_len : cfg.r_len)", "(wr_mode ? cfg.w_len : 8'd0)", "sustained_rates|nobody_is_shut_out"),
    ("writes left behind are forgotten", C, "w_left  <= w_waits;", "w_left  <= 1'b0;", "flash_never_waits"),
    ("read job closed late never ends", C, "rs_v && rs_fin && rs_col == rs_lim", "1'b0", "odd_pieces"),
    ("read sent before its second word is asked for", C, "(COL_W+1)'(rl.last[0] || rl.sealed)", "(COL_W+1)'(1'b1)", "odd_pieces|newest_value"),
    ("write waits for ever behind reads", C, "w_time[11:4] >= cfg.w_age", "1'b0", "old_write_is_sent"),
    # read data path
    ("words of a pair swapped", "rtl/hbm/hbm_ret.sv", "f_m[0] ? rdata[0 +: DW] : rdata[DW +: DW]", "f_m[0] ? rdata[DW +: DW] : rdata[0 +: DW]", "address_map"),
    ("end of block one word early", "rtl/hbm/hbm_ctrl.sv", "k_last && k_end", "k_last", "tags"),
    # port K asks for single words
    ("one word of the mask is always read", C, "ks_w     <= km_mask;", "ks_w     <= km_mask | (km_mask == '1 ? '0 : 16'h0100);", "pieces:every_mask"),
    ("one bit of the mask is ignored", F, "k_words[kr_tag] <= kr_mask;", "k_words[kr_tag] <= kr_mask & (kr_mask[14:0] == '0 ? '1 : 16'h7fff);", "pieces:every_mask"),
    ("a lonely word is read as a pair", C, "kg_p == 2'b11 && ^kg_end ? 2'b01 : kg_p", "2'b11", "pieces:only_what|every_mask"),
    ("words of the mask of the tag beside", F, "k_words[km_tag]", "k_words[km_tag ^ TAG_W'(k_units == 6'd7)]", "pieces:tags_again"),
    ("wrong bank opened", W, "ph_row_lane <= !op_v || op_m == 2'b10;", "ph_row_lane <= !op_v;", "pieces:every_mask"),
    ("both banks opened for one word", W, "op_m      <= pick_m;", "op_m      <= 2'b11;", "pieces:only_what"),
    ("a request joins a row that is open in the other bank only", F, "(k0_m & ~km[i]) == '0", "1'b1", "pieces:one_block|collisions"),
    ("bank closed with the first word of the last request", C, "(kg_m & kg_end) != '0", "(kg_m & kg_end) != '0 || (ks_fin && ks_all && !ks_whole)", "pieces:every_mask"),
    ("a last pair of one bank closes both", C, "kg_p == 2'b11 && ^kg_end ? 2'b01 : kg_p", "kg_p", "pieces:every_mask"),
    ("second bank of a row stays open", C, "!kn_two || ((km_mask & 16'haaaa) != '0 && (km_mask & 16'h5555) != '0)", "1'b1", "pieces:collisions|one_block"),
    ("last word not marked if it is an odd one alone", C, "last: kg_last,", "last: kg_last && kg_m != 2'b10,", "pieces:every_mask"),
    ("last mark with the last pair, not with its last word", "rtl/hbm/hbm_ret.sv", "q_odd  <= !f_m[0];", "q_odd  <= f_m == 2'b10 && !q_odd;", "pieces:every_mask"),
    ("lonely words count as one in the return buffer", C, "(RB_LG+2)'(2) : '0", "(RB_LG+2)'(h.m[0]) + (RB_LG+2)'(h.m[1]) : '0", "pieces:tags_again"),
    ("single activates are not counted for tFAW", W, "else if (op_m != 2'b11)     faw <= {faw_n[2:0], l_faw};", "else if (op_m != 2'b11)     faw <= faw_n;", "pieces:tags_again"),
    ("single activates one cycle too dense", W, "n_one   <= 6'(cfg.t_one) - 1'b1;", "n_one   <= 6'(cfg.t_one) - 6'd2;", "pieces:tags_again"),
    ("odd bank opened as early as the even one", W, "(kj[i].m != 2'b10 || ok_for[kj[i].pb] == 2'd3)", "1'b1", "pieces:one_block|tags_again"),
    ("lonely words of two stack IDs too close", C, "(pv_m[1] ? 7'd0 : 7'd2)", "7'd2", "pieces:tags_again"),
    ("odd then even word too close", C, "r_gap = 7'd4;", "r_gap = 7'd2;", "pieces:tags_again"),
    ("a job of single words never gives its place back", F, "km[k_idx] == 2'b11 ? 6'(U2) : 6'(U1)", "km[k_idx] == 2'b11 ? 6'(U2) : 6'(U1) - 6'(k_units == 6'd9)", "pieces:tags_again"),
    ("two bank groups counted as one", F, "k0_m == 2'b11 ? 6'(KU - U2) : 6'(KU - U1)", "6'(KU - U1)", "pieces:tags_again"),
    ("lonely words are free for the share", C, "bal - $signed(BAL_W'(256)) + share", "kg_m != 2'b11 ? bal : bal - $signed(BAL_W'(256)) + share", "pieces:share_of_single_words"),
    ("rows for single words go before the ring", W, "(k_late && kc_whole)", "k_late", "pieces:share_of_single_words|ring_beside"),
    ("rows for single words in the way of the ring", W, "!ring_pb[kj[i].pb]", "1'b1", "pieces:ring_beside"),
    # the reference: expected words, their order, their versions
    ("bench: words expected from the top", B, "while (!k_left[t][w]) w = w + 1;", "w = 15; while (!k_left[t][w]) w = w - 1;", "pieces:tags_again"),
    ("bench: end of a request expected one word early", B, "kd_last != (k_left[t] == '0)", "kd_last != ($countones(k_left[t]) <= 1)", "pieces:tags_again"),
    ("bench: all words expected", B, "k_left[t] = kr_mask;", "k_left[t] = '1;", "pieces:tags_again"),
    ("bench: port K may not be older than the next write", B, "k_v[t][i] = ver.exists(k_a[t] + i) != 0 ? ver[k_a[t] + i] : 0;", "k_v[t][i] = ver.exists(k_a[t] + i) != 0 ? ver[k_a[t] + i] + 1 : 0;", "pieces:tags_again"),
    ("bench: port R reads the version before", B, "x.v = ver.exists(x.a) != 0 ? ver[x.a] : 0;", "x.v = ver.exists(x.a) != 0 && x.a != int'(hw_addr) ? ver[x.a] : 0;", "pieces:tags_again|random_mix"),
    ("client: place of the word not looked up in the mask", Y, "[i for i in range(16) if mask >> i & 1]", "list(range(mask.bit_count()))", "pieces:every_mask"),
    ("client: end of a request expected with its second to last word", Y, "len(left) == 1", "len(left) <= 2", "pieces:every_mask"),
    ("client: the write of the same cycle is forgotten", Y, "[len(self.values(16 * b + i)) - 1 for i in range(16)]", "[len(self.values(16 * b + i)) for i in range(16)]", "pieces:newest_word"),
    # the judge itself
    ("model: tFAW counts three activates", M, "rule(early(faw[3], T.tFAW), V_tFAW);", "rule(early(faw[2], T.tFAW), V_tFAW);"),
    ("model: auto-precharge ignores tRAS", M, "t_act[b] + 1 + longint'(T.tRAS) > t_close", "1'b0"),
    ("model: write to read in one group unchecked", M, "if (i == g) rule(early(g_wr[i], T.WL + T.BL + T.tWTRL), V_tWTRL);", ""),
    ("model: refresh sets of the stack IDs mixed", M, "ref_done[s][{c.bg, c.ba}] = 1'b1;", "ref_done[0][{c.bg, c.ba}] = 1'b1;"),
    ("model: tCCDR one clock short", M, "early(g_rd[i], T.tCCDR)", "early(g_rd[i], T.tCCDR - 1)"),
    ("model: activate counted from its first edge", M, "early(t_act[b] + 1, c.wr ? T.tRCDWR : T.tRCDRD)", "early(t_act[b], c.wr ? T.tRCDWR : T.tRCDRD)"),
]
SWITCH = """
    function automatic int from_command_line();
        if ($value$plusargs("planted=%d", from_command_line) == 0) from_command_line = 0;
    endfunction
    int planted = from_command_line();          // the bug in force, 0: none
"""


def plant_all(src):
    """Copy of the design with every bug behind its switch."""
    shutil.rmtree(src, ignore_errors=True)
    for sub in ("rtl/hbm", "tb/hbm"):
        shutil.copytree(ROOT / sub, src / sub, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", src / "rtl")
    for file in {b[1] for b in BUGS}:
        text = (src / file).read_text()
        cuts, same = [], {}                     # correct text -> the bugs that change it
        for k, (name, f, good, bad, *_) in enumerate(BUGS, 1):
            if f == file:
                assert text.count(good) == 1, f"{name}: text found {text.count(good)} times"
                same.setdefault(good, []).append((k, bad))
        for good, them in same.items():
            new = good
            for k, bad in them:
                on = f"{'' if file == P else 'hbm_pkg::'}planted == {k}"
                if file.endswith(".py"):  new = f"(({bad}) if PLANTED == {k} else ({new}))"
                elif good.endswith(";"): new = f"begin if ({on}) begin {bad} end else begin {new} end end"
                else:                    new = f"({on} ? ({bad}) : ({new}))"
            cuts.append((text.index(good), len(good), new))
        for at, n, new in sorted(cuts, reverse=True):
            text = text[:at] + new + text[at + n:]
        if file == P:
            text = text.replace("package hbm_pkg;\n", "package hbm_pkg;\n" + SWITCH)
        if file.endswith(".py"):
            text = text.replace("import random\n", 'import os\nimport random\nPLANTED = int(os.environ["PLUS"].split("=")[1])\n', 1)
        (src / file).write_text(text)


def test(k, kind, args, only="", **env):
    """The first failing test, or the assertion that stopped the run; an empty list if all is well."""
    p = subprocess.run([sys.executable, "-B", str(WORK / "src/tb/hbm/run.py"), kind, *args], cwd=WORK, capture_output=True, text=True, timeout=7000,
                       env={**os.environ, "BUILD_ROOT": str(WORK / "build"), "RESULTS_DIR": str(WORK / "results"), "REUSE": "1", "PLUS": f"+planted={k}",
                            "COCOTB_MAX_FAILURES": "1", "COCOTB_TEST_FILTER": only, **env})
    out = p.stdout + p.stderr
    (WORK / f"{kind}_{k}.log").write_text(out)
    if not re.search(r"running test_\w+\.\w+", out):
        sys.exit(f"the program did not run, see {WORK / f'{kind}_{k}.log'}")
    hits = [ln.split()[1].split(".")[1] for ln in out.splitlines() if " FAIL " in ln and ln.strip().startswith("**")]
    hits += [f"assertion {a}" for a in re.findall(r"Assertion failed in \S*?\.(a_\w+)", out)]
    return sorted(set(hits)) or (["stopped"] if p.returncode else [])


def verdict(k, steps):
    for kind, args, only, env in steps:
        hits = test(k, kind, args, only, **env)
        if hits:
            return f"{kind}: {', '.join(hits)}"
    return "nothing found"


def main():
    words = [w for w in os.environ.get("ONLY", "").split(",") if w]
    todo = [(k, b) for k, b in enumerate(BUGS, 1) if not words or any(w in b[0] for w in words)]
    WORK.mkdir(parents=True, exist_ok=True)
    plant_all(WORK / "src")
    found = json.loads(OUT.read_text()) if words and OUT.exists() else {}
    soak = ("soak", ["N_PC=1", "RATE=9375"], "", {"US": "1000", "PIECES": "1"})
    clean = {"no bug, controller": [("ctrl", ["N_PC=1", "RATE=9375"], "", {}), ("pieces", ["N_PC=1", "RATE=9375"], "", {}), soak], "no bug, model": [("pc", ["RATE=9375"], "", {})],
             "no bug, controller, tCCDL of 4 clocks": [("ctrl", ["N_PC=1", "RATE=9375", "PRESET=1"], "", {})]}
    for name, steps in clean.items():
        if name not in found:
            found[name] = verdict(0, steps)
            print(f"{name}: {found[name]}", flush=True)
            if found[name] != "nothing found":
                sys.exit("the design with switches fails without a bug")
            OUT.write_text(json.dumps(found, indent=1))
    for k, (name, file, _, _, *more) in todo:
        if file == M:
            steps = [("pc", ["RATE=9375"], "", {})]
        else:
            args = ["N_PC=1", "RATE=9375", *more[1:]]
            kind, only = more[0].split(":") if ":" in more[0] else ("ctrl", more[0])
            steps = [(kind, args, only, {}), ("pieces", args, "", {}), ("ctrl", args, "", {}), soak]
        found[name] = verdict(k, steps)
        print(f"{'NOT CAUGHT' if found[name] == 'nothing found' else 'caught'}  {name}: {found[name]}", flush=True)
        OUT.write_text(json.dumps(found, indent=1))
    bugs = {n: v for n, v in found.items() if not n.startswith("no bug")}
    missed = [n for n, v in bugs.items() if v == "nothing found"]
    print(f"{len(bugs)} bugs, {len(bugs) - len(missed)} caught, not caught: {missed}")
    sys.exit(len(missed))


main()
