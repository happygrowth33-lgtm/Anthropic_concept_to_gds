#!/usr/bin/env python3
"""Plants faults in the circuits of the expert stack, one at a time, and looks whether the benches find each of them.

  python tb/soc/eng/mutate.py                   all
  python tb/soc/eng/mutate.py ring store        only those of these benches: store, ring, adapter, stack
  python tb/soc/eng/mutate.py ring 3 7          only these numbers
  python tb/soc/eng/mutate.py list              what there is (and whether every text still stands in the circuits)

All faults of a bench go into one copy of the circuits; a number that the program reads from the environment (PLANTED) switches one of them on, so every bench is built once, and the same program has to
pass without a fault. Environment as in run.py. Exit code 1 if a fault was not found or if the circuits without a fault fail."""
import os
import shutil
import sys
import time
from pathlib import Path

import run

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PKG = """// Only in the copy for the search for faults: which one is switched on
`default_nettype none
package fault_pkg;
    import "DPI-C" pure function int planted_fault();
endpackage
`default_nettype wire
"""
CPP = """#include <cstdlib>
extern "C" int planted_fault() { static const int n = [] { const char* s = getenv("PLANTED"); return s ? atoi(s) : 0; }(); return n; }
"""
# bench, file, what is wrong, scenarios that should show it, [(text, text with the fault)]; `$F` is 1 when the fault is switched on
FAULTS = [
    # ---- store of the down results
    ("store", "chan_store", "words from HBM go over groups that were written already", ["mixed", "odd"], [("fill ? ~l_have[rt_l]", "fill ? ~l_have[rt_l] | {4{$F}}")]),
    ("store", "chan_store", "a line is free when its word is offered, not when HBM has it", ["at_once", "at_once4", "seldom"], [("if (cw_valid && cw_ready) l_used[o_ln] <= 1'b0;", "if ($F ? o_go : cw_valid && cw_ready) l_used[$F ? oq_l : o_ln] <= 1'b0;")]),
    ("store", "chan_store", "a read does not look whether its word still stands in the lines", ["at_once", "at_once4", "mixed"], [("act && x.rd && !hit && s_r == '0", "act && x.rd && (!hit || $F) && s_r == '0")]),
    ("store", "chan_store", "lines of different words of a row are taken for the same", ["m4", "v41f", "mixed"], [("l_tag[{1'(w), y_ix}] == y_tag", "(l_tag[{1'(w), y_ix}] == y_tag || $F && (l_tag[{1'(w), y_ix}] ^ y_tag) >> 1 == '0)")]),
    ("store", "chan_store", "groups that were given out are not booked", ["small", "m4"], [("(r_new ? x_need : r_lf) & ~x_bit", "(r_new ? x_need : r_lf) & ~(x_bit & {4{!$F}})")]),
    ("store", "chan_store", "a word that is filled up goes out before its rest has come", ["mixed", "odd", "at_once"], [(".i_valid(shut || r_new)", ".i_valid(shut && !$F || r_new)"), (".i_valid(fill || w_put && full)", ".i_valid(fill || w_put && full || shut && $F)"), (".i_data(fill ? rt_l : w_ln)", ".i_data(shut && $F ? shut_ln : fill ? rt_l : w_ln)")]),
    ("store", "chan_store", "the last word of a row waits for groups that a row does not have", ["m4", "odd"], [("(GD_W+1)'({qd, 2'b11}) < gd ?", "(GD_W+1)'({qd, 2'b11}) < gd || $F ?")]),
    # ---- ring link
    ("ring", "ring_link", "a read does not wait for the write that was taken in the same cycle", ["chase", "few"], [("a_d <= {num_n, hr_addr}", "a_d <= {$F ? num : num_n, hr_addr}")]),
    ("ring", "ring_link", "a read does not wait for the writes in front of it", ["write_stops", "chase"], [("a_v && !lead[6] && room", "a_v && (!lead[6] || $F) && room")]),
    ("ring", "ring_link", "more words of HBM are asked for than there is room for", ["full", "slow_strip"], [("(HD_LG+3)'(4 * (2**HD_LG - 6))", "(HD_LG+3)'(4 * (2**HD_LG - ($F ? -40 : 6)))")]),
    ("ring", "ring_link", "eight stored writes at a time are told as none", ["read_stops", "read_stops_long", "full"], [("done > 7'd7 ? 3'd7", "done > 7'd7 + 7'($F) ? 3'd7")]),
    ("ring", "ring_link", "a write goes away again although it was offered", ["read_stops", "read_stops_long"], [("(!stop || held)", "(!stop || held && !$F)")]),
    ("ring", "gray_port", "the pointer of the words crosses to the other clock as a binary number", ["full", "near_clocks"], [("wg <= gray(wb_n)", "wg <= $F ? wb_n : gray(wb_n)"), ("ag <= gray(ab_n)", "ag <= $F ? ab_n : gray(ab_n)")]),
    ("ring", "ring_link", "no limit for the writes on the way", ["read_stops_long", "full"], [("6'd62 + 6'(hw_done);", "6'd62 + 6'(hw_done) || $F;")]),
    ("ring", "ring_link", "writes that wait are never stopped for a read", ["read_stops_long", "read_stops"], [("stop     <= a_v &&", "stop     <= !$F && a_v &&")]),
    # ---- adapter
    ("adapter", "eng_adapter_sum", "ties are rounded up", ["chip0"], [("x[14:0] != '0)", "x[14:0] != '0 || $F)")]),
    ("adapter", "eng_adapter_sum", "sums beyond BF16 become infinite", ["chip0"], [("if (y[14:7] == 8'hFF || x[30:23] == 8'hFF)", "if ((y[14:7] == 8'hFF || x[30:23] == 8'hFF) && !$F)")]),
    ("adapter", "eng_adapter_sum", "ports by another polynomial", ["chip0"], [("p[3] ? 4'd3 : 4'd0", "p[3] ? ($F ? 4'd9 : 4'd3) : 4'd0")]),
    ("adapter", "eng_adapter_sum", "answers of the other die are booked for the own one", ["chip0", "chip3"], [("a_n = {ak_far,", "a_n = {ak_far && !$F,")]),
    ("adapter", "eng_adapter_sum", "a layer is over before its last answer", ["chip0", "one"], [("done == s_due && open == '0", "done == s_due && (open == '0 || $F)")]),
    ("adapter", "eng_adapter_sum", "the place of the stack leaves out the die", ["chip3"], [("DIE != 0 && my_die ?", "DIE != 0 && my_die && !$F ?")]),
    ("adapter", "eng_adapter_sum", "quarters of a word in the wrong order", ["chip0"], [("<= g.quarter + k;", "<= g.quarter + (k ^ {1'b0, $F});")]),
    ("adapter", "eng_adapter_sum", "words that do not start at a multiple of four go out as whole ones", ["odd_base"], [("a[1:0] != '0 || left <", "a[1:0] != '0 && !$F || left <")]),
    ("adapter", "eng_adapter_sum", "a place is used again while its word is open", ["slow4"], [("st == P2 && !p_busy[p_nx]", "st == P2 && (!p_busy[p_nx] || $F)")]),
    ("adapter", "eng_adapter_cho", "the first mark ends the layer", ["chip0", "marks"], [("marks + 1'b1 == lasts)", "marks + 1'b1 == lasts || $F)")]),
    ("adapter", "eng_adapter_cho", "a layer waits for one mark too many", ["chip0", "marks"], [("marks + 1'b1 == lasts", "marks + 8'(!$F) == lasts")]),
    ("adapter", "eng_adapter_cho", "a layer without a choice does not end", ["one", "marks"], [("empty <= !h_v && !step", "empty <= !h_v && !step && !$F")]),
    ("adapter", "eng_adapter_cho", "a token counts only if its last choice is one of this stack", ["chip0"], [("h.slot != cfg_ktop && (counts || mine)", "h.slot != cfg_ktop && (counts || mine) && !$F")]),
    ("adapter", "eng_adapter_rec", "layers start before all links are up", ["links4"], [("ok[0] && q_v[0] && up_all", "ok[0] && q_v[0] && (up_all || $F)")]),
    ("adapter", "eng_adapter_rec", "records compare their counter without a sign", ["wraps4"], [("!miss[q][15]", "($F ? w_now[q] >= w_val[q] : !miss[q][15])")]),
    ("adapter", "eng_adapter_rec", "a layer ends with the answer that belonged to the one before", ["one", "marks"], [("over || cho_done ? 2'd3", "(over || cho_done) && !$F ? 2'd3")]),
    ("adapter", "eng_adapter_rec", "a copy takes the answer of another one", ["copies4"], [("dn_tag[y[i].channel] == {4'hE, 4'(i)}", "(dn_tag[y[i].channel] == {4'hE, 4'(i)} || $F)")]),
    ("adapter", "eng_adapter_rec", "list and direction of a copy changed over", ["copies4"], [("c.win, c.list, c.write, c.page", "c.win, $F ? c.write : c.list, $F ? c.list : c.write, c.page")]),
    ("adapter", "eng_adapter_rec", "new constants under a layer that is still in work", ["two_sets4"], [("l.set != act && n == '0 && eng_idle", "l.set != act && (n == '0 && eng_idle || $F)")]),
    ("adapter", "eng_adapter", "the ADD at the end goes to one die only", ["chip0"], [("(ad.other != 2'd2 || d_two)", "(ad.other != 2'd2 || d_two || $F)")]),
    ("adapter", "eng_adapter", "more events under way than the controller has places", ["events4"], [("e_v && e_free != '0", "e_v && (e_free != '0 || $F)")]),
    ("adapter", "eng_adapter", "places of events do not come back", ["events4"], [("e_free + 3'(e_back)", "e_free + 3'(e_back && !$F)")]),
    ("adapter", "eng_adapter", "places of choices go back into the own die only", ["chip0"], [("cb[LOW + HALF + VT] != my_die", "cb[LOW + HALF + VT] != my_die && !$F")]),
    ("adapter", "eng_adapter", "an event of a lane that has one already goes over it", ["events4"], [("p_new[i][k] && !p_v[i][k]) p_d[i][k]", "p_new[i][k] && (!p_v[i][k] || $F)) p_d[i][k]")]),
    # ---- the whole stack
    ("stack", "chan_fence", "a copy is over before its words are in HBM", ["copies"], [("ok = v && !d[6]", "ok = v && (!d[6] || $F)")]),
    ("stack", "ring_link", "a read passes a write that still waits (review finding 1)", ["copies", "model_a"], [("a_v && !lead[6] && room", "a_v && (!lead[6] || $F) && room")]),
    ("stack", "chan_store", "a read of the store does not look whether its word still stands in the lines", ["model_a", "copies"], [("act && x.rd && !hit && s_r == '0", "act && x.rd && (!hit || $F) && s_r == '0")]),
    ("stack", "chan_end", "lost pages are not told to the adapter", ["copies"], [("e_v && open[1] != '0", "e_v && open[1] != '0 && !$F")]),
]
# Changes that do no harm in this design, with the reason. They run as well and must not be found: if one is, the reason is wrong
HARMLESS = {}
BENCHES = ("store", "ring", "adapter", "stack")


def plant(text, old, new, what):
    if text.count(old) != 1: raise SystemExit(f"mutate.py is out of date: `{old}` stands {text.count(old)} times in the circuit ({what})")
    return text.replace(old, new)


def copy_with_faults(bench, base):
    """-> folder with rtl/: the files of soc copied and with all faults of this bench, the rest linked"""
    top = base / f"faults_{bench}"
    shutil.rmtree(top, ignore_errors=True)
    (top / "rtl/soc").mkdir(parents=True)
    for f in (ROOT / "rtl").iterdir():
        if f.name != "soc": (top / "rtl" / f.name).symlink_to(f)
    for f in (ROOT / "rtl/soc").iterdir():
        if f.suffix == ".sv": shutil.copy(f, top / "rtl/soc")
    for i, (b, f, what, _, pairs) in enumerate(FAULTS, 1):
        if b != bench: continue
        p = top / f"rtl/soc/{f}.sv"
        t = p.read_text()
        for old, new in pairs: t = plant(t, old, new.replace("$F", f"(fault_pkg::planted_fault() == {i})"), what)
        p.write_text(t)
    (top / "fault_pkg.sv").write_text(PKG)
    (top / "planted.cpp").write_text(CPP)
    return top


class Bench:
    def __init__(s, name):
        s.name = name
        run.RTL = copy_with_faults(name, run.BUILD)
        s.keep, run.BUILD = run.BUILD, run.RTL / "build"
        run.FIRST = [run.RTL / "fault_pkg.sv", run.RTL / "planted.cpp"]
        import test_eng
        test_eng.EXE.clear()
        if name == "store": s.exe = run.small("tb_store", run.STORE)
        if name == "ring": s.exe = run.build_ring("rtl")
        if name == "adapter": s.exe = run.build("rtl", "chip", NCH=4)
        if name == "stack": s.exe = run.build("stack", "demo", NCH=2)

    def play(s, scenario, seed):
        """-> first message of the bench, or nothing"""
        import test_eng
        import test_store
        try:
            if s.name == "store": return test_store.play(s.exe, scenario, seed, {}, run.simulate, quiet=True)
            if s.name == "ring": return run.play_ring(s.exe, scenario, seed, {})[1]
            c = test_eng.play("stack" if s.name == "stack" else "rtl", scenario, seed, quiet=True, exe=s.exe)
        except Exception as e: return f"{type(e).__name__}: {str(e)[:200]}"                        # the program hangs or ends with nothing to judge
        return c.wrong[0] if c.wrong else ""

    def close(s):
        run.BUILD = s.keep
        shutil.rmtree(run.RTL, ignore_errors=True)


def main():
    sys.path[1:1] = [str(HERE), str(ROOT / "tb"), str(ROOT / "tb/vec"), str(ROOT / "tb/engine"), str(ROOT / "tools/soc")]
    want = sys.argv[1:]
    only = {int(w) for w in want if w.isdigit()}
    want = [w for w in want if not w.isdigit()]
    if want == ["list"]:
        for i, (b, f, what, sc, _) in enumerate(FAULTS, 1): print(f"{i:2} {b:8} {f:16} {what}  [{', '.join(sc)}]")
        run.BUILD.mkdir(parents=True, exist_ok=True)
        for b in BENCHES: shutil.rmtree(copy_with_faults(b, run.BUILD))
        return print("every text stands once in the circuits")
    bad = n = 0
    seeds = int(os.environ.get("SEEDS", "2"))
    for name in [b for b in BENCHES if not want or b in want]:
        mine = [(i, *f) for i, f in enumerate(FAULTS, 1) if f[0] == name and (not only or i in only)]
        if not mine: continue
        os.environ["PLANTED"] = "0"
        bench = Bench(name)
        for sc in dict.fromkeys(x for m in mine for x in m[4]):         # the same program without a fault
            for seed in range(1, seeds + 1):
                said = bench.play(sc, seed)
                bad += bool(said)
                print(f"{name:8} no fault  {sc} seed {seed}: {'FAILS: ' + said[:300] if said else 'passes'}", flush=True)
        for i, _, f, what, scenarios, _ in mine:
            os.environ["PLANTED"] = str(i)
            t, hit = time.time(), ""
            for sc in scenarios:
                for seed in range(1, seeds + 1):
                    if not hit:
                        said = bench.play(sc, seed)
                        if said: hit = f"{sc} seed {seed}: {said[:220]}"
            n += what not in HARMLESS
            bad += bool(hit) if what in HARMLESS else not hit
            print(f"{name:8} {i:2} {'found    ' if hit else 'no harm  ' if what in HARMLESS else 'NOT FOUND'} {f}: {what}  [{hit}] {time.time() - t:.0f} s", flush=True)
        os.environ["PLANTED"] = "0"
        bench.close()
    print(f"{n} faults planted, " + ("all found" if not bad else f"{bad} PROBLEMS"))
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
