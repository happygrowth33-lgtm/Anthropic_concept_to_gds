#!/usr/bin/env python3
"""Plant bugs where the blocks of a channel meet, one at a time; the tests of run.py must catch every one.

  python tb/hbf_top/mutate.py         all of them, 16 planes, blocks of 16 pages
  KEEP=1                              go on where the last run ended: only what has no result yet for the files of today
  ONLY=<regular expression>           bugs with matching names, once more
  LOCK=<file>                         every run waits until it has this file for itself (flock); waiting is not running

The copy is built once with all bugs in it. A plusarg, +bug=<number>, switches one of them on; with none the copy must pass
every test that is used here, which is run first. Of every bug only the tests named with it are run, until one of them fails.
Every result is kept at once in results/hbf_top_bugs.json, together with the sum of the files that it was made from.
"""
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import digest, scripts, sources

ROOT = Path(__file__).resolve().parents[2]
RES  = ROOT / "results/hbf_top_bugs.json"
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_top")) / "mutants"
SIZE = ["PL_LG=4", "BLK_LG=4", "LB_W=2", "STAGES=4"]
SWITCH = """
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
CH, PINS, PORT = "hbf_channel.sv", "hbf_pins.sv", "hbf_rd_port.sv"
LATE = """    // for a planted bug: answers of the look-up one cycle late
    logic lk_retired_q, lk_over_q, lk_blank_q;
    always_ff @(posedge clk) {lk_retired_q, lk_over_q, lk_blank_q} <= {lk_retired, lk_over, lk_blank};
"""
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead (a tuple if there are several parts), tests
    # reads and block management
    ("answer of the look-up one cycle late: blank", CH, ".lk_over, «.lk_blank», .ev_sense(), .ev_block(),", "lk_blank_q", "first_start|read_codes"),
    ("answer of the look-up one cycle late: too many reads", CH, "«.lk_over», .lk_blank, .ev_sense(), .ev_block(),", "lk_over_q", "read_codes"),
    ("lost page told of the other half", CH, ".ue_valid, «.ue_page», .ue_retire,\n        .mp_valid", "{ue_page[0], ue_page[1]}", "lost_pages"),
    ("reads counted for the block of the other half", CH, ".ev_valid, .ev_ready, «.ev_block», .ev_phys,\n        .wb_valid",
     "{ev_block[0], ev_block[1]}", "read_codes"),
    ("physical block of the other half", CH, ".mp_valid, .mp_block, .mp_page, «.mr_phys», .ev_valid, .ev_ready, .ev_block, .ev_phys,\n        .nc_valid",
     "{mr_phys[0], mr_phys[1]}", "stop_and_start|failures"),
    ("limit of reads not connected", CH, "«.cfg_rd_limit», .cfg_lost_limit,\n        .lk_valid", "'1", "read_codes"),
    ("host not told that the power may go", CH, ".st_start, .st_copy, «.st_safe», .irq", "1'b0", "stop_and_start"),
    ("limit of lost pages not connected", CH, "«.cfg_lost_limit»,\n        .lk_valid", "'0", "weak_blocks|lost_pages"),
    ("zones exchanged under reads that wait", "hbf_csr_job.sv", "rd_hold && «rd_none && rd_idle» ? calm", "1'b1", "zones_under_reads"),
    ("address inside a beat read as the one below", PORT, "|| s0_end[BEAT_W] || «s0_odd»;", "1'b0", "read_codes"),
    ("settings of the reads change under them", "hbf_csr.sv", "else if («fl_idle && rd_idle») {cfg_retry_host", "1'b1", "settings_beside_reads"),
    ("time of TMR1 does not reach the reads", CH, ".cfg_cecc_thr, «.cfg_batch_wait», .cfg_thr_gap(thr_gap),", "16'd0", "batch_wait"),
    ("batch bit lost on the way to the reads", CH, ".ar_user(«f_ar_user»)", "f_ar_user & ~36'h020100804", "batch_wait"),
    # reads and writes
    ("page of a new write stays in the read buffers", CH, "«.inv_valid», .inv_page, .inv_block, .wr_busy, .rd_pend,", "1'b0", "refresh|write_codes"),
    ("only page 0 leaves the read buffers, not its block", CH, ".inv_page, «.inv_block», .wr_busy, .rd_pend,", "1'b0", "refresh|admin_beside_reads"),
    ("reads do not see that a plane is taken", CH, "«.wr_busy», .rd_pend,", "'0", "refresh|failures"),
    ("write path does not wait for the reads of a plane", CH, ".wr_busy, «.rd_lat», .rd_pend,\n        .wb_valid", "'0", "refresh|failures"),
    ("write path does not know that reads wait", CH, ".wr_busy, .rd_lat, «.rd_pend»,\n        .wb_valid", "'0", "read_among_rewrites"),
    ("read that meets a write goes to the array", CH, "«.pw_hit», .pw_part, .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data,\n        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_pend,",
     "1'b0", "refresh|unfinished"),
    ("pieces of a write for the wrong buffer", CH, ".fw_valid, .fw_ready, «.fw_tag», .fw_pair, .fw_there, .fw_data,\n        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_pend,",
     "{fw_tag[PL_LG:1], !fw_tag[0]}", "refresh|unfinished"),
    ("the two beats of a pair of a write exchanged", CH, ".fw_pair, .fw_there, «.fw_data»,\n        .inv_valid, .inv_page, .inv_block, .wr_busy, .rd_pend,",
     "{fw_data[0], fw_data[1]}", "refresh|unfinished"),
    # core dies
    ("result of a program from the plane beside it", CH, ".np_idle(np_idle_o), «.np_fail(l_np_fail)», .we_valid", "{l_np_fail[NP-2:0], l_np_fail[NP-1]}", "failures"),
    ("write path looks at the pins themselves", CH, "«.np_idle(np_idle_o)», .np_fail(l_np_fail), .we_valid", "l_np_idle", "first_start|weights"),
    ("result of a program one cycle later than its end", PINS, "assign {l_np_data, l_np_idle, l_np_fail, l_nr_ready} = «st[STAGES]»;",
     "{st[STAGES][3*NP+1 -: NP], st[STAGES-1][2*NP+1 -: NP], st[STAGES][NP+1:0]}", "failures"),
    ("two code words exchanged on the way back", CH, ".nq_valid(l_nq_valid & {2{!own}}), «.nq_data(l_nq_data)»);",
     "{l_nq_data[1][CW_W-1:0], l_nq_data[1][2*CW_W-1:CW_W], l_nq_data[0]}", "first_start"),
    ("scrambler of the reads: two bits of the page exchanged", "hbf_rd_fill.sv", "u_scr (.pg(«10'(dp.row[BLK_LG-1:0])»)", "10'({dp.row[BLK_LG-1:2], dp.row[0], dp.row[1]})",
     "first_start"),
    ("beats of a bad page keep their own status", PORT, "else if («bd_dead» && bd_lvl < cfg_max_lvl) begin", "bd_dead && bd_st == W_UECC", "wrong_level"),
    ("pages of the start counted by the read path", CH, "«.nq_valid(l_nq_valid & {2{!own}})», .nq_data(l_nq_data));", "l_nq_valid", "first_start"),
    # start, stop, reset
    ("every start taken for one after a loss of power", CH, "u_boot (\n        .clk, .rst_n, «.cold», .tables_ok", "1'b1", "warm_resets"),
    ("no start taken for one after a loss of power", CH, "u_boot (\n        .clk, .rst_n, «.cold», .tables_ok", "1'b0", "first_start"),
    ("LOCKOUT forgotten with a reset before the first start is over", CH, "u_csr (\n        .clk, .rst_n, «.cold(first)», .flushing", "cold",
     "reset_before_ready"),
    ("alarm that was seen forgotten with the next reset", CH, "u_therm (\n        .clk, .rst_n, «.cold(first)», .armed", "cold",
     "reset_before_ready"),
    ("log forgotten with a reset before the first start is over", CH, "u_log (\n        .clk, .rst_n, «.cold(first)», .pe_valid", "cold",
     "reset_before_ready"),
    ("stop does not wait for the writes", CH, "quiet <= fl_idle && rd_idle && «wr_idle && blk_idle && cmd_idle»;", "1'b1", "stop_and_start"),
    ("stop does not reach the write path", CH, "«.stop(!en || stop_req)»", "1'b0", "stop_and_start"),
    ("loss of the link does not reach the write path", CH, "«.flush(flushing)»", "1'b0", "link_lost"),
    ("blocks that went bad are not saved", CH, ".fatal, «.tab_dirty», .st_start, .st_copy, .st_safe,\n        .cfg_max_lvl", "1'b0", "no_spares_left"),
    ("saving takes a plane without asking the writes", CH, ".lp_req, .lp_plane, «.lp_gnt», .be_valid", "lp_req", "no_spares_left|failures"),
    ("read port shuts its door before a channel that wants to stop", PORT, """assign ar_ready = s0_rdy && «up»;

    hbf_fifo #(.W(ID_W + 1 + ADDR_W-6 + 8 + USER_W), .LG(1)) u_s0 (
        .clk, .rst_n, .i_valid(ar_valid && «up»)""", ("up && !(refuse && wait_n == '0 && !one_in)",) * 2, "refused_then_shutdown"),
    # settings, heat, log
    ("KEEP does not reach the block management", CH, ".idle(blk_idle), .cfg_wls, «.cfg_keep», .cfg_rd_limit", "1'b0", "refresh"),
    ("severe heat does not reach the write path", CH, "«.cfg_severe(severe)»", "1'b0", "heat"),
    ("light throttling does not reach the reads", CH, "«.cfg_thr_gap(thr_gap)»", "'0", "heat"),
    ("light throttling does not reach the write path", CH, "«.cfg_max_prog(thr_max_prog)», .cfg_max_erase, .cfg_severe", "cfg_max_prog", "heat"),
    ("log reads the word beside", CH, "«.raddr(lm_raddr)»", "lm_raddr ^ 8'd1", "lost_pages"),
    ("failed program lost when the log is busy", CH, ".we_valid, «.we_ready», .we_event, .st_units", "1'b1", "all_fail"),
]


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    for d in ("rtl/hbf", "rtl/hbf_ecc", "tb/hbf_top"):
        shutil.copytree(ROOT / d, WORK / d, ignore=shutil.ignore_patterns("__pycache__"))
    (WORK / "tb/hbf_boot").mkdir(parents=True)
    (WORK / "results").mkdir()
    shutil.copy(ROOT / "tb/hbf_boot/nand_full.sv", WORK / "tb/hbf_boot")
    with open(WORK / "rtl/hbf/hbf_pkg.sv", "a") as f:
        f.write(SWITCH)
    edits = {}
    for k, (name, file, where, bad, _) in enumerate(BUGS, 1):
        parts = re.split("[«»]", where)                     # as it is, to be broken, as it is, ...
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count("".join(parts)) == 1, f"{name}: pattern found {text.count(''.join(parts))} times"
        for i, new in zip(range(1, len(parts), 2), bad if isinstance(bad, tuple) else (bad,), strict=True):
            a = text.index("".join(parts)) + sum(map(len, parts[:i]))
            edits.setdefault(file, {}).setdefault((a, a + len(parts[i])), []).append((k, parts[i], new))
    for file, es in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        spans = sorted(es)
        assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), f"{file}: bugs on top of each other"
        for a, b in reversed(spans):
            good = es[a, b][0][1]
            port = re.fullmatch(r"\.(\w+)(?:\((.*)\))?", good, re.S)    # a connection: .name or .name(expression)
            value = f"({port[2] or port[1]})" if port else f"({good})"
            for k, _, bad in es[a, b]:
                value = f"(hbf_bug::n == {k} ? ({bad}) : {value})"
            text = text[:a] + (f".{port[1]}({value})" if port else value) + text[b:]
        if file == CH:
            text = text.replace("    // ------------------------------------------------------------ host side\n", LATE + "\n    // host side\n", 1)
        (WORK / "rtl/hbf" / file).write_text(text)


def simulate(**env):
    with open(os.environ.get("LOCK", WORK / "lock"), "w") as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)        # the time limit counts from here
        p = subprocess.run([sys.executable, str(WORK / "tb/hbf_top/run.py"), "top", *SIZE], cwd=WORK, capture_output=True, text=True,
                           env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_top\.(\w+) failed", out)[:1] or [x.strip() for x in out.splitlines() if "FAIL=" in x and "FAIL=0" not in x]
    fired = sorted(set(re.findall(r"(?:%Error[^\n]*?|Assertion failed[^\n]*?)\b(a_\w+|nand_full: [^\n]{0,80})", out)))
    return failed + fired[:2]


def keep(state):
    """What is known so far, bugs in the order of the list."""
    rows = ",\n".join(f"  {json.dumps(b[0])}: {json.dumps(state['bugs'][b[0]])}" for b in BUGS if b[0] in state["bugs"])
    state |= {"planted": len(BUGS), "run": sum(b[0] in state["bugs"] for b in BUGS), "caught": sum(bool(x["caught_by"]) for x in state["bugs"].values())}
    head = ",\n".join(f" {json.dumps(k)}: {json.dumps(state[k])}" for k in ("command", "sources", "planted", "run", "caught", "pass_without_a_bug"))
    RES.write_text(f'{{\n{head},\n "bugs": {{\n{rows}\n }}\n}}\n')


def main():
    again, only = os.environ.get("KEEP"), os.environ.get("ONLY")
    stamp, made_from = digest(sources() + scripts("test_hbf_top")), WORK / "made_from"
    state = json.loads(RES.read_text()) if RES.exists() and (again or only) else {}
    if state.get("sources") != stamp:
        state = {"command": "python tb/hbf_top/mutate.py", "sources": stamp, "pass_without_a_bug": [], "bugs": {}}
    if not (again or only) or not made_from.exists() or made_from.read_text() != stamp:
        plant()
        rc, out = simulate(BUILD_ONLY="1", KEEP="")
        assert rc == 0, out[-3000:]
        made_from.write_text(stamp)
    todo = [(k, *b) for k, b in enumerate(BUGS, 1) if (re.search(only, b[0]) if only else b[0] not in state["bugs"])]
    for test in sorted({t for b in todo for t in b[5].split("|")} - set(state["pass_without_a_bug"])):
        rc, out = simulate(KEEP="1", PLUS="+bug=0", CASE=f"{test}$")
        assert rc == 0 and not verdict(out) and "FAIL=0" in out, f"{test} fails without a bug: " + out[-3000:]
        state["pass_without_a_bug"].append(test)
        keep(state)
        print(f"passes without a bug: {test}", flush=True)
    for k, name, file, _, _, tests in todo:
        try:
            why = verdict(simulate(KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1", CASE=f"({tests})$")[1])
        except subprocess.TimeoutExpired:
            why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        state["bugs"][name] = {"file": file, "caught_by": why}
        keep(state)
    print(f"{state['caught']} of {state['planted']} bugs caught, {state['run']} run")
    sys.exit(state["caught"] < state["planted"])


if __name__ == "__main__":
    main()
