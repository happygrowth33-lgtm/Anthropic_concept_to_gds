#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the logical PHY; every one must be caught.

  python tb/ucie/phy/mutate.py                    all of them, one after the other, one to five minutes each
  ONLY='<regular expression>' python ...          some of them

The unchanged design has to pass the same tests in the same folder first. A bug counts as caught only
if the simulation ran and a test or an assertion failed; a build that fails stops the script.
The verdicts go to results/ucie_phy_mutants.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "ucie_phy_mutants"
RESULTS = Path(os.environ.get("RESULTS", ROOT / "results"))
FOLDER = {"tx": "ucie_tx", "rx": "ucie_rx", "sb": "ucie_sb", "train": "ucie_pair", "data": "ucie_pair"}
TX, RX, AL, LT, ST, SR, TOP = (f"rtl/ucie/ucie_{n}.sv" for n in
                               ("logphy_tx", "logphy_rx", "logphy_align", "logphy_ltsm", "sideband_tx", "sideband_rx", "logphy"))
PKG = "rtl/ucie/ucie_phy_pkg.sv"
BUGS = [  # name, file, [(correct text, broken text), ...], set, tests to run
    # two equal dies agree on these, the link comes up with them
    ("package: the partner is told that the clock may stop", PKG, [("64'h0000_0000_0000_0205", "64'h0000_0000_0000_0005")], "train", "what_is_said"),
    ("package: a message with the code of another one", PKG, [("M_CAL        = 16'hA5_02;", "M_CAL        = 16'hA5_01;")], "train", "what_is_said"),
    ("tx: upper spare lane carries the lane next to it", TX, [("lane[B+HALF-1] & {UI{up", "lane[B+HALF-2] & {UI{up")], "tx", "flits_and_silence"),
    ("tx: scrambler runs on without a flit", TX, [("else if (i_go || burst)      scr[k]", "else                         scr[k]")], "tx", "flits_and_silence"),
    ("rx: a few wrong bits on the valid lane lose the flit", RX, [("VLD_MIN = UI/4;", "VLD_MIN = UI/4 + 4;")], "rx", "framing"),
    ("rx: pointer crosses in binary", RX, [("wr_gray <= gray(wr + 1'b1);", "wr_gray <= wr + 1'b1;"), ("seen[i] = ^(wr_s[1] >> i);", "seen[i] = wr_s[1][i];")], "rx", "phases"),
    ("rx: overflow reported one word late", RX, [("32'(left) >= DEPTH-1;", "32'(left) >= DEPTH;")], "rx", "wander"),
    ("rx: framing error reported with the wrong flit", RX, [("open && mem_err[rd[FIFO_LG-1:0]];", "open && mem_err[rd[FIFO_LG-1:0] - 1'b1];")], "rx", "framing"),
    ("rx: framing errors reported while no flit comes", RX, [("o_err   <= pop && open && mem_err", "o_err   <= open && mem_err")], "data", "pauses"),
    ("align: lanes earlier than valid are not found", AL, [("lo_sh  <= v_sh - SH_W'(SKEW);", "lo_sh  <= v_sh;")], "rx", "every_offset"),
    ("align: a lane is given up for one bad burst", AL, [("lock <= lock & ~(miss & bad);", "lock <= lock & ~bad;"), ("lock & ~(miss & bad) & lane_ok;", "lock & ~bad & lane_ok;")], "rx", "noise"),
    ("align: valid lane taken although its words are malformed", AL, [("32'(got) == BURST && !i_mal", "32'(got) == BURST")], "rx", "every_offset"),
    ("top: verdict on a moved lane taken from its old pin", TOP, [("rx_ok[REDS + l];", "rx_ok[1 + REDS + l];")], "train", "front_end_reports"),
    ("ltsm: first bad lane overwritten by the second", LT, [("if (o_map[{pos[5], 1'b0}] == SPARE) ", "if (1'b1) ")], "train", "random_lanes"),
    ("ltsm: broken spare lane not noticed", LT, [("if (tx_dn[h*HALF]        && !m_data[h*HALF])        spare_bad = 1'b1;", "")], "train", "beyond_repair"),
    ("ltsm: one training too many", LT, [("(TRIES - 1)", "(TRIES)")], "train", "beyond_repair"),
    ("ltsm: barrier answered before this die is there", LT, [("((asked && barrier && pend == msg) || pend == prev)", "1'b1")], "train", "adapter_waits"),
    ("ltsm: flits start before the partner takes them", LT, [("32'(tmr) != T_OPEN && opened", "32'(tmr) != T_OPEN")], "train", "adapter_waits"),
    ("ltsm: lost messages are not repeated", LT, [("(!asked || retry || (step", "(!asked || (step")], "train", "sideband_errors"),
    ("ltsm: retrain does not wait until the adapter has stopped", LT, [("S_STALL:  if (lp_stallack) next = S_RTREQ;", "S_STALL:  next = S_RTREQ;")], "train", "retrain"),
    ("ltsm: partner's wish for a retrain not heard", LT, [("|| i_full || (pend_v && pend == M_RDI_RETRAIN);", "|| i_full;")], "train", "retrain"),
    ("ltsm: repair forgotten by a retrain", LT, [("end else if (step == S_RESET) begin\n            dead ", "end else if (step inside {S_RESET, S_PHYRT}) begin\n            dead ")], "train", "retrain"),
    ("ltsm: partner's link error not heard", LT, [("|| (m_valid && m_msg == M_RDI_LINKERROR) || step == S_DEAD)", "|| step == S_DEAD)")], "train", "link_error"),
    ("ltsm: overflow of the FIFO ignored", LT, [("|| errs[3] || i_full ||", "|| errs[3] ||")], "data", "too_much_drift"),
    ("ltsm: malformed words never forgiven", LT, [("&forget && errs != '0", "1'b0")], "data", "valid_disturbed"),
    ("sideband tx: parity of the adapter's data missing", ST, [("src == PHY ? q_dp : m_dp[rd[SLOT_LG-1:0]];", "src == PHY && q_dp;")], "sb", "send"),
    ("sideband tx: adapter goes before the PHY", ST, [("clock ? CLOCK : q_valid ? PHY : wr != rd + (SLOT_LG+1)'(src == ADAPTER) ? ADAPTER : NONE;", "clock ? CLOCK : wr != rd + (SLOT_LG+1)'(src == ADAPTER) ? ADAPTER : q_valid ? PHY : NONE;")], "sb", "send"),
    ("sideband tx: silence one bit too short", ST, [("SB_W + SB_GAP - 1;", "SB_W + SB_GAP - 2;")], "sb", "send"),
    ("sideband rx: broken data accepted", SR, [("hdr_ok && ^sh == hdr.dp", "hdr_ok")], "sb", "receive"),
    ("sideband rx: credits of the adapter ignored", SR, [("if (wait_c && crd != '0 && !rx_en) begin", "if (wait_c && !rx_en) begin")], "sb", "no_credit"),
    ("sideband rx: out of step for ever after a lost bit", SR, [("end else if (32'(idle) == QUIET) n <= '0;", "end else if (32'(idle) == QUIET) n <= n;")], "sb", "back_in_step"),
]


def build_and_run(kind, tests):
    """Names of the failed test functions and the first message of the bench or an assertion."""
    p = subprocess.run([sys.executable, str(WORK / "src/tb/ucie/phy/run.py"), kind], cwd=WORK, capture_output=True, text=True, timeout=3600,
                       env={"SIM_OPT": "-O1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "RESULTS": str(WORK / "results"), "TESTCASE": tests})
    out = p.stdout + p.stderr
    end = re.search(r"^ucie_phy_\w+: \d+ test functions, (\d+) tests, failed: (.*)$", out, re.M)
    if not end or not re.search(r"cocotb.*(Running tests|running)", out):
        sys.exit("no simulation took place:\n" + out[-3000:])
    failed = [] if end[2] == "none" else end[2].split(", ")
    why = re.findall(r"Assertion failed in [^\n]*|[A-Z]\w*Error[:(][^\n]*", out)
    return failed, re.sub(r"\s+", " ", why[0])[:160] if why else ""


def copy(file=None, changes=(), folder=None):
    """Fresh sources, one of them with the bug, and the build of the unchanged design to start from."""
    if file:
        shutil.rmtree(WORK / "build" / folder, ignore_errors=True)
        shutil.copytree(WORK / "good" / folder, WORK / "build" / folder)
    for sub in ("rtl/ucie", "tb/ucie"):
        shutil.rmtree(WORK / "src" / sub, ignore_errors=True)
        shutil.copytree(ROOT / sub, WORK / "src" / sub, ignore=shutil.ignore_patterns("__pycache__", "adapter"))
    if file:
        src = WORK / "src" / file
        text = src.read_text()
        for good, bad in changes:
            text = text.replace(good, bad)
        src.write_text(text)


def main():
    only = os.environ.get("ONLY", "")
    bugs = [b for b in BUGS if re.search(only, b[0])]
    for name, file, changes, kind, tests in bugs:
        for good, _ in changes:
            assert (ROOT / file).read_text().count(good) == 1, f"{name}: the text to change is not there exactly once: {good}"
    WORK.mkdir(parents=True, exist_ok=True)
    copy()
    for kind in dict.fromkeys(b[3] for b in bugs):
        failed, why = build_and_run(kind, ",".join(sorted({b[4] for b in bugs if b[3] == kind})))
        if failed:
            sys.exit(f"the unchanged design fails {failed}: {why}")
        shutil.rmtree(WORK / "good" / FOLDER[kind], ignore_errors=True)
        shutil.copytree(WORK / "build" / FOLDER[kind], WORK / "good" / FOLDER[kind])
    print("the unchanged design passes all tests used here", flush=True)
    record = RESULTS / "ucie_phy_mutants.json"
    rows = json.loads(record.read_text())["bugs"] if only and record.exists() else {}
    missed = 0
    for name, file, changes, kind, tests in bugs:
        copy(file, changes, FOLDER[kind])
        failed, why = build_and_run(kind, tests)
        missed += not failed
        rows[name] = {"file": file, "test": f"{kind}: {tests}", "caught": bool(failed), "by": why}
        print(f"{'caught' if failed else 'MISSED'}  {name}: {tests}: {why}", flush=True)
        record.write_text(json.dumps({"command": "python tb/ucie/phy/mutate.py", "planted": len(rows),
                                      "caught": sum(r["caught"] for r in rows.values()), "bugs": rows}, indent=1) + "\n")
    print(f"{len(bugs)} bugs planted, {len(bugs) - missed} caught")
    return missed


sys.exit(main())
