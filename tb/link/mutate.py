#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the link; every one must be caught.

  python tb/link/mutate.py               all of them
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
BUGS = [  # name, file, text with the right expression in << >>, wrong expression, tests to run
    # register slice
    ("slice: waiting word overwritten", SLICE, "if (<<!go && i_valid && !s_valid>>)", "!go && i_valid", "random_stalls"),
    ("slice: waiting word forgotten", SLICE, "o_data <= <<s_valid ? s_data : i_data>>;", "i_data", "random_stalls"),
    ("slice: always ready", SLICE, "assign i_ready = <<!s_valid>>;", "1'b1", "random_stalls"),
    # bring-up
    ("cfg: bursts still split", CFG, "state == S_SPLIT ? <<NO_SPLIT>> :", "32'h0000_0F0F", "pages_out_of_order"),
    ("cfg: last port forgotten", CFG, "if (<<32'(port) == PORTS - 1>>) state", "32'(port) == PORTS - 2", "pages_out_of_order"),
    ("cfg: ready before the other die", CFG, "if (<<prdata[B_ACTIVE]>>) begin", "1'b1", "bring_up"),
    ("cfg: lost link still ready", CFG, "ready <= <<1'b0>>;\n                down", "ready", "link_lost"),
    ("cfg: software write turned into a read", CFG, "pwrite <= csr_turn ? <<csr_write>> :", "1'b0", "bring_up"),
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
    ("dev: WLAST of the port next to it", DEV, ".i_data({wd[p], <<wl[p]>>})", "wl[p ^ 1]", "random_free"),
    # inside the open core: would this bench see it?
    ("open core: a granule too many given back per beat", AOU + "AOU_RX_CRD_CTRL.sv", "w_cnt_rp_r_credit_return_rx[i] = <<R512b_G>>;", "R512b_G + 9'd1", "random_slow_npu"),
]
PARAMETERS = [  # the same, with a build of its own
    ("host: read buffer of one flit", HOST, ".RX_R(<<RX_R>>), .RX_B(RX_B)", "ONE_BEAT", "blocked_port"),
    ("dev: 16 bursts in service", DEV, ".RD_MO(<<RD_MO>>), .WR_MO(WR_MO)", "16", "deep_memory"),
]
SWITCH = """package link_bug_pkg;
    function automatic int chosen();
        if (!$value$plusargs("bug=%d", chosen)) chosen = 0;
    endfunction
    int bug = chosen();
endpackage
"""


def run(tests, bug=0, folder="switched", reuse=os.environ.get("REUSE") == "1"):
    """Names of the failed test functions and the first message of the bench or an assertion."""
    p = subprocess.run([sys.executable, str(WORK / "src/tb/link/run.py"), "func"], cwd=WORK, capture_output=True, text=True, timeout=7200,
                       env={**os.environ, "BUILD_ROOT": str(WORK / folder), "RESULTS": str(WORK / "results"), "TESTCASE": tests,
                            "REUSE": str(int(reuse)), "PLUSARGS": f"+bug={bug}"})
    out = p.stdout + p.stderr
    end = re.search(r"^link_func: \d+ test functions, (\d+) tests, failed: (.*)$", out, re.M)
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
        failed, why = run(",".join(sorted({b[4] for _, b in bugs})))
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
