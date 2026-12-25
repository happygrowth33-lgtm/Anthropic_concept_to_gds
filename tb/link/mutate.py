#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the link; every one must be caught.

  python tb/link/mutate.py               all of them
  HOST=model python tb/link/mutate.py    those in the base die's end, against the model of the NPU's end: minutes in place of hours
  ONLY='<regular expression>' python ... some of them
  REUSE=1 python ...                     without building again: allowed as long as only Python files have changed

Compiling the link takes ten minutes, so all bugs that are a changed expression go into one build, each behind a
number that is chosen when the simulation starts: +bug=7 switches on bug 7 alone, +bug=0 is the unchanged design and
has to pass all tests used here. Changed parameters need a build of their own.
A bug counts as caught only if the simulation ran and a test or an assertion failed; without a simulation the script stops.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "link_mutants"
AOU = "third_party/tt-oca-harness-aou/RTL/"
SLICE, CFG, CORE, HOST, DEV = (f"rtl/link/hbf_link_{x}.sv" for x in ("slice", "cfg", "core", "host", "dev"))
FIFO, RX, RXW, RXQ, TX, CTL, GIVE = (f"rtl/link/hbf_link_{x}.sv" for x in ("fifo", "rx", "rxw", "rxq", "tx", "ctl", "give"))
MODEL = os.environ.get("HOST") == "model"
MODEL_BUGS = [  # the base die's end; a test "model:x" is one of test_link_model.py
    ("fifo: word read before it is there", FIFO, "(pop || !valid) && <<wp != rp>> && !stop", "1'b1", "random_free"),
    ("fifo: word on offer replaced", FIFO, "fetch = (<<pop || !valid>>) &&", "1'b1", "random_stalls"),
    ("rx: empty flits counted as waiting: no start if one comes before our FDI is Active", RX, "pending <= <<late>> || w_pend", "pl_valid || fv || late", "bring_up"),
    ("rx: cancelled flits used", RX, "fv && <<!pl_flit_cancel>> &&", "1'b1", "lost_flits"),
    ("rx: empty flits taken apart", RX, "!flush && <<f[7:6] == 2'b11>>;", "1'b1", "model:any_packing"),
    ("rx: rest of a beat in the next flit lost", RX, "in_w[i] |= <<4'(i) < run>>;", "1'b0", "random_free"),
    ("rx: two beats in a lane not marked", RX, "lane_two[l] = <<(s_w[3*l+1] && in_w[3*l]) || (s_w[3*l+2] && (in_w[3*l] || in_w[3*l+1]))>>;", "1'b0", "random_free"),
    ("rx: request over the end of a flit lost", RX, "qs = {s_q, <<k_s>>}", "2'b00", "model:any_packing"),
    ("rx: requests before the own four not counted", RX, "lb[l] = <<base[l / 4]>> +", "4'd0", "model:dense_requests"),
    ("rx: good flits reported", RX, "if (<<|wrong>>) bad", "fv", "random_free"),
    ("rx: unknown messages not reported", RX, "& {<<|odd>>, |s_c", "1'b0", "model:wrong_message"),
    ("rx: two CrdtGrants in a flit not reported", RX, "late, <<(s_c & (s_c - 1'b1)) != '0>>}", "1'b0", "model:wrong_message"),
    ("rx: CrdtGrants across the end of a flit and behind it not reported", RX, "<<|s_c && late>>,", "1'b0", "model:wrong_message"),
    ("rx: upper ID bits of a request lost", RX, "b[0][3:2], <<b[1][4:1]>>, b[3]", "4'd0", "equal_low_ids"),
    ("rxw: start of the next beat dropped with the end of this one", RXW, "need & <<~(end_l & two)>> :", "16'hFFFF", "random_free"),
    ("rxw: beat taken before its end is there", RXW, "go  = mv && <<&(hv | ~need)>>;", "&(hv | ~need | end_l)", "lost_flits"),
    ("rxw: last beat one early", RXW, "beat == <<len[rp[2:0]]>>;", "len[rp[2:0]] - 8'd1", "random_free"),
    ("rxw: list of the burst lengths runs over", RXW, "aw_stop[p] = <<4'(wp - rp) >= 4'd6>>;", "1'b0", "model:stopped_requests"),
    ("rxq: no limit of the reads in service", RXQ, "r_ok[p]   <= <<rd_n < $bits(rd)'(RD_MO)>>;", "1'b1", "deep_memory"),
    ("rxq: two requests into one FIFO at once", RXQ, "(cv[i] && <<to[i] != to[c]>>)", "1'b1", "model:dense_requests"),
    ("rxq: the fifth request passes older ones", RXQ, "sent[c] = cv[c] && <<!gone[c]>>;", "1'b1", "model:dense_requests"),
    ("rxq: a column forgets that its request has left", RXQ, "gone <= <<(gone | sent) & ~past>>;", "sent & ~past", "model:dense_requests"),
    ("rxq: every flit starts at the first memory", RXQ, "to: <<wp + i_before[i]>>, d:", "i_before[i]", "random_free"),
    ("rxq: requests leave before the profile is known", RXQ, ".dout(ar[p]), .stop(<<!open>>)", "1'b0", "model:other_profile"),
    ("rxq: too few places in front of the ports", RXQ, "load[c]              = <<room[c] && qv[{cm[c], 2'(c)}]>>;", "qv[{cm[c], 2'(c)}]", "model:stopped_requests"),
    ("rxq: no more than 32 open writes", RXQ, ".stop(<<aw_stop[p] || !open>>), .fetch(aw_free", "wr >= 12'd32 || aw_stop[p] || !open", "page_in_single_writes"),
    ("tx: read data without credit", TX, "rv[p] && <<one[p]>>) && enable", "1'b1", "random_slow_npu"),
    ("tx: second beat without credit", TX, "rs[p] && <<two[p]>> :", "one[p]", "random_slow_npu"),
    ("tx: a beat paid late", TX, "11'(r_credit[p]) - (<<step && go[p]>> ?", "r_done[p]", "random_slow_npu"),
    ("tx: responses without credit", TX, "!bgo[p] && <<some[p]>> && enable", "1'b1", "responses_wait"),
    ("tx: rest of a beat not sent", TX, "g = <<2400'(rest)>> |", "2400'(0)", "pages_out_of_order"),
    ("tx: response in the place of a beat", TX, "{l[1], h[1]} = <<2'b00>>;", "{l[1], h[1]}", "with_writes"),
    ("tx: second beat of a port lost", TX, "head <= <<rs[p] ? second : in>>;", "in", "random_free"),
    ("tx: waiting flit overwritten", TX, "pv && <<!full>>;", "1'b1", "random_stalls"),
    ("tx: credits sent twice", TX, "mc_ready   = next && n_pv && <<mc_go>>;", "mc_go && gap[0]", "random_free"),
    ("tx: third response bit lost", TX, "{2'b0, <<resp[2]>>, id[13:10], user}", "1'b0", "random_free"),
    ("ctl: stall request of the PHY ignored", CTL, "stall_q <= <<pl_stallreq>>;", "1'b0", "retrain"),
    ("ctl: credits for the port next to it", CTL, "rx_mc_port == <<2'(p)>>;", "2'(p) ^ 2'd1", "random_free"),
    ("give: a beat gives credit for one granule less", GIVE, "(back[k][q] ? <<10'(UNIT[k])>> :", "10'(UNIT[k]) - 10'(k == 2)", "random_free"),
    ("give: what the CrdtGrant says is given again", GIVE, "10'(ALL[k]) - <<worth(code(10'(ALL[k])))>> :", "10'd0", "random_free"),
    ("give: credits of a header not taken off", GIVE, "p == 2'(q) ? <<worth(c[k])>> :", "10'd0", "random_free"),
    ("give: credits for another port", GIVE, ".i_data({<<p>>, c[4][1:0]", "t", "random_free"),
    ("cfg: another profile accepted", CFG, "if (<<prdata[25:0] != '0>>) mismatch", "1'b0", "model:other_profile"),
    ("cfg: profile of two ports looked at", CFG, "if (port == <<3'd3>>) begin", "3'd1", "model:other_profile"),
    ("cfg: ready before the other die", CFG, "if (<<prdata[B_ACTIVE]>>) state", "1'b1", "bring_up"),
    ("cfg: LinkError not seen", CFG, "assign lost     = <<pl_state_sts == LINKERROR>> ||", "1'b0", "link_lost"),
    ("cfg: a disabled link not seen", CFG, "|| <<pl_state_sts == DISABLED>>));", "1'b0", "link_lost"),
    ("cfg: software can mask errors and hold requests", CFG, "&& <<!locked>> :", "1'b1", "bring_up"),
    ("cfg: lost link still ready", CFG, "ready <= <<1'b0>>;\n                down", "ready", "link_lost"),
    ("dev: WLAST of the port next to it", DEV, "= {wd[p], <<wl[p]>>};", "wl[p ^ 1]", "random_free"),
]
BUGS = [  # name, file, text with the right expression in << >>, wrong expression, tests to run
    # register slice
    ("slice: waiting word overwritten", SLICE, "if (<<!go && i_valid && !s_valid>>)", "!go && i_valid", "random_stalls"),
    ("slice: waiting word forgotten", SLICE, "o_data <= <<s_valid ? s_data : i_data>>;", "i_data", "random_stalls"),
    ("slice: always ready", SLICE, "assign i_ready = <<!s_valid>>;", "1'b1", "random_stalls"),
    # bring-up
    ("cfg: bursts still split", CFG, "state == S_SPLIT ? <<NO_SPLIT>> :", "32'h0000_0F0F", "pages_out_of_order"),
    ("cfg: last port forgotten", CFG, "if (<<32'(port) == PORTS - 1>>) state", "32'(port) == PORTS - 2", "pages_out_of_order"),
    ("cfg: software write turned into a read", CFG, "pwrite <= csr_turn ? <<csr_write>> && !locked :", "1'b0", "bring_up"),
    ("cfg: software can mask errors and hold requests", CFG, "&& <<!locked>> :", "1'b1", "page_in_single_writes"),
    ("cfg: LinkError not seen", CFG, "assign lost     = <<pl_state_sts == LINKERROR>> ||", "1'b0", "link_lost"),
    # what the wrapper adds to the core
    ("core: upper ID bits lost on R", CORE, "FLEX'({m_r_resp[p][2], <<m_r_id[p][13:AOU_ID]>>, m_r_user[p]})", "4'd0", "equal_low_ids"),
    ("core: third response bit lost", CORE, "s_r_resp[p] = {<<s_rflex[p][USER + HI]>>, s_rresp[p]}", "1'b0", "random_free"),
    ("core: AW with the user bits of AR", CORE, "FLEX'({s_aw_id[p][13:AOU_ID], <<s_aw_user[p]>>})", "s_ar_user[p]", "random_free"),
    ("core: top address bit cut", CORE, "m_aw_addr[p] = <<m_awaddr[p][35:0]>>;", "{1'b0, m_awaddr[p][34:0]}", "random_free"),
    ("core: requests taken before the link is up", CORE, "assign s_ar_ready = <<arready & {PORTS{link_ready}}>>;", "arready", "bring_up"),
    ("core: cancelled flits used", CORE, ".I_FDI_PL_0_FLIT_CANCEL(<<pl_flit_cancel>>)", "1'b0", "lost_flits"),
    ("core: stall request of the PHY ignored", CORE, ".I_FDI_PL_0_STALLREQ(<<pl_stallreq>>)", "1'b0", "retrain"),
    ("core: write responses wait for the read channel", CORE, ".I_AOU_RX_AXI_S_BREADY(<<s_b_ready>>)", "s_b_ready & s_r_ready", "blocked_channel"),
    # the two ends
    ("host: ports share one ready", HOST, ".o_valid(r_valid[p]), .o_ready(<<r_ready[p]>>)", "r_ready[0]", "blocked_port"),
    # inside the open core: would this bench see it?
    ("open core: a granule too many given back per beat", AOU + "AOU_RX_CRD_CTRL.sv", "w_cnt_rp_r_credit_return_rx[i] = <<R512b_G>>;", "R512b_G + 9'd1", "random_slow_npu"),
]
PARAMETERS = [  # the same, with a build of its own
    ("host: read buffer of one flit", HOST, ".RX_R(<<RX_R>>), .RX_B(RX_B)", "ONE_BEAT", "blocked_port"),
]
if MODEL:
    BUGS, PARAMETERS = MODEL_BUGS, []
PARAMS = os.environ.get("PARAMS", "RX_W=168 WR_MO=128" if MODEL else "").split()
SWITCH = """package link_bug_pkg;
    function automatic int chosen();
        if (!$value$plusargs("bug=%d", chosen)) chosen = 0;
    endfunction
    int bug = chosen();
endpackage
"""


def run(tests, bug=0, folder="switched", reuse=os.environ.get("REUSE") == "1"):
    """Names of the failed test functions and the first message of the bench or an assertion."""
    kind, tests = tests.split(":") if ":" in tests else ("bw" if tests == "with_writes" else "func", tests)
    p = subprocess.run([sys.executable, str(WORK / "src/tb/link/run.py"), kind, *PARAMS], cwd=WORK, capture_output=True, text=True, timeout=7200,
                       env={**os.environ, "BUILD_ROOT": str(WORK / folder), "RESULTS": str(WORK / "results"), "TESTCASE": tests,
                            "REUSE": str(int(reuse)), "PLUSARGS": f"+bug={bug}"})
    out = p.stdout + p.stderr
    end = re.search(r"^link_\w+: \d+ test functions, (\d+) tests, failed: (.*)$", out, re.M)
    if not end or "cocotb.regression" not in out:
        sys.exit("no simulation took place:\n" + out[-3000:])
    failed = [] if end[2] == "none" else end[2].split(", ")
    why = re.findall(r"Assertion failed in [^\n]*|(?:AssertionError|[A-Z]\w*Error)[^\n]*", out)
    return failed, re.sub(r"\s+", " ", why[0])[:160] if why else ""


def sources(edits):
    """Fresh copy of the sources with the edits (file, marked text, new text for the marked expression)."""
    for sub in ("rtl/link", "tb/link", "third_party/tt-oca-harness-aou"):
        shutil.rmtree(WORK / "src" / sub, ignore_errors=True)
        shutil.copytree(ROOT / sub, WORK / "src" / sub, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "rtl/ram_1r1w.sv", WORK / "src/rtl/ram_1r1w.sv")
    first = WORK / "src" / AOU / "packet_def_pkg.sv"            # the file that is compiled first
    first.write_text(SWITCH + first.read_text())
    for file, text, new in edits:
        a, good, b = re.fullmatch(r"(.*)<<(.*)>>(.*)", text, re.S).groups()
        src = WORK / "src" / file
        old = src.read_text()
        assert old.count(a + good + b) == 1, f"{file}: '{a + good + b}' is not there exactly once"
        src.write_text(old.replace(a + good + b, a + new.replace("GOOD", good) + b))


def tell(name, tests, failed, why):
    print(f"{'caught' if failed else 'MISSED'}  {name}: {tests}: {why}", flush=True)
    return not failed


def main():
    only = os.environ.get("ONLY", "")
    bugs = [(n, b) for n, b in enumerate(BUGS, 1) if re.search(only, b[0])]
    params = [b for b in PARAMETERS if re.search(only, b[0])]
    missed = 0
    if bugs:
        sources([(b[1], b[2], f"(link_bug_pkg::bug == {n} ? ({b[3]}) : (GOOD))") for n, b in enumerate(BUGS, 1)])
        for i, kind in enumerate(("", "model:", "with_writes")):
            tests = sorted({b[4].removeprefix("model:") for _, b in bugs if (b[4] == kind if i == 2 else b[4].startswith("model:") == (i == 1) and b[4] != "with_writes")})
            if not tests: continue
            failed, why = run("model:" * (i == 1) + ",".join(tests), reuse=os.environ.get("REUSE") == "1" or i > 0)
            if failed:
                sys.exit(f"the unchanged design fails {failed}: {why}")
        print("no bug: all tests used here pass", flush=True)
        for n, b in bugs:
            missed += tell(b[0], b[4], *run(b[4], n, reuse=True))
    for b in params:
        sources([(b[1], b[2], b[3])])
        missed += tell(b[0], b[4], *run(b[4], folder=re.sub(r"\W+", "_", b[0])))
    print(f"{len(bugs) + len(params)} bugs planted, {len(bugs) + len(params) - missed} caught")
    return missed


sys.exit(main())
