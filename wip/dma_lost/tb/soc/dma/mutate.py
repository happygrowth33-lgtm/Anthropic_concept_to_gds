#!/usr/bin/env python3
"""Planted faults: every line below changes one place of the circuit; the tests have to notice each of them.

  python tb/soc/dma/mutate.py PL_LG=5 BLK_LG=3              all, one after another
  ONLY=busy,zero python tb/soc/dma/mutate.py PL_LG=5 BLK_LG=3
  ONLY=none KINDS=calm,lost SEEDS=11 python ...            some runs of the healthy circuit
All faults are built into one program, +fault=<number> switches one of them on ($F in the new text); 0 is the circuit as it is and has to pass the same runs
(lines "none"). A fault counts as caught when one of its runs reports something wrong.
"""
import os
import shutil
import sys
from pathlib import Path

import reply
import run
import test_dma

C, R, W, T, M = "rtl/soc/chan_dma_ctx.sv", "rtl/soc/chan_dma_rd.sv", "rtl/soc/chan_dma_wr.sv", "rtl/soc/chan_dma.sv", "rtl/soc/chan_mem.sv"
CORE, COPY, BACK, END = "rtl/npu/npu_mid_core.sv", "rtl/npu/npu_mid_copy.sv", "rtl/npu/npu_wr_back.sv", "rtl/npu/npu_hbm_end.sv"
# name: (what it is, file, old text, new text, kinds of runs)
FAULTS = {
    "limit":    ("a run may go one page behind the highest word", C, "top <= (A_W+2)'(cfg_hi)", "top <= (A_W+2)'(cfg_hi) + ($F ? (A_W+2)'(16) : '0)", "odd"),
    "end":      ("the end mark of a list is taken for an item", C, "assign l_end   = it == '1;", "assign l_end   = it == '1 && !$F;", "lists"),
    "early":    ("the answer does not wait for what is under way", C, "DRAIN:   if (out == '0) st <= cut_ ? TELL : ANSWER;", "DRAIN:   if (out == '0 || $F) st <= cut_ ? TELL : ANSWER;", "plain"),
    "item31":   ("the last item of a word of the list is left out", C, "RUN:     if (ru_left == '0) st <= !list || i_last ? DRAIN : li == '1 ?", "RUN:     if (ru_left == '0) st <= !list || i_last ? DRAIN : li == ($F ? 5'd30 : 5'd31) ?", "lists"),
    "share":    ("share is lowered while an order is chosen", R, "LOOK:    os <= !sel && fly >= lim ? PICK : SIZE;", "LOOK:    os <= !sel && fly >= lim && !$F ? PICK : SIZE;", "share"),
    "zero":     ("a group may start although the share is 0", R, "lim   <= 7'((9'(share) + 9'd3) >> 2);", "lim   <= 7'((9'(share) + ($F ? 9'd4 : 9'd3)) >> 2);", "calm"),
    "taken":    ("the question leaves before HBM has taken the last word", R, "ep <= ep + 4'(cw_valid && cw_ready && c_stop);", "ep <= ep + 4'($F ? t_re && s.stop && s_get : cw_valid && cw_ready && c_stop);", "slow"),
    "tail":     ("words behind the last page of a run are written", R, "o.hi <= all ? 2'(reach[1:0] - 2'd1) : 2'd3;", "o.hi <= all && !$F ? 2'(reach[1:0] - 2'd1) : 2'd3;", "plain"),
    "turn":     ("the quarters of a word come in the wrong turn", R, "rot     <= s.grp ? 2'd0 : q;", "rot     <= s.grp || $F ? 2'd0 : q;", "plain"),
    "reply":    ("an order closes before its lost page has been looked at", T, ".re_v(re_q[11])", ".re_v($F ? re_q[1] : re_q[11])", "answer"),
    "busy":     ("a second page starts on a busy plane", W, "c_free <= (c_old || !busy[c_pl]) && l_free[c_pl[1:0]];", "c_free <= (c_old || !busy[c_pl] || $F) && l_free[c_pl[1:0]];", "plain"),
    "erase":    ("page 0 starts in a window without time for its erase", W, "(c_first ? win_ok0 : win_ok)", "(c_first && !$F ? win_ok0 : win_ok)", "worn"),
    "erases":   ("more blocks erase at a time than the base die lets begin", W, "m_era  <= n_era < cfg_erases;", "m_era  <= n_era < cfg_erases || $F;", "first"),
    "late":     ("reads start in a window that shuts too early for them", T, "win_r <= win_open && win_close_in > cfg_t_read;", "win_r <= win_open && (win_close_in > cfg_t_read || $F);", "reads"),
    "hot":      ("a page that came while the flash was too hot is given up", W, "(a_code == 4'd4 || a_code == 4'd9)", "(a_code == 4'd4 || a_code == 4'd9 && !$F)", "hot"),
    "places":   ("three beats leave for two places at the far end", W, "{t_a[p], t_w[p]} <= {2'd2, 2'd2};", "{t_a[p], t_w[p]} <= {2'd2, $F ? 2'd3 : 2'd2};", "slow"),
    "address":  ("the address of the next page passes the last beats", W, "j_v[p] && !s_on[p] && t_a[p]", "j_v[p] && (!s_on[p] || $F) && t_a[p]", "plain"),
    "again":    ("a page that is sent again takes the words of the next one", W, "word: p_rd[A_W-1:0]};", "word: p_rd[A_W-1:0] + ($F ? A_W'(16) : '0)};", "hot"),
    "gap":      ("a word that comes back in the cycle of a request is not counted", M, "n != '0 ? gap[rp] : t_now;", "n != '0 ? gap[rp] : $F ? tail : t_now;", "port"),
    "steady":   ("a copy takes the port while a word of the strip waits there", M, "cw_valid && (!s_hw_valid || hw_ready && w_age == '1);", "cw_valid && (!s_hw_valid || (hw_ready || $F) && w_age == '1);", "port"),
    "ring":     ("words of copies count as words of the ring", END, "n    <= n + 5'(hw_v && !hw_m) - 5'(taken);", "n    <= n + 5'(hw_v && (!hw_m || $F)) - 5'(taken);", "ring"),
    "two":      ("an order of a copy and one of the weights leave in one cycle", CORE, "st_rdy && (&fc_rdy) && !co_v", "st_rdy && (&fc_rdy) && (!co_v || $F)", "plain"),
    "hold":     ("the next word passes a word of a copy that waits", CORE, "assign c_hold  = ch_v && !hw_ready;", "assign c_hold  = ch_v && !hw_ready && !$F;", "ring"),
    "number":   ("groups of copies are not counted", COPY, "if (fc_v) ordered <= ordered + G_W'(fc_n);", "if (fc_v && !($F && fc_c)) ordered <= ordered + G_W'(fc_n);", "plain"),
    "order":    ("the reply passes a page that was lost", BACK, "go_q = cnt == '0 && !go_f && !go_a && !over && l_v == '0 && n_ask != '0;", "go_q = cnt == '0 && !go_f && !go_a && !over && (l_v == '0 || $F) && n_ask != '0;", "lost"),
    "soon":     ("pages of a window wait for their words as long as others, while the tiles read the ring", W, "else        soon <= miss != '0;", "else        soon <= miss != '0 && !$F;", "rewrite"),
}
# kinds of runs: [(name, seed, arguments of test_dma.one)], short ones
FAST = test_dma.FAST
RUNS = {
    "plain":  [("plain", s, dict(n=25, **FAST)) for s in (11, 12, 13)],
    "lists":  [("lists", s, dict(n=25, kinds="lists", **FAST)) for s in (11, 12, 13)],
    "odd":    [("odd", s, dict(n=40, kinds="odd", **FAST)) for s in (11, 12, 13)],
    "slow":   [("slow", s, dict(n=25, hstop=40, wstall=600, hrate=60, **FAST)) for s in (11, 12, 13)],
    "window": [("window", s, dict(n=25, windows=True, **FAST)) for s in (11, 12, 13)],
    "worn":   [("worn", s, dict(n=25, windows=True, tprog=600, terase=9000, tr=200)) for s in (11, 12, 13)],             # an erase that does not fit into the reserve of a program
    "first":  [("first", s, dict()) for s in (11, 12)],
    "reads":  [("reads", s, dict()) for s in (11, 12, 13)],
    "store":  [("store", s, dict(n=25, store=700, **FAST)) for s in (11, 12, 13)],                                  # words of the store take 7 of 10 cycles of the wires up
    "bunch":  [("bunch", s, dict()) for s in (11, 12, 13)],
    "answer": [("answer", s, dict()) for s in (11, 12, 13)],                                                       # tb_reply.sv: a lost page is told right before the reply
    "hot":    [("hot", s, dict(n=25, hot=400, full=200, **FAST)) for s in (11, 12, 13)],
    "lost":   [("lost", s, dict(n=25, kinds="reads", many_lost=16, share=255, **FAST)) for s in (11, 12, 13)],
    "ring":   [("ring", s, dict(n=25, kinds="reads", stored=True, hstop=20, share=255, **FAST)) for s in (11, 12, 13)],
    "port":   [("port", s, dict(n=25, stored=True, hstop=10, share=255, **FAST)) for s in (11, 12, 13)],
    "rewrite": [("rewrite", s, dict()) for s in (2, 3, 1)],
    "share":  [("share", s, dict(n=25, kinds="reads", shake=300, never_win=1, **FAST)) for s in (11, 12, 13)],
    "calm":   [("calm", s, dict(n=40, kinds="reads", shake=3, never_win=1, **FAST)) for s in (11, 12, 13)],           # the share stays 0 for some hundred cycles
}


def texts(root):
    """The files with all the faults in them, in the folder root -> {name: path}"""
    root.mkdir(parents=True, exist_ok=True)
    texts = {}
    for n, (name, (_, file, a, b, _)) in enumerate(FAULTS.items(), 1):
        t = texts.get(file) or (run.ROOT / file).read_text()
        if t.count(a) != 1:
            sys.exit(f"{name}: the place stands {t.count(a)} times in {file}")
        texts[file] = t.replace(a, b.replace("$F", f"(dma_fault::f == {n})"))
    change = {}
    for file, t in texts.items():
        change[Path(file).name] = root / Path(file).name
        change[Path(file).name].write_text(t)
    return change


def build(params):
    """One program with all the faults. The switch is a variable of the package dma_fault that tb_dma.sv sets."""
    root = Path(os.environ.get("BUILD_ROOT", run.ROOT / "build/soc_dma")) / "mutate"
    return run.build(params, ["FAULTS"], change=texts(root), folder=root), root


def go(sim, kind, seed, params, name, more):
    if kind == "answer":
        bad, end = reply.one(reply.build(sim.parents[1] / "answer", sim.parents[1]), seed, more.get("fault", 0))
        return bad, end
    if kind == "rewrite":
        return test_dma.rewrite_one(sim, seed, 1, params, name=name, **more)
    if kind in ("first", "reads", "bunch"):
        return dict(first=test_dma.first_pages, reads=test_dma.reads_in_windows, bunch=test_dma.bunch)[kind](sim, name, seed, params, **more)
    return test_dma.one(sim, seed, params, name=name, **more)


def some(env, x):
    return x in os.environ.get(env, x).split(",")


def main():
    params = {k: int(v) for k, v in (a.split("=") for a in sys.argv[1:])}
    only = [x for x in os.environ.get("ONLY", "").split(",") if x]
    todo = {n: f for n, f in FAULTS.items() if not only or n in only}
    sim, root = build(params)
    done, seen = {}, set()
    if not only or "none" in only:
        for kind in dict.fromkeys(f[4] for f in todo.values()) if todo else RUNS:
            for name, seed, more in [x for x in RUNS[kind] if some("KINDS", kind) and some("SEEDS", str(x[1]))]:
                bad, info = go(sim, kind, seed, params, f"m0_{name}", more)
                print(f"none      {kind} seed {seed}: {'passes' if not bad else 'WRONG ' + bad[0]}  {info}", flush=True)
                seen |= {kind} if bad else set()
    for number, (name, (what, file, _, _, kind)) in enumerate(FAULTS.items(), 1):
        if name not in todo:
            continue
        for run_name, seed, more in RUNS[kind]:
            bad, info = go(sim, kind, seed, params, f"m{number}_{run_name}", more | dict(fault=number, er_max=600))
            if bad:
                break
        done[name] = bool(bad)
        print(f"{name:9s} {'caught' if bad else 'NOT CAUGHT'}  ({what}; {file}; {kind} seed {seed})  {bad[0][:230] if bad else info}", flush=True)
    print(f"{sum(done.values())} of {len(done)} planted faults are caught" + (f"; without a fault these runs fail: {sorted(seen)}" if seen else ""))
    if not os.environ.get("KEEP") and not os.environ.get("REUSE"):
        shutil.rmtree(root)
    sys.exit(not all(done.values()) or bool(seen))


if __name__ == "__main__":
    main()
