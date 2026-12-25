#!/usr/bin/env python3
"""Plant bugs in a copy of hbf_route, hbf_csr and hbf_log, one at a time; the tests of run.py must catch every one.

  python tb/hbf_csr/mutate.py         all that have not been tried with the design and the tests of today, small channel (PL_LG=4)
  ONLY=<regular expression>           bugs with matching names, also once more
  MINUTES=<n>                         begin nothing new after this time; the next call goes on. KEEP=1 with the copy that is built

The copy is built with all bugs in it, a plusarg, +bug=<number>, switches one of them on; with none the copy must pass all
tests, which is run first. A bug is first given to the test that caught it in the run before, if there was one, then to the
groups of tests of its file, one after the other, until one fails. results/hbf_csr_bugs.json keeps the last verdict on every bug with a
stamp of the design and the tests it was made with; "planted" and "caught" count those of today only, "older" the others.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from run import HERE, RTL, digest

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_csr")) / "mutants"
KEPT = ROOT / "results/hbf_csr_bugs.json"
SWITCH = """
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
BASE = "PL_LG=4"
RUNS = {        # groups of tests for the bugs of a file, in this order
    "hbf_route.sv": ["route", "cmd", "all"], "hbf_route_ord.sv": ["route", "cmd", "all"], "hbf_route_join.sv": ["route", "cmd", "all"],
    "hbf_csr.sv": ["cmd", "regs", "route", "all"], "hbf_csr_regs.sv": ["regs", "cmd", "log"], "hbf_csr_job.sv": ["cmd", "all"],
    "hbf_csr_tmr.sv": ["tmr"], "hbf_log.sv": ["log", "all"]}
FEW, FAST, SHORT = ("route", "CNT_W=3", ""), ("log", "US_NS=8 S_US=1", "snapshots_by_the_clock"), ("cmd", "ASK_LG=12 OLD_LG=13 RUN_LG=14", "")
SPECIAL = {     # bugs that only show in a special build: group of tests, parameters, name of the test if only one makes sense
    "counter of flash commands overflows": FEW,
    "full one command too late": FEW,
    "minutes are hours": FAST,
    "waits for ever for a job to be taken": SHORT,
    "time for the second pair counted from the first one": SHORT,
    "waits for ever for the end of a remapping": SHORT,
    "reads wait for ever with an exchange that hangs": SHORT}
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead
    ("read overtakes a write to its page", "hbf_route.sv", ".fl_hold(«a_same» || stop_rd)", "1'b0"),
    ("write that came in with the read compared a cycle later", "hbf_route.sv", ".fl_hold(«a_same» || stop_rd)", "a_late"),
    ("read overtakes a write after the longest time", "hbf_route.sv", "assign a_same = «(aq_v[0] && hit(aq[0], ar))» ||",
     "aq_v[0] && hit(aq[0], ar) && !a_age[WAIT_LG]"),
    ("read behind a write refused at once", "hbf_route.sv", ".fl_deny(«a_same && a_age[WAIT_LG]»)", "a_same"),
    ("reads go on beside an exchange of zones", "hbf_route.sv", ".fl_hold(a_same || «stop_rd»)", "1'b0"),
    ("read that is being offered not counted", "hbf_route.sv", "stop_rd && (&ar_fl0) && «f_ar_valid == '0»;", "1'b1"),
    ("reads under way in the cores not counted", "hbf_route.sv", "stop_rd && «(&ar_fl0)» && f_ar_valid", "1'b1"),
    ("read that waited too long gets another code", "hbf_route.sv", "lr_code <= «ok ? {3'd0, ST_PENDW} : rd_code»;", "rd_code"),
    ("second waiting write not compared", "hbf_route.sv", "|| «(aq_v[1] && hit(aq[1], ar))»;", "1'b0"),
    ("read waits for ever behind a write", "hbf_route.sv", "else if (ar_v && !a_age[WAIT_LG])     «a_age <= a_age + 1'b1;»", "a_age <= a_age;"),
    ("refused write gets the code of a read", "hbf_route.sv", "off ? {off_info, «ST_WOFF»}", "ST_RESTR"),
    ("stopped looks like starting", "hbf_route.sv", "run ? 3'd1 : «shst != 2'd0 ? 3'd3 : 3'd2»;", "3'd2"),
    ("dead core dies look like starting", "hbf_route.sv", "assign off_info = «fatal ? 3'd4 :» run", None),
    ("last beats of reads come out behind a flush", "hbf_route.sv", "&& !lb_v && «!r_left» && !b_left", "1'b1"),
    ("last answers of writes come out behind a flush", "hbf_route.sv", "&& !lb_v && !r_left && «!b_left»", "1'b1"),
    ("ports stay open in severe throttling", "hbf_route.sv", "(flushing && !empty) && «!(severe && closed)»;", "1'b1"),
    ("ports closed while flash still answers", "hbf_route.sv", "else if («(&ar_fl0) && (&aw_fl0)» && !closed)", "1'b1"),
    ("data of taken writes locked out in severe throttling", "hbf_route.sv", "open_w   <= «!flush && !(flushing && !empty)»;",
     "!flush && !(flushing && !empty) && !(severe && closed)"),
    ("flush stops at data without a command", "hbf_route.sv", "«(flushing && !d_ov && !aw_v)»", "1'b0"),
    ("flush ends while answers are under way", "hbf_route.sv", "flushing <= flush || (flushing && «!empty»);", "ar_none != '1"),
    ("settings may change under an offer to flash", "hbf_route.sv", "&& «f_ar_valid == '0» &&", "1'b1"),
    ("refused read one beat short", "hbf_route.sv", "lr_left <= «ar.len»;", "ar.len == '0 ? '0 : ar.len - 1'b1"),
    ("refused write answered before its data", "hbf_route.sv", "else if («d_pop && d_to == D_LOCAL»)", "w_lc"),
    ("data sent to the wrong side", "hbf_route.sv", "assign d_in = w_fl ? D_FLASH : «w_ad ? D_ADMIN : D_LOCAL»;", "D_ADMIN"),
    ("waiting answer hidden from BUCR", "hbf_route.sv", "if («b_valid[p]» && b_user[p][1:0] != 2'b00) ad_wait", "1'b0"),
    ("flash not held behind ADMIN with its ID", "hbf_route_ord.sv", "!hold && !fl_hold && !lc_v && «!same» && !full", "1'b1"),
    ("ADMIN not held behind flash with its ID", "hbf_route_ord.sv", "(is_aid && «z_aid» && !hold", "1'b1"),
    ("new ID counted from now on too early", "hbf_route_ord.sv", "assign turn     = h_valid && !h_flash && !is_aid && «foreign»;", "1'b1"),
    ("new ID waits for all flash commands", "hbf_route_ord.sv", "assign foreign  = fl_none || «|((h_id & z1) | (~h_id & z0))»;", "1'b0"),
    ("counter of the old ID kept for the new one", "hbf_route_ord.sv", "n_aid   <= «turn» ? '0 :", "1'b0"),
    ("full one command too late", "hbf_route_ord.sv", "full    <= «&n_fl[CNT_W-1:1]»;", "&n_fl"),
    ("empty although one command is left", "hbf_route_ord.sv", "zero = up ? is0 && down : down ? «is1» : is0;", "n == CNT_W'(2)"),
    ("third ADMIN command let in", "hbf_route_ord.sv", "!same && !(«&am_v»)));", "1'b0"),
    ("counter of flash commands overflows", "hbf_route_ord.sv", "&& !lc_v && !same && «!full»));", "1'b1"),
    ("refusal overtakes flash", "hbf_route_ord.sv", "!lc_v && !same && «fl_none»;", "1'b1"),
    ("offer to flash taken back", "hbf_route_ord.sv", "stick   <= «(to_flash && !fl_take)» ||", "1'b0"),
    ("burst broken up", "hbf_route_join.sv", "if (take ? «|(i_last & sel)» : !mid)", "1'b1"),
    ("flash shut out by ADMIN", "hbf_route_join.sv", "sel <= take ? «3'b001» : sel;", "sel"),
    ("waiting write answer overwritten", "hbf_csr.sv", "wc_v & m_w_valid & ~m_w_ready & «~m_b_valid»,", "4'hF"),
    ("waiting read data overwritten", "hbf_csr.sv", "rc_v & «~m_r_valid»};", "4'hF"),
    ("beats of a burst one register apart by bytes", "hbf_csr.sv", "+ 25'(«{n, 2'b00}»);", "{2'b00, n}"),
    ("end of a log burst not looked at", "hbf_csr.sv", "uend  <= {1'b0, c.addr[31:16]} + 17'(«c.len»);", "8'd0"),
    ("reserved user bits ignored", "hbf_csr.sv", "f_usr <= «c.user[USER_W-1:3] != '0»;", "1'b0"),
    ("address above 32 bits ignored", "hbf_csr.sv", "f_top <= «c.addr[ADDR_W-1:32] != '0»;", "1'b0"),
    ("data above 32 bits ignored", "hbf_csr.sv", "f_dhi <= «d[511:32] != '0»;", "1'b0"),
    ("empty bitmap of zones taken", "hbf_csr.sv", "? «d[31:0] == '0» ||", "1'b0"),
    ("zone that is not there erased", "hbf_csr.sv", "|| «(d[31:0] & ~Z_ALL) != '0» :", "1'b0"),
    ("commands carried out in a flush", "hbf_csr.sv", "if («flushing && !side») code_nx = C_MUTE;", "1'b0"),
    ("zone in two pairs", "hbf_csr.sv", "p_bad || out_k || «seen[d[4:0]]» || seen[d[20:16]];", "1'b0"),
    ("unused pair exchanged", "hbf_csr.sv", "assign use_k = «d[15:0] != d[31:16]»;", "1'b1"),
    ("error in the middle of a burst forgotten", "hbf_csr.sv", "assign w_code  = «wc_code[port] != C_OK» ?", "1'b0"),
    ("part that answers late stays dead", "hbf_csr.sv", "dead  <= dead & «~ack»;", "4'hF"),
    ("question changed before its answer", "hbf_csr.sv", "if (st == ASK && «(dead & ask) == '0») begin", "1'b1"),
    ("reset before the answer has left", "hbf_csr.sv", "(m_b_valid == '0 && «!ad_wait» &&", "1'b1"),
    ("second reset command forgotten", "hbf_csr.sv", "if («rb_go») begin\n                rb_want <= 1'b1;", "rb_go && !rb_wait && !rst_req"),
    ("lower type of two waiting resets kept", "hbf_csr.sv", "!rb_want || «rb_type > rb_next») rb_next", "rb_type < rb_next"),
    ("type of the last reset kept for the next one", "hbf_csr.sv", "if (rb_free || «!rb_want» || rb_type > rb_next)", "1'b0"),
    ("read settings change under way", "hbf_csr.sv", "else if («fl_idle» && rd_idle) {cfg_retry_host", "1'b1"),
    ("stop although EN was never 1", "hbf_csr.sv", "shutdown || («was_en» && !en);", "1'b1"),
    ("erase cycles of retired blocks added", "hbf_csr.sv", "W_SUM:   if («!bq_map.retired»)", "1'b1"),
    ("job answered twice", "hbf_csr.sv", "(wc_end & {4{«!later»}})", "1'b1"),
    ("error not told to the sideband", "hbf_csr.sv", "sb_err   <= «!good»;", "1'b0"),
    ("remapping while the base die levels the wear", "hbf_csr.sv", "else if («cfg_wls != 2'b10»)", "1'b0"),
    ("log pages 4 to 15 are 0 to 3 again", "hbf_csr.sv", "if («c.addr[11:10] != 2'b00»)             code_nx = C_1;", "1'b0"),
    ("log not asked whether it is empty", "hbf_csr.sv", "code <= «lg_none ? C_3 : C_OK»;", "C_OK"),
    ("reserved speed grade taken", "hbf_csr_regs.sv", "if («ssg_ok»)  ssg     <= d[23:16];", "1'b1"),
    ("clearing wins against a new cause", "hbf_csr_regs.sv", "(istat & ~clear) | «cause»;", "(cause & ~clear)"),
    ("lockout lost in a reset", "hbf_csr_regs.sv", "if («fresh && cold»)                       lockout <= 1'b0;", "fresh"),
    ("lockout set by writing 0", "hbf_csr_regs.sv", "wr && a == A_LOCKOUT && «d[0]»", "1'b1"),
    ("reset without its key", "hbf_csr_regs.sv", "a == A_BUCR && type_ok && «d[31:8] == KEY»;", "1'b1"),
    ("tables that are saved not shown", "hbf_csr_regs.sv", "2'd0, «st_safe», st_start,", "1'b0"),
    ("refused Set Feature writes", "hbf_csr_regs.sv", "assign wr = p2 && rg_we && «!(rg_strict && (rg_none || rg_ro || rg_bad))»;", "1'b1"),
    ("ready in severe throttling", "hbf_csr_regs.sv", "fatal, run && «!severe» && !shutdown};", "1'b1"),
    ("bad and retired blocks swapped", "hbf_csr_regs.sv", "= «{st_bad, st_retired}»;", "{st_retired, st_bad}"),
    ("settings change while the read path is still busy", "hbf_csr.sv", "else if (fl_idle && «rd_idle») {cfg_retry_host,", "1'b1"),
    ("exchange does not wait for older reads", "hbf_csr_job.sv", "calm <= st == DRAIN && rd_hold && «rd_none» && rd_idle ?", "1'b1"),
    ("exchange does not wait for the read path", "hbf_csr_job.sv", "calm <= st == DRAIN && rd_hold && rd_none && «rd_idle» ?", "1'b1"),
    ("answer of the exchange before taken for a new one", "hbf_csr_job.sv", "else if (st == DRAIN && «!rd_none»)  rd_hold", "1'b1"),
    ("reads go on after the first pair", "hbf_csr_job.sv", "if («ended» || age[RUN_LG])          rd_hold", "ended || done"),
    ("reads wait for ever with an exchange that hangs", "hbf_csr_job.sv", "if (ended || «age[RUN_LG]»)          rd_hold", "1'b0"),
    ("exchange waits for ever for older reads", "hbf_csr_job.sv", "if (flushing || !run || «age[OLD_LG]») begin", "1'b0"),
    ("exchange begun after the link was lost", "hbf_csr_job.sv", "if («flushing» || !run || age[OLD_LG]) begin", "1'b0"),
    ("flush waits for a job that is not taken", "hbf_csr_job.sv", "end else if («!regjob && !told && flushing») begin", "1'b0"),
    ("second answer after a job taken late", "hbf_csr_job.sv", "else if ((ended && !regjob && «!told») || tell) an_valid", "1'b1"),
    ("one of two jobs in one write lost", "hbf_csr_job.sv", "(go || («^rj_go» && !an_valid));", "|rj_go"),
    ("pair exchanged again and again", "hbf_csr_job.sv", "left[pick] <= «1'b0»;", "1'b1"),
    ("goes on after a pair that failed", "hbf_csr_job.sv", "ended = !remap || «ad_status != '0» || left == '0;", "1'b0"),
    ("end of an erase taken for that of an exchange", "hbf_csr_job.sv", "assign done  = ad_done && «ad_dop != AD_ERASE»;", "1'b1"),
    ("erase cut short looks complete", "hbf_csr_job.sv", "st_erase == 2'd1 ? «2'd3» : st_erase;", "2'd2"),
    ("refused job shows the end of the other", "hbf_csr_job.sv", "ended && regjob && «st_reg == 2'd1»)", "1'b1"),
    ("job waits for core dies that are off", "hbf_csr_job.sv", "else if («!run» || offer[ASK_LG]) begin", "1'b0"),
    ("waits for ever for a job to be taken", "hbf_csr_job.sv", "|| «offer[ASK_LG]») begin", "1'b0"),
    ("time for the second pair counted from the first one", "hbf_csr_job.sv", "offer    <= «'0»;\n                end", "(ASK_LG+1)'(age)"),
    ("waits for ever for the end of a remapping", "hbf_csr_job.sv", "(flushing || «age[RUN_LG]»)", "1'b0"),
    ("two pages in one cycle counted once", "hbf_log.sv", "return «32'(x[0]) + 32'(x[1])»;", "32'(|x)"),
    ("entries numbered from 0", "hbf_log.sv", "(to_lnk ? n_lnk : n_err) + «32'd1»};", "32'd0"),
    ("page logged as lost before the last stage", "hbf_log.sv", "pe_uecc[c] && «pe_lvl[c] >= cfg_max_lvl»;", "1'b1"),
    ("lost link events not counted", "hbf_log.sv", "2'(pf_full[1]) + 2'(«lk_full»);", "1'b0"),
    ("neighbour block marked", "hbf_log.sv", "blk    = 13'({«e.page[PL_LG+BLK_LG +: LB_W]»,", "e.page[PL_LG+BLK_LG-1 +: LB_W]"),
    ("mark wipes the others of its word", "hbf_log.sv", "lm_wdata <= «lm_rdata» | (128'd1", "128'd0"),
    ("read and forget does not forget", "hbf_log.sv", "lm_we <= «lg_page == 3'd6 && k >= 6'd2»;", "1'b0"),
    ("map wiped by every reset", "hbf_log.sv", "lm_we <= «wipe_want || cold»;", "1'b1"),
    ("half of a full ring shown", "hbf_log.sv", "3'd1:    there <= «w_err» ||", "1'b0"),
    ("empty log looks like a page of zeros", "hbf_log.sv", "3'd1:    lg_none <= «!w_err && n_err == '0»;", "1'b0"),
    ("highest temperature since power-up in a snapshot", "hbf_log.sv", "{st_share, «tj_snap», st_tj}, {flags", "tj_top"),
    ("time ignores the speed grade", "hbf_log.sv", "(11'd1 << «lg_grade»);", "2'd0"),
    ("minutes are hours", "hbf_log.sv", "lg_interval[1:0] == 2'd1 ? «min_t» : h_t;", "h_t"),
    ("all kinds go into the error log", "hbf_log.sv", ": «e.kind > 4'd10 || lg_kind[e.kind]»;", "1'b1"),
    ("snapshot asked for while one is taken forgotten", "hbf_log.sv", "if (lg_snap || snap_due) snap_want <= «1'b1»;", "st != SNAP"),
    ("wish for a snapshot kept until its end", "hbf_log.sv", "if («any && idx == 4'd8») snap_want", "st == SNAP && k == 6'd5"),
    ("event of the link given to nobody", "hbf_log.sv", "to_lnk <= «e.kind == EV_LINK»;", "1'b0"),
    ("limit rounded down", "hbf_csr_tmr.sv", "ADD:   x <= x + «t»;", "XW'(0)"),
    ("limit counted in single cycles", "hbf_csr_tmr.sv", "assign sh   = {«!sel», 1'b0,", "1'b0"),
    ("no limit becomes the shortest one", "hbf_csr_tmr.sv", "limit    <= over ? '1 : «x[31:0]»;", "x[31:0] | 32'(x == '0)"),
    ("minute of 64 seconds", "hbf_csr_tmr.sv", "t <= by60 ? «x << 2» :", "'0"),
    ("very long limit turns round", "hbf_csr_tmr.sv", "assign over = «x[XW-1:32] != '0»;", "1'b0"),
    ("calculation runs over its width", "hbf_csr_tmr.sv", "sixty == '0) || «x[XW-1:TOP] != '0» ? ROUND", "1'b0"),
]

EXTRA = {       # what a bug needs beside its place, for the copy: here the comparison of a read with the write places as they were
    "hbf_route.sv": [("        logic [WAIT_LG:0]   a_age;\n", "        logic [WAIT_LG:0]   a_age;\n        logic               a_late;\n"),
                     ("        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (", """        logic [1:0]         old_v;
        cmd_t [1:0]         old_q;
        always_ff @(posedge clk) {old_v, old_q} <= {aq_v, aq};
        assign a_late = (old_v[0] && hit(old_q[0], ar)) || (old_v[1] && hit(old_q[1], ar));
        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (""")]}


def planted(good, bugs):
    """The text for one place: the good one, or that of the bug that is switched on."""
    if bugs[0][1] is None:                              # "condition ? value :" is left out
        cond, rest = good.split("?", 1)
        assert len(bugs) == 1
        return f"(hbf_bug::n != {bugs[0][0]} && ({cond})) ?{rest}"
    if good.endswith(";"):
        return "".join(f"if (hbf_bug::n == {k}) begin {bad} end else " for k, bad in bugs) + f"begin {good} end"
    return "(" + "".join(f"hbf_bug::n == {k} ? ({bad}) : " for k, bad in bugs) + f"({good}))"


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "tb").mkdir(parents=True)
    (WORK / "rtl/hbf").mkdir(parents=True)
    (WORK / "results").mkdir()
    for f in RTL:
        shutil.copy(ROOT / f"rtl/hbf/{f}.sv", WORK / "rtl/hbf")
    shutil.copytree(ROOT / "tb/hbf_csr", WORK / "tb/hbf_csr", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", WORK / "rtl")
    for f in ("hbf_pkg.sv", "hbf_csr_tmr.sv"):          # the timers are also built alone
        text = (WORK / "rtl/hbf" / f).read_text()
        if f == "hbf_pkg.sv":
            (WORK / "rtl/hbf" / f).write_text(SWITCH + text)
    edits = {}
    for k, (name, file, where, bad) in enumerate(BUGS, 1):
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, {}).setdefault((at, at + len(good)), []).append((k, bad))
    for file, places in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        order = sorted(places)
        assert all(a[1] <= b[0] for a, b in zip(order, order[1:])), f"{file}: bugs on top of each other"
        for a, b in reversed(order):
            text = text[:a] + planted(text[a:b], places[a, b]) + text[b:]
        for old, new in EXTRA.get(file, []):
            assert text.count(old) == 1, f"{file}: {old}"
            text = text.replace(old, new)
        (WORK / "rtl/hbf" / file).write_text(text)
    # the timers are also built alone, there without hbf_pkg
    run = (WORK / "tb/hbf_csr/run.py").read_text()
    (WORK / "rtl/hbf/hbf_bug.sv").write_text(SWITCH)
    old = '        return [ROOT / "rtl/hbf/hbf_csr_tmr.sv"]\n'
    assert old in run
    (WORK / "tb/hbf_csr/run.py").write_text(run.replace(old, '        return [ROOT / "rtl/hbf/hbf_bug.sv", ROOT / "rtl/hbf/hbf_csr_tmr.sv"]\n'))


def run(kind, params="", case="", **env):
    args = [] if kind == "tmr" else [BASE] + params.split()
    if case:
        env["CASE"] = case
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_csr/run.py"), kind, *args], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "KEEP": "1", **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_\w+\.(\w+) failed", out)[:1]
    fired = sorted(set(re.findall(r"\b(a_\w+)", " ".join(x for x in out.splitlines() if "%Error" in x or "Assertion failed" in x))))
    return failed + fired


def stamp():
    """Design and tests of today."""
    files = [ROOT / f"rtl/hbf/{f}.sv" for f in RTL] + sorted(HERE.glob("tb_*.sv")) + sorted(HERE.glob("test_*.py"))
    return digest(files + [HERE / f"{f}.py" for f in ("bench", "ref", "spec_regs")])


def passes(what):
    """The copy without a bug passes these tests."""
    done = WORK / "passed.json"
    good = json.loads(done.read_text()) if done.exists() else []
    if list(what) not in good:
        rc, out = run(*what, PLUS="+bug=0")
        assert rc == 0 and not verdict(out) and "FAIL=0" in out, "the copy fails without a bug: " + out[-3000:]
        done.write_text(json.dumps(good + [what]))


def keep(table, now):
    """The table in the order of the list; a bug that has another name now is gone."""
    rows = {b[0]: table[b[0]] for b in BUGS if b[0] in table}
    today = [x for x in rows.values() if x.get("stamp") == now]
    lines = ",\n".join(f"  {json.dumps(n)}: {json.dumps(x)}" for n, x in rows.items())
    KEPT.write_text(f'{{\n "command": "python tb/hbf_csr/mutate.py",\n "stamp": "{now}",\n "planted": {len(today)},\n'
                    f' "caught": {sum(bool(x["caught_by"]) for x in today)},\n "older": {len(BUGS) - len(today)},\n "bugs": {{\n{lines}\n }}\n}}\n')


def main():
    end = time.monotonic() + 60 * float(os.environ.get("MINUTES", "1e6"))
    now, mark = stamp(), WORK / "stamp"
    if not os.environ.get("KEEP"):
        plant()
        mark.write_text(now)
    assert mark.read_text() == now, "the copy is not from the files of today: run without KEEP"
    for what in [(k, "", "") for k in ("tmr", "regs", "cmd", "route", "log", "all")] + sorted(set(SPECIAL.values())):
        passes(what)
    print("copy without a bug: all tests pass", flush=True)
    table = json.loads(KEPT.read_text())["bugs"] if KEPT.exists() else {}
    only, missed = os.environ.get("ONLY"), 0
    todo = [(k, b[0]) for k, b in enumerate(BUGS, 1)
            if (re.search(only, b[0]) if only else table.get(b[0], {}).get("stamp") != now)]
    for i, (k, name) in enumerate(todo):
        if time.monotonic() > end:
            print(f"{len(todo) - i} left for the next call")
            break
        file, why = BUGS[k-1][1], []
        plan = [SPECIAL[name]] if name in SPECIAL else [(r, "", "") for r in RUNS[file]]
        if table.get(name, {}).get("caught_by"):
            kind, test = table[name]["caught_by"][0].split(": ")
            plan = [(k, params, rf"\.{test}$") for k, params, _ in plan if k == kind] + plan
        for what in plan:
            try:
                why = verdict(run(*what, PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1")[1])
            except subprocess.TimeoutExpired:
                why = ["the simulation does not end"]
            if why:
                passes(what)
                why = [f"{what[0]}: {why[0]}"] + why[1:]
                break
        missed += not why
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        table[name] = {"file": file, "caught_by": why, "stamp": now}
        keep(table, now)
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
