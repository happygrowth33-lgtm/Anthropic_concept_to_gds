#!/usr/bin/env python3
"""Plant bugs in a copy of the adapter, one at a time; every one must be caught.

  python tb/ucie/adapter/mutate.py               all of them
  ONLY='<regular expression>' python ...         some of them; the record keeps what is known of the others
  GO_ON=1 python ...                             after an interruption: with the build of before, the bugs not caught yet

One build holds all bugs, each behind a switch of its own that a simulation sets when it starts (+bug=<number>). So
the list costs one build and not one for every bug. With all switches off the copy has to pass every test used here
first. A bug counts as caught only if the simulation ran and a test or an assertion failed.
Result: results/ucie_adapter_mutants.json
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import version

ROOT = Path(__file__).resolve().parent.parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "adapter_mutants"
OUT = Path(os.environ.get("RESULTS", ROOT / "results"))
PKG, TX, RX, SB, LSM, TOP = (f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", ""))
BUGS = [  # name, file, correct text, the same with the bug behind its switch BUG (both may be a pair: two places), tests to run
    # numbers and CRC
    ("numbers: 0 follows 255", PKG, "return n == SEQ_LAST ? SEQ_FIRST", "return n == SEQ_LAST && !BUG ? SEQ_FIRST", "gapless"),
    ("numbers: distance over the wrap one too long", PKG, "return a >= b ? a - b :", "return a >= b || BUG ? a - b :", "gapless,damage"),
    ("crc: header not covered", TX, "base[0 +: CRC_W] ^ crc_hdr(hdr) ^ own", "base[0 +: CRC_W] ^ (BUG ? '0 : crc_hdr(hdr)) ^ own", "bring_up"),
    ("crc: second half without the number", TX, "base[CRC_W +: CRC_W] ^ own)", "base[CRC_W +: CRC_W] ^ (BUG ? '0 : own))", "bring_up"),
    ("crc: second half not checked", RX, "&& rem1 == ref_e)", "&& (rem1 == ref_e || BUG))", "every_bit"),
    ("crc: one bit of the check left out", RX, "assign rem1   = crc_body(pl_data[HALF_W +: BODY_W])",
     "assign rem1   = crc_body(BUG ? {pl_data[HALF_W+1 +: BODY_W-1], 1'b0} : pl_data[HALF_W +: BODY_W])", "bring_up"),
    ("crc: 15 of its 16 bits compared", RX, "(rem0 == ref_e", "((rem0 == ref_e || (BUG && rem0[14:0] == ref_e[14:0]))", "every_bit"),
    # retry buffer and window
    ("window: one flit too many", TX, "cnt + CNT_W'(pl_trdy) < CNT_W'(SLOTS)", "cnt + CNT_W'(pl_trdy) < CNT_W'(SLOTS) + CNT_W'(BUG)", "dead_direction"),
    ("window: any number accepted as an acknowledgement", TX, "ack_v && rest <= cnt;", "ack_v && (rest <= cnt || BUG);", "false_numbers"),
    ("window: flit accepted together with an acknowledgement not counted", TX, "hit ? (take ? rest + 1'b1 : rest)",
     "hit ? (take && !BUG ? rest + 1'b1 : rest)", "gapless"),
    ("window: the number 0 taken for the one before 1", RX, "(c_kind == K_ACK || c_kind == K_NAK) && c_num != '0;",
     "(c_kind == K_ACK || c_kind == K_NAK) && (c_num != '0 || BUG);", "number_zero"),
    ("window: acknowledgement of a broken flit used", RX, "assign ack_v   = good && d_says;", "assign ack_v   = (good || (BUG && d_v)) && d_says;", "damage"),
    ("repeat: first flit left out", TX, "rd_ptr <= wr_ptr - RETRY_LG'(cnt);\n            rd_num <= seq_next(ackd);",
     "rd_ptr <= wr_ptr - RETRY_LG'(cnt) + RETRY_LG'(BUG);\n            rd_num <= BUG ? seq_next(seq_next(ackd)) : seq_next(ackd);", "damage"),
    ("repeat: last flit left out", TX, "start ? cnt : left", "start ? cnt - CNT_W'(BUG) : left", "last_flits"),
    ("repeat: does not begin with an explicit number", TX, "if (!run || start) ", "if (!run || (start && !BUG)) ", "damage"),
    ("repeat: a flit accepted while it begins", TX, "&& !want_n && left_n", "&& (!want_n || BUG) && left_n", "damage"),
    ("repeat: new flits in the middle of it", TX, "left_n == '0 && !rd_v_n;", "(BUG || (left_n == '0 && !rd_v_n));", "damage"),
    ("repeat: Nak ignored", TX, "(hit && ack_nak && cnt_a != '0)", "(hit && ack_nak && cnt_a != '0 && !BUG)", "repeat_lost"),
    ("repeat: timer missing", TX, " || late;", " || (late && !BUG);", "last_flits"),
    ("repeat: started twice by the timer", TX, ("assign late   = tmo == TMO_W'(REPLAY_TMO) &&", "progress || late || cnt == '0) ? '0 : tmo + 1'b1;"),
     ("assign late   = tmo == TMO_W'(REPLAY_TMO) && BUG || tmo == TMO_W'(REPLAY_TMO) &&",
      "progress || (late && !BUG) || cnt == '0) ? '0 : late ? tmo : tmo + 1'b1;"), "last_flits"),
    ("repeat: begins once more when the timer runs out in the cycle in which a Nak starts it", TX, "&& !want;", "&& (!want || BUG);", "nak_at_the_time_out"),
    ("repeat: timer not set back by an acknowledgement", TX, "(!run || busy || progress ||", "(!run || busy || (progress && !BUG) ||", "gapless"),
    ("repeat: patience not set back by an acknowledgement", TX, "since   <= (!run || progress ||", "since   <= (!run || (progress && !BUG) ||", "gapless"),
    ("repeat: nothing after a stop", TX, "tx_en && cnt_a != '0", "tx_en && cnt_a != '0 && !BUG", "retrain_any_time"),
    ("repeat: CRC in the buffer with an old header", TX, "assign ram_wdata = {t1, t0, s_d};", "assign ram_wdata = {t1, t0 ^ (BUG ? crc_hdr(hdr) : '0), s_d};", "damage"),
    ("repeat: goes on for ever", TX, "give_up <= run && spent;", "give_up <= run && spent && !BUG;", "dead_direction"),
    ("output: second place overwritten", TX, "assign go     = !k_v;", "assign go     = !k_v || BUG;", "random_traffic"),
    ("output: one part of a flit shown from the other place", TX, ".run, .next(o_next),", ".run, .next(o_next && !(BUG && p == 7)),", "bring_up"),
    ("output: acknowledgement taken as sent by a flit that does not carry it", TX, "assign ack_sent = send && tell;", "assign ack_sent = send && (tell || BUG);", "single_flits"),
    # receiver
    ("receiver: broken flit not cancelled", RX, "pl_flit_cancel <= pl_valid && !take;", "pl_flit_cancel <= pl_valid && !take && !BUG;", "damage"),
    ("receiver: repeat of a flit handed over again", RX, "assign take   = pl_valid && is_e;", "assign take   = pl_valid && (is_e || (BUG && is_p));", "doubled_flits"),
    ("receiver: framing error ignored", RX, "r_pl_valid && !r_pl_error", "r_pl_valid && (!r_pl_error || BUG)", "framing_errors"),
    ("receiver: any explicit flit shown while out of step", RX, "&& hdr_num(r_pl_data[HDR_W-1:0]) == want;", "&& (hdr_num(r_pl_data[HDR_W-1:0]) == want || BUG);", "damage"),
    ("receiver: Nak for every flit behind a loss", RX, "(d_v && !good && !asked) || (gap && !asked)", "(d_v && !good && (!asked || BUG)) || (gap && (!asked || BUG))", "damage"),
    ("receiver: a flit that calls itself 0 not asked for", RX, "&& !(rem0 == '0 && c_kind == K_EXPL && c_num == '0);",
     "&& (BUG || !(rem0 == '0 && c_kind == K_EXPL && c_num == '0));", "number_zero"),
    ("receiver: lost head of a repeat not noticed", RX, " || back;", " || (back && !BUG);", "repeat_lost"),
    ("receiver: NOP handed to the protocol layer", RX, "!in_nop && (step_n", "(!in_nop || BUG) && (step_n", "bring_up"),
    ("receiver: no acknowledgement for a few flits", RX, "|| age == AGE_W'(ACK_CYCLES);", "|| (age == AGE_W'(ACK_CYCLES) && !BUG);", "random_traffic"),
    ("receiver: no acknowledgement for repeats of what it has", RX, "(old && !d_nop);", "(old && !d_nop && !BUG);", "last_flits"),
    ("receiver: still in step after a Retrain", RX, "step           <= link_up && step_n;", "step           <= (link_up || BUG) && step_n;", "retrain_any_time"),
    # link management
    ("sideband: parity ignored", SB, "= head_ok && (^{h[63], d}) == 1'b0 &&", "= ((head_ok && (^{h[63], d}) == 1'b0) || BUG) &&", "sideband_bits"),
    ("sideband: data behind a damaged header taken for a message", SB, "&& !doubt;", "&& (!doubt || BUG);", "data_as_message"),
    ("sideband: the doubt ends with the next packet, whatever it is", SB, "(doubt || !head_ok) &&", "((doubt && !BUG) || !head_ok) &&", "data_as_message"),
    ("sideband: the doubt never ends", SB, "&& !sure;", "&& (!sure || BUG);", "data_as_message"),
    ("sideband: the doubt lasts longer than it has to", SB, "&& !sb_has_data(d[4:0]) :", "&& !sb_has_data(d[4:0]) && !BUG :", "sideband_bits"),
    ("sideband: message for another receiver taken", SB, "&& h[57:56] == SB_ID_D2D[1:0]", "&& (h[57:56] == SB_ID_D2D[1:0] || BUG)", "foreign_packets"),
    ("sideband: length of a foreign packet wrong", PKG, "5'b10001, 5'b11001, 5'b11000, 5'b11011: return 1'b1;",
     "5'b11011: return 1'b1;\n            5'b10001, 5'b11001, 5'b11000: return !BUG;", "foreign_packets"),
    ("sideband: sends without a credit", SB, "due != '0 && crd != '0;", "due != '0 && (crd != '0 || BUG);", "sideband_damage"),
    ("sideband: credit not returned", SB, "r_lp_cfg_crd <= done;", "r_lp_cfg_crd <= done && (!BUG || (ok && !full));", "bring_up,sideband_losses"),
    ("link: goes on without the vendor message of the partner", LSM, "(own_in || wait_cnt", "(own_in || BUG || wait_cnt", "vendor_message_lost"),
    ("link: missing vendor message not asked for", LSM, "put_want <= 1'b1;", "put_want <= !(BUG && cap_in);", "vendor_message_lost"),
    ("link: waits for the vendor message up to the time limit", LSM, "wait_cnt == WAIT_W'(SB_HOLD))", "(wait_cnt == WAIT_W'(SB_HOLD) && !BUG))", "vendor_message_lost"),
    ("link: wait for the vendor message begins before the capabilities are there", LSM, "(got_cap && !cap_in)) ?", "(got_cap && !cap_in && !BUG)) ?", "vendor_message_lost"),
    ("link: every repeat of the capabilities lengthens the wait for the vendor message", LSM, "wait_cnt <= (!waiting ||", "wait_cnt <= (!waiting || (got_cap && BUG) ||", "vendor_message_lost"),
    ("link: request sent only once", LSM, "(repeat_now && !rsp_in)", "(repeat_now && !rsp_in && !BUG)", "sideband_losses"),
    ("link: answers before the protocol layer listens", LSM, "if (req_in && up && listen && rx_open && ", "if (req_in && up && ((listen && rx_open) || BUG) && ", "bring_up"),
    ("link: old handshake counts after a Retrain", LSM, "{rsp_in, req_out, rsp_out} <= '0;\n            if (fall)",
     "{rsp_in, req_out, rsp_out} <= BUG ? {rsp_in, req_out, rsp_out} : '0;\n            if (fall)", "retrain_any_time"),
    ("link: an answer that comes during a Retrain counts for the next request", LSM, "if (!up) {rsp_in,", "if (BUG ? fall : !up) {rsp_in,", "retrain_and_losses"),
    ("link: waits for ever for a request behind the answer", LSM, "? own_in && !req_in && !rsp_out :", "? own_in && !req_in && !rsp_out && !BUG :", "late_answer"),
    ("link: a slow protocol layer of our own counted against the partner", LSM, "own_in && !req_in &&", "own_in && (!req_in || BUG) &&", "slow_partner"),
    ("link: stall granted while flits leave", LSM, "r_pl_stallreq && !tx_en && tx_quiet;", "r_pl_stallreq && ((!tx_en && tx_quiet) || BUG);", "pause"),
    ("link: LinkError of the protocol layer not passed on", LSM, "if (lp_linkerror) ", "if (lp_linkerror && !BUG) ", "link_error"),
    ("link: a Retrain again and again", LSM, "trains == TRN_W'(RETRAIN_TRIES)) fault", "trains == TRN_W'(RETRAIN_TRIES) && !BUG) fault", "dead_direction"),
    ("link: partner not told that it has to wait", LSM, "else if (hold_long && up) put_wait", "else if (hold_long && up && !BUG) put_wait", "slow_partner"),
    ("link: word that the partner needs longer ignored", LSM, "|| got_wait || (got_cap", "|| (got_wait && !BUG) || (got_cap", "slow_partner"),
    ("link: waits for ever for an answer", LSM, "if (too_long) ", "if (too_long && !BUG) ", "no_answer"),
    ("link: reset of the partner alone not noticed", LSM, "if (met && got_want) ", "if (met && got_want && !BUG) ", "partner_reset"),
    ("link: partner without retry accepted", LSM, "cap_ok <= cap_fits;", "cap_ok <= cap_fits || BUG;", "no_answer"),
    ("link: capabilities that do not fit believed at once", LSM, "cap_in <= cap_fits || cap_no;", "cap_in <= cap_fits || cap_no || BUG;", "garbled_capabilities"),
    ("link: capabilities that come after good ones still count", LSM, "if (got_cap && !cap_ok) begin",
     "if (got_cap && cap_ok && BUG) cap_ok <= cap_ok && cap_fits;\n            else if (got_cap && !cap_ok) begin", "garbled_capabilities"),
    ("link: silence after capabilities that do not fit given as the cause", LSM, "(too_long && cap_no)", "(too_long && cap_no && !BUG)", "garbled_capabilities"),
    ("link: wish for a Retrain ignored", LSM, "lp_state_req == ST_RETRAIN)", "(lp_state_req == ST_RETRAIN && !BUG))", "wish_to_retrain"),
    # wishes we refuse, states of the PHY we have not asked for
    ("output: a NOP flit carries what stands at the FDI", TX, "flit_build(hdr, s_v ? s_d : '0,", "flit_build(hdr, s_v || BUG ? s_d : '0,", "single_flits"),
    ("wishes: L1 not answered", SB, "(sub == SB_SUB_L1 ||", "((sub == SB_SUB_L1 && !BUG) ||", "power_states"),
    ("wishes: L2 not answered", SB, "|| sub == SB_SUB_L2);", "|| (sub == SB_SUB_L2 && !BUG));", "power_states"),
    ("wishes: granted, not refused", SB, "SB_RSP, SB_SUB_PMNAK, '0, '0);", "SB_RSP, BUG ? SB_SUB_L1 : SB_SUB_PMNAK, '0, '0);", "power_states"),
    ("wishes: refused at once", LSM, "assign pm_end = pm_cnt == PM_W'(PMNAK_WAIT);", "assign pm_end = pm_cnt == PM_W'(PMNAK_WAIT) || BUG;", "power_states"),
    ("wishes: every further one puts the refusal off", LSM, "pm_cnt <= pm_in && !pm_end ?", "pm_cnt <= pm_in && !pm_end && !(got_pm && BUG) ?", "power_states"),
    ("wishes: one that comes with the answer to another gets none", LSM, "pm_in  <= got_pm ||", "pm_in  <= (got_pm && !(pm_end && BUG)) ||", "power_states"),
    ("wishes: the link leaves Active", LSM, "if ((give_up ||", "if ((give_up || (got_pm && BUG) ||", "power_states"),
    ("wishes: link test with parity not refused", LSM, "put_parnak  <= got_parity;", "put_parnak  <= got_parity && !BUG;", "other_wishes"),
    ("phy: Active.PMNAK not taken for Active", LSM, "|| r_pl_state_sts == ST_PMNAK;", "|| (r_pl_state_sts == ST_PMNAK && !BUG);", "phy_states"),
    ("phy: L1, L2 or Reset borne for ever", LSM, "|| (away && !starting);", "|| (away && !starting && !BUG);", "phy_states"),
    ("phy: time limit before the first Active", LSM, "assign starting = st == S_RESET || st == S_WAKE || st == S_PHYUP;",
     "assign starting = !BUG && (st == S_RESET || st == S_WAKE || st == S_PHYUP);", "phy_states"),
    ("phy: LinkReset taken for a Retrain", LSM, "|| r_pl_state_sts == ST_LINKRESET ||", "|| (r_pl_state_sts == ST_LINKRESET && !BUG) ||", "phy_states"),
    ("phy: Disabled taken for a Retrain", LSM, "|| r_pl_state_sts == ST_DISABLED;", "|| (r_pl_state_sts == ST_DISABLED && !BUG);", "phy_states"),
    ("phy: one that does not come back given as a silent partner", LSM, "fault = away ? E_PHY : E_TIME;", "fault = away && !BUG ? E_PHY : E_TIME;", "phy_states"),
    ("phy: LinkError counted as a Retrain", LSM, "&& !up && fault == E_NONE;", "&& !up && (fault == E_NONE || BUG);", "phy_states"),
    ("counters: every cycle in Active taken for an idle one", TOP, "fdi_open && !ev_out,", "fdi_open && (!ev_out || BUG),", "gapless"),
    ("counters: the number 0 not counted", RX, "(!good || d_zero)", "(!good || (d_zero && !BUG))", "number_zero"),
    ("counters: CRC and sequence errors exchanged", TOP, "ev_seq, ev_crc, ev_nop,", "(BUG ? ev_crc : ev_seq), (BUG ? ev_seq : ev_crc), ev_nop,", "damage"),
]
SWITCH = [  # how the number of the bug gets from the environment into the package
    (PKG, "package ucie_adapter_pkg;\n", "package ucie_adapter_pkg;\n    int planted = 0;\n"),
    ("tb/ucie/adapter/tb_ucie_adapter.sv", "    string dir;\n",
     "    string dir;\n    int    bug;\n    initial if ($value$plusargs(\"bug=%d\", bug)) ucie_adapter_pkg::planted = bug;\n"),
    ("tb/ucie/adapter/run.py", 'f"+dir={work}", ', 'f"+dir={work}", "+bug=" + os.environ["BUG"], '),
]


def run(tests, bug=0, **env):
    """Names of the failed test functions and the first message of the bench or of an assertion."""
    p = subprocess.run([sys.executable, "-B", str(WORK / "src/tb/ucie/adapter/run.py"), "func"], cwd=WORK, capture_output=True, text=True, timeout=5400,
                       env={**os.environ, "BUILD_ROOT": str(WORK / "build"), "RESULTS": str(WORK / "results"), "TESTCASE": tests, "BUG": str(bug), **env})
    out = p.stdout + p.stderr
    if "BUILD_ONLY" in env:
        return p.returncode, out
    end = re.search(r"^ucie_adapter_func: \d+ test functions, (\d+) tests, failed: (.*)$", out, re.M)
    if not end or not re.search(r"cocotb.*(Running tests|running)", out):
        sys.exit("no simulation took place:\n" + out[-3000:])
    failed = [] if end[2] == "none" else end[2].split(", ")
    why = re.findall(r"Assertion failed in [^\n]*|\.sv:\d+: [^\n]*|(?:AssertionError|Fault|[A-Z]\w*Error): [^\n]*", out)
    return failed, re.sub(r"\s+", " ", why[0])[:200] if why else ""


def copy():
    """the sources with every bug behind its switch"""
    shutil.rmtree(WORK / "src", ignore_errors=True)
    shutil.copytree(ROOT / "tb/ucie/adapter", WORK / "src/tb/ucie/adapter", ignore=shutil.ignore_patterns("__pycache__"))
    (WORK / "src/rtl/ucie").mkdir(parents=True)
    for f in [ROOT / "rtl/ram_1r1w.sv", *(ROOT / "rtl/ucie").glob("ucie_adapter*.sv")]:
        shutil.copy2(f, WORK / "src" / f.relative_to(ROOT))
    pair = lambda x: x if isinstance(x, tuple) else (x,)
    changes = [(f"bug {name}", file, g, b.replace("BUG", f"(planted == {k})"))
               for k, (name, file, good, bad, _) in enumerate(BUGS, 1) for g, b in zip(pair(good), pair(bad))]
    for name, file, good, new in changes + [("the switch", *s) for s in SWITCH]:
        src = WORK / "src" / file
        text = src.read_text()
        assert text.count(good) == 1, f"{name}: the text to change is there {text.count(good)} times"
        src.write_text(text.replace(good, new))


def main():
    only, go_on = os.environ.get("ONLY", ""), os.environ.get("GO_ON") == "1"
    f, note = OUT / "ucie_adapter_mutants.json", WORK / "state.json"         # the note: sources and tests of the build in WORK
    old = json.loads(f.read_text()) if (only or go_on) and f.exists() else {}
    rows = {r["bug"]: r for r in old["bugs"]} if {k: old.get(k) for k in version()} == version() else {}      # only from today's sources
    bugs = [(k, b) for k, b in enumerate(BUGS, 1) if re.search(only, b[0]) and not (go_on and rows.get(b[0], {}).get("caught_by"))]
    state = json.loads(note.read_text()) if go_on else {**version(), "good": []}
    if {k: state[k] for k in version()} != version():
        sys.exit("the sources have changed since the build")
    if not go_on:
        note.unlink(missing_ok=True)
        copy()
        failed, out = run("", BUILD_ONLY="1")
        if failed:
            sys.exit("the build failed:\n" + out[-3000:])
    todo = sorted({t for _, b in bugs for t in b[4].split(",")} - set(state["good"]))
    if todo:
        failed, why = run(",".join(todo), REUSE="1")
        if failed:
            sys.exit(f"with all switches off fail {failed}: {why}")
        print(f"with all switches off the copy passes {', '.join(todo)}", flush=True)
    note.write_text(json.dumps({**state, "good": sorted(state["good"] + todo)}))
    missed = 0
    OUT.mkdir(exist_ok=True)
    for k, (name, file, good, bad, tests) in bugs:
        for t in tests.split(","):              # the first test that fails is enough
            failed, why = run(t, k, REUSE="1")
            if failed:
                break
        missed += not failed
        rows[name] = dict(bug=name, file=file, correct=good, planted=bad, tests=tests, caught_by=failed, first_message=why)
        known = [rows[b[0]] for b in BUGS if b[0] in rows]
        f.write_text(json.dumps(dict(planted=len(known), caught=sum(bool(r["caught_by"]) for r in known), **version(), bugs=known), indent=1) + "\n")
        print(f"{'caught' if failed else 'MISSED'}  {name}: {', '.join(failed) or tests}: {why}", flush=True)
    print(f"{len(bugs)} bugs planted, {len(bugs) - missed} caught")
    return missed


sys.exit(main())
