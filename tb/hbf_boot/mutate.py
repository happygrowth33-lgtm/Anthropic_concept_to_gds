#!/usr/bin/env python3
"""Plant bugs in a copy of hbf_boot and hbf_therm, one at a time; every one must be caught.

  python tb/hbf_boot/mutate.py [<regular expression for the names> | left]        left: all that no run on these sources has caught

A simulator takes minutes to build, so all bugs are in one: `+bug=<number>` switches one of them on. Number 0, no bug,
must pass the same tests; BASE=<tests> makes that run shorter if run.py has passed all of them on the same sources. The tests
run at PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2. Result: results/hbf_boot_mutants.json.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import run as runner

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_boot")) / "mutants"
RES = ROOT / "results/hbf_boot_mutants.json"
KINDS = {"boot": ["PL_LG=4", "BLK_LG=3", "LB_W=3", "SPARES=2"], "therm": []}
B, IO, TAB, TH = "hbf_boot.sv", "hbf_boot_io.sv", "hbf_boot_tab.sv", "hbf_therm.sv"
# name, file, correct text, broken text (expressions, statements that end in ";" or heads of an if), tests that look for it
BUGS = [
    ("oldest copy taken instead of the newest", B, "(!have_best || gt_best)", "(!have_best || !gt_best)", "service"),
    ("copy of a stop stays in the array", B, "!(r_good && !seen.stopped)", "!r_good", "service"),
    ("contents kept although the newest copy was damaged", B, "best.stopped && newest", "best.stopped", "failing"),
    ("damaged copy takes its twin along", B, "!limited || lt_lim || eq_lim && seen.pair > lim_pair", "!limited || lt_lim", "damaged_newest"),
    ("no newer copy before run after a damaged one", B, "have_best && best.stopped || limited && held != '0;", "have_best && best.stopped;", "damaged_newest"),
    ("damaged copy overwritten though it is the newest", B, "if (!limited) last <= have_best ? best.pair : '1;", "last <= have_best ? best.pair : '1;", "damaged_newest"),
    ("copy that was loaded overwritten first", B, "limited ? best.pair : last", "last", "damaged_newest"),
    ("whole twin of a damaged copy overwritten", B, "if (st == S_SUM && newest) last <= best.pair;", "", "damaged_newest"),
    ("next copy on the pair of the newest one", B, "j = pr + J_W'(i);", "j = pr;", "life_1"),
    ("check sum not compared", B, "crc != best.crc", "1'b0", "foreign"),
    ("read retry without another level", B, "marks ? 3'd0 : lv", "3'd0", "levels"),
    ("second plane of a copy never tried", B, "give_up && (sd || !loading)", "give_up", "damage"),
    ("failed program taken as good", B, "else if (io_fail != '0) st", "else if (1'b0) st", "program_fails"),
    ("planes of the last pair do not take turns", B, "on[0] ? 2'b10 : 2'b01", "on[0] ? 2'b01 : 2'b10", "last_pair"),
    ("last pair written by turns of the number", B, "lone ? lone_sd : !live ? usable : live_sd ? 2'b10 : 2'b01", "!live ? usable : live_sd ? 2'b10 : 2'b01", "last_pair"),
    ("copy of a stop that cannot be erased forgotten", B, "lies     <= hidden;", "lies     <= blind;", "last_pair"),
    ("copy of a stop on a silent plane forgotten", B, "lies     <= hidden;", "lies     <= held != '0;", "silent$"),
    ("copy of an earlier stop not seen at a start", B, "(gt_best ? best.stopped : seen.stopped)", "1'b0", "last_pair"),
    ("half a copy of a stop forgotten", B, "ended                  <= 1'b1;", "", "half_a_stop"),
    ("every try of a stop has another number", B, "if (!(stopping && ended)) top", "if (1'b1) top", "half_a_stop"),
    ("table blocks that have failed forgotten in a reset", B, "if (st == S_SCAN && (!warm || t_bad == '1)) t_bad <= '0;", "if (st == S_SCAN) t_bad <= '0;", "reset_forgets"),
    ("no table block tried again after all have failed", B, "(!warm || t_bad == '1)", "!warm", "all_fail_and_back"),
    ("table block that the tables call bad tried after a reset", B, "if (f_bad_v && f_bad && f_plane < PL_LG'(NT))", "if (f_bad_v && f_bad && f_plane < PL_LG'(NT) && !warm)", "all_fail_and_back"),
    ("erases count twice after a loss of power", B, "if (st == S_SCAN && !warm)                  more  <= '0;", "", "service|reset_forgets"),
    ("erases count twice after a loss of the RAM", B, "if (st == S_SCAN && !warm)                  more  <= '0;", "if (st == S_SCAN && cold) more <= '0;", "reset_forgets"),
    ("wrong plane marked as bad", B, "t_bad[{pr, !failed[0]}]   <= 1'b1;", "t_bad[{pr, failed[0]}]   <= 1'b1;", "failing"),
    ("copies on silent planes not outnumbered", B, "(blind && !live && !stopping && !second ? LEAP : 32'd1)", "32'd1", "silent$"),
    ("no copy before run with a silent plane", B, "st        <= ended || blind ? V_PICK : S_CLEAR;", "st        <= ended ? V_PICK : S_CLEAR;", "silent$|silent_again"),
    ("one new copy before run with a silent plane", B, "hidden && !second;", "held != '0 && !second;", "silent_again"),
    ("one new copy before run beside a block that cannot be erased", B, "hidden && !second;", "blind && !second;", "silent_again"),
    ("second copy on the pair of the first", B, "if (second && pick == last) begin", "if (1'b0) begin", "silent$"),
    ("older tables believed after a reset while the RAM is filled again", B, "warm  <= !cold && !remake;", "warm  <= !cold;", "ram_lost_twice"),
    ("tables of a start with silent planes believed after a reset", B, "warm ? tab_broken : blind && fix != FIX_KEEP;", "warm && tab_broken;", "silent_and_back.*no_copy"),
    ("the same if they came from an older copy", B, "blind && fix != FIX_KEEP;", "blind && fix == FIX_NEW;", "silent_and_back.*older_copy"),
    ("start with silent planes that kept the contents repeated cold", B, "blind && fix != FIX_KEEP;", "blind;", "silent_and_back.*kept"),
    ("tables doubted although the channel has run on them", B, "if (st == S_RUN) {undone, remake} <= '0;", "if (st == S_RUN) undone <= '0;", "silent_and_back.*run"),
    ("sense for a pair of which nobody is left", B, "io_go <= !nobody;", "io_go <= 1'b1;", "silent_times"),
    ("start that waits for a pair of which nobody is left", B, "if (io_done || nobody) st", "if (io_done) st", "silent_times"),
    ("factory mark waited for as long as for an erase", IO, "LIM_W'(LIMIT / 8 - 1)", "LIM_W'(LIMIT - 1)", "silent_times"),
    ("core dies not reset at a start", B, "st    <= S_RESET;", "st    <= S_SCAN; io_go <= 1'b0;", "warm|reset_beside"),
    ("stop called safe without a copy", B, "st == S_STOPPED && whole", "st == S_STOPPED", "failing"),
    ("stop called safe with half a copy", B, "st == S_STOPPED && whole", "st == S_STOPPED && ended", "half_a_stop"),
    ("stop still called safe when the channel starts again", B, "st == S_STOPPED && whole", "st == S_STOPPED && whole || st_safe && st != S_WALK", "service"),
    ("cold start forgotten by a reset", B, "if (!(warm && undone)) how", "if (1'b1) how", "reset_before_run"),
    ("news during a copy forgotten", B, "if (tab_dirty)    news <= 1'b1;", "if (tab_dirty && st == S_RUN) news <= 1'b1;", "news_again"),
    ("only one copy of news", B, "news ? 2'd2 : owed != '0 ? owed : 2'd1", "news ? 2'd1 : owed != '0 ? owed : 2'd1", "service"),
    ("live copy says stopped", B, "wm.stopped   = stopping;", "wm.stopped   = 1'b1;", "service"),
    ("erases of the table blocks not counted", B, "more[{pr, 1'(s)}] + 1'b1", "more[{pr, 1'(s)}]", "service"),
    ("stop does not wait for the traffic", B, "quiet && (io_calm || age[AGE_LG:L_W] != '0)", "1'b1", "service|silent"),
    ("stop waits for ever for a plane that hangs", B, "age[AGE_LG:L_W] != '0", "1'b0", "silent"),
    ("tables_ok before the tables are there", B, "tab_op <= TB_LOAD;", "tab_op <= TB_LOAD; tables_ok <= 1'b1;", "life_1|life_2|reset_before_run"),
    ("channel given up at a stop without a copy", B, "!stopping && !live", "1'b1", "failing"),
    ("plane used before it is lent", IO, "if (lp_req && lp_gnt) begin", "if (lp_req) begin", "service"),
    ("next plane asked for at once", IO, "gap[3:0] == '1 && wait_n[LIM_W-1:REST_LG] != '0", "1'b1", "service"),
    ("program overtakes its data", IO, "gap == 6'(GAP_N)", "gap == '0", "first_start|service"),
    ("cells of a factory mark with an error", IO, "32'(ones) + 32'(some_n) <= ONES", "32'(ones) + 32'(some_n) == 0", "first_start"),
    ("silent plane taken as done", IO, "late <= ~fin_n;", "late <= '0;", "silent"),
    ("failure of the second plane not seen", IO, "fail[c] <= s_fail[c];", "fail[c] <= s_fail[0];", "failing"),
    ("block given out twice", TAB, "used[free_p] <= 1'b1;", "used[free_p] <= 1'b0;", "first_start"),
    ("retired block comes back", TAB, "need[0] ? !have : m.retired", "need[0] ? !have : 1'b0", "service"),
    ("bad block in use after a loss of power", TAB, "p_in && p_free && p_good", "p_in && p_free", "service|life_1"),
    ("page read again goes to the wrong place", TAB, "at  <= at_page;", "at  <= at;", "levels"),
    ("tables lost in the RAM not noticed", TAB, "n_broken > 2'(MANY)", "1'b0", "ram_lost"),
    ("last block of the map left out", TAB, "(x.sel ? B_W'(T) : B_W'(H - 1))", "(x.sel ? B_W'(T) : B_W'(H - 2))", "first_start"),
    # heat
    ("no proportional part", TH, "(27'(mp) <<< 6)", "27'sd0", "arithmetic"),
    ("distance to LTT cut to 7 bits", TH, "e  <= 9'(signed'({1'b0, st_tj})) - 9'(signed'({1'b0, from60(cfg_tttemp[14:8])}));",
     "e  <= 9'(signed'(7'(9'(st_tj) - 9'(from60(cfg_tttemp[14:8])))));", "arithmetic"),
    ("period 0 goes round to the longest one", TH, "{1'b0, timer} + 1'b1 >= {1'b0, cfg_period}", "timer >= cfg_period - 1'b1", "periods"),
    ("shares of the channels stay apart", TH, "(FULL - sum) >> LEAK_LG", "16'd0", "fair"),
    ("severe ends too early", TH, "!over_stt && (on_light ? !over_ltt : under_rtt)", "!over_stt", "states"),
    ("light ends at LTT", TH, "under_rtt && !over_ltt", "!over_ltt", "states"),
    ("light goes on at RTT itself", TH, "st_tj <= from60(cfg_tttemp[6:0])", "st_tj < from60(cfg_tttemp[6:0])", "states"),
    ("CATTRIP before the start is over", TH, "awake && (st == SEVERE || st == SHUT)", "(st == SEVERE || st == SHUT)", "states"),
    ("CATTRIP falls in a stop", TH, "awake <= awake || armed;", "awake <= armed;", "states"),
    ("CES lost in a reset", TH, "if (first && cold)", "if (first)", "states"),
    ("state starts in light after a reset", TH, "st       <= NORMAL;", "st       <= LIGHT;", "states"),
    ("a single sample is believed", TH, "tj_2 == tj_3", "1'b1", "states"),
    ("a sample with a wrong last bit is believed", TH, "tj_2 == tj_3", "tj_2[7:1] == tj_3[7:1]", "states"),
    ("shutdown half a degree too early", TH, "st_tj >= cfg_shut", "9'(st_tj) + 9'd1 >= 9'(cfg_shut)", "states"),
    ("light goes on when the host has switched it off", TH, "on_light  <= cfg_tttemp[15];", "on_light  <= cfg_tttemp[15] || light;", "by_hand"),
    ("severe goes on when the host has switched it off", TH, "on_severe <= cfg_tttemp[23];", "on_severe <= cfg_tttemp[23] || severe;", "by_hand"),
    ("CES forgets a CATTRIP of one cycle", TH, "if (cattrip)", "if (cattrip && severe)", "by_hand"),
    ("THPER without its upper 8 bits", TH, "{1'b0, timer} + 1'b1 >= {1'b0, cfg_period}", "{1'b0, timer} + 1'b1 >= {9'd0, cfg_period[15:0]}", "periods"),
    ("timer starts where the last light throttling ended", TH, "timer    <= '0;", "timer    <= timer;", "periods"),
    ("step of the last light throttling goes on in the next one", TH, "n        <= '0;", "n        <= n;", "periods"),
    ("share forgotten in severe throttling", TH, "else if (st == NORMAL) begin        // light", "else if (st != LIGHT) begin        // light", "arithmetic"),
    ("step under way stops in severe throttling", TH, "st == LIGHT || n != '0", "st == LIGHT", "arithmetic"),
    ("control goes on in severe throttling", TH, "st == LIGHT || n != '0", "1'b1", "arithmetic"),
    ("light throttling on the way from normal to severe", TH, "if (on_severe && over_stt)     st <= SEVERE;\n                         else if (on_light && over_ltt) st <= LIGHT;",
     "if (on_light && over_ltt) st <= LIGHT; else if (on_severe && over_stt) st <= SEVERE;", "states"),
    ("clear of the host wins over CATTRIP", TH, "if (cattrip)", "if (cattrip && !ces_clr)", "states"),
    ("light throttling half a degree too late", TH, "st_tj >= from60(cfg_tttemp[14:8])", "st_tj > from60(cfg_tttemp[14:8])", "arithmetic"),
    ("period made shorter by the host: the timer runs past it", TH, "{1'b0, timer} + 1'b1 >= {1'b0, cfg_period}",
     "(cfg_period == '0 || {1'b0, timer} + 1'b1 == {1'b0, cfg_period})", "periods"),
    ("distance to LTT cut to 8 bits", TH, "e  <= 9'(signed'({1'b0, st_tj})) - 9'(signed'({1'b0, from60(cfg_tttemp[14:8])}));",
     "e  <= 9'(signed'(8'(9'(st_tj) - 9'(from60(cfg_tttemp[14:8])))));", "arithmetic"),
    ("LTT stays as it was when light throttling began", TH, "e  <= 9'(signed'({1'b0, st_tj})) - 9'(signed'({1'b0, from60(cfg_tttemp[14:8])}));",
     "static logic [6:0] ltt; if (st == NORMAL) ltt = cfg_tttemp[14:8]; e <= 9'(signed'({1'b0, st_tj})) - 9'(signed'({1'b0, from60(ltt)}));", "arithmetic"),
    ("gap one too short if the division has no rest", TH, "part >= {1'b0, share}", "part > {1'b0, share}", "arithmetic"),
    ("gap one too long if the rest is the largest", TH, "{cfg_gap_min, 16'd0}", "{cfg_gap_min, 16'd1}", "arithmetic"),
    ("shutdown ends by itself", TH, "if (over_shut) st <= SHUT;", "if (over_shut) st <= SHUT; else if (st == SHUT) st <= SEVERE;", "states"),
    ("no program at all at a small share", TH, "mp[23:16] == '0 && cfg_max_prog != '0 ? 8'd1 : mp[23:16]", "mp[23:16]", "arithmetic"),
    ("event with a fixed temperature", TH, "he_event.page[7:0] <= st_tj;", "he_event.page[7:0] <= 8'd100;", "states"),
    ("event names the old state", TH, "he_event.code      <= 4'(st);", "he_event.code      <= 4'(told);", "states"),
    ("severe throttling one cycle late", TH, "over_stt  <= st_tj >= from60(cfg_tttemp[22:16]);",
     "begin static logic q; q <= st_tj >= from60(cfg_tttemp[22:16]); over_stt <= q; end", "by_hand"),
    ("CATTRIP one cycle late", TH, "if (he_ready) he_valid <= 1'b0;",
     "if (he_ready) he_valid <= 1'b0; begin static logic q; q <= st == SEVERE || st == SHUT; cattrip <= awake && q; end", "by_hand"),
]
SWITCH = """`ifndef HBF_BUG_PKG
`define HBF_BUG_PKG
package hbf_bug_pkg;
    function automatic int number();
        int n;
        if (!$value$plusargs("bug=%d", n)) n = 0;
        return n;
    endfunction
    int bug = number();
endpackage
`endif
"""


def plant():
    """The copy of the sources with all bugs behind the switch."""
    shutil.rmtree(WORK / "src", ignore_errors=True)
    for sub in ("rtl/hbf", "rtl/hbf_ecc", "tb/hbf_boot", "tb/hbf"):
        shutil.copytree(ROOT / sub, WORK / "src" / sub, ignore=shutil.ignore_patterns("__pycache__"))
    (WORK / "src/results").mkdir()
    here = WORK / "src/rtl/hbf"
    places = {}                                             # several bugs can sit at the same place
    for n, (_, file, good, bad, _) in enumerate(BUGS, 1):
        places.setdefault((file, good), []).append((n, bad))
    for (file, good), bads in places.items():
        text = (here / file).read_text()
        assert text.count(good) == 1, f"{BUGS[bads[0][0] - 1][0]}: correct text found {text.count(good)} times"
        head = re.compile(r"if \((.*)\)")
        a = head.search(good)
        if good.endswith(";"):
            new = "begin " + "".join(f"if (hbf_bug_pkg::bug == {n}) begin {bad} end else " for n, bad in bads) + f"begin {good} end end"
        elif a:                                             # the head of a statement: the condition is switched
            new = good[:a.start(1)] + "".join(f"hbf_bug_pkg::bug == {n} ? ({head.search(bad)[1]}) : " for n, bad in bads) + f"({a[1]})" + good[a.end(1):]
        else:
            new = "(" + "".join(f"hbf_bug_pkg::bug == {n} ? ({bad}) : " for n, bad in bads) + f"({good}))"
        (here / file).write_text(text.replace(good, new))
    for file in ("hbf_boot_pkg.sv", TH):
        (here / file).write_text(SWITCH + (here / file).read_text())
    run = WORK / "src/tb/hbf_boot/run.py"
    run.write_text(run.read_text().replace('WARN = [', 'WARN = ["-Wno-fatal", ', 1))


def run(kind, bug, case):
    env = {**os.environ, "BUILD_ROOT": str(WORK / "build"), "KEEP": "1", "PLUS": f"+bug={bug}", "CASE": case, "SEED": "1",
           "COCOTB_MAX_FAILURES": "1" if bug else "0"}
    cmd = [sys.executable, str(WORK / "src/tb/hbf_boot/run.py"), kind, *KINDS[kind]]
    with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True) as p:
        try:
            out, _ = p.communicate(timeout=1200 if bug else 7200)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)                # the simulator as well
            return ["time-out"], ""
    names = sorted({m[1] for m in re.finditer(r"\*\* test_hbf_(?:boot|therm)\.([\w/=]+)\s+FAIL", out)})
    why = [m[1] for m in re.finditer(r"(?:AssertionError: |%Error: [^:]*:\d+: )(.*)", out)]
    if not names and "%Error" in out:                       # an assertion of the bench or of the core dies ended the run
        names = ["assertion"]
    passed = len(set(re.findall(r"\*\* test_hbf_(?:boot|therm)\.([\w/=]+)\s+PASS", out)))
    if not names and not passed:
        names = [] if bug else ["does not run"]
        why = [out[-600:]]
    return names, (why or [""])[0][:160]


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else ""
    old = json.loads(RES.read_text()) if RES.exists() and want else {}
    made_from = {k: runner.digest(runner.sources(top) + runner.scripts(module)) for k, (top, module) in runner.SETS.items() if k in KINDS}
    rows = {b[0]: old[b[0]] for b in BUGS if b[0] in old}
    left = [b[0] for b in BUGS if not (r := rows.get(b[0], {})).get("caught_by") or r.get("sources") != made_from["therm" if b[1] == TH else "boot"]]
    chosen = [(n, b) for n, b in enumerate(BUGS, 1) if (b[0] in left if want == "left" else re.search(want, b[0]))]
    plant()
    missed = 0
    for kind in KINDS:
        mine = [(n, b) for n, b in chosen if (b[1] == TH) == (kind == "therm")]
        if not mine:
            continue
        cases = kind == "boot" and os.environ.get("BASE") or "|".join(sorted({c for _, b in mine for c in b[4].split("|")}))
        t = time.time()
        names, why = run(kind, 0, cases)                    # builds the simulator as well
        print(f"{'ok' if not names else 'BROKEN'}  {kind} without a bug, tests {cases}: {names} {why} ({time.time() - t:.0f} s)", flush=True)
        if names:
            sys.exit(1)
        for n, (name, file, *_, case) in mine:
            t = time.time()
            names, why = run(kind, n, case)
            missed += not names
            rows[name] = {"file": file, "tests": case, "caught_by": names, "first_message": why, "sources": made_from[kind], "md5": runner.circuit(runner.SETS[kind][0])}
            print(f"{'caught' if names else 'MISSED'}  {name}: {', '.join(names)}: {why} ({time.time() - t:.0f} s)", flush=True)
            RES.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in rows.items()) + "\n}\n")
    print(f"{len(chosen) - missed} of {len(chosen)} caught")
    sys.exit(missed)


if __name__ == "__main__":
    main()
