#!/usr/bin/env python3
"""Plant bugs where the blocks of a channel meet, one at a time; the tests of run.py must catch every one.

  python tb/hbf_top/mutate.py         all of them, 16 planes, blocks of 16 pages
  ONLY=<regular expression>           bugs with matching names; KEEP=1 with the copy that is already built

The copy is built once with all bugs in it. A plusarg, +bug=<number>, switches one of them on; with none the copy must pass
all tests that are used here, which is run first. Of every bug only the tests named with it are run, until one of them fails.
A complete run is kept in results/hbf_top_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
CH, PINS, FILL = "hbf_channel.sv", "hbf_pins.sv", "hbf_rd_fill.sv"
LATE = """    // for a planted bug: answers of the look-up one cycle late
    logic lk_retired_q, lk_over_q, lk_blank_q;
    always_ff @(posedge clk) {lk_retired_q, lk_over_q, lk_blank_q} <= {lk_retired, lk_over, lk_blank};
"""
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead, tests
    # reads and block management
    ("answer of the look-up one cycle late: blank", CH, ".lk_over, «.lk_blank», .ev_sense(), .ev_block(),", "lk_blank_q", "first_start|read_codes"),
    ("answer of the look-up one cycle late: too many reads", CH, "«.lk_over», .lk_blank, .ev_sense(), .ev_block(),", "lk_over_q", "read_codes"),
    ("lost page told of the other half", CH, ".ue_valid, «.ue_page», .ue_retire,\n        .mp_valid", "{ue_page[0], ue_page[1]}", "lost_pages"),
    ("reads counted for the block of the other half", CH, ".ev_valid, .ev_ready, «.ev_block», .ev_phys,\n        .wb_valid",
     "{ev_block[0], ev_block[1]}", "read_codes"),
    ("physical block of the other half", CH, ".mp_valid, .mp_block, .mp_page, «.mr_phys», .ev_valid, .ev_ready, .ev_block, .ev_phys,\n        .nc_valid",
     "{mr_phys[0], mr_phys[1]}", "stop_and_start|failures"),
    ("limit of reads not connected", CH, "«.cfg_rd_limit», .cfg_lost_limit,\n        .lk_valid", "'1", "read_codes"),
    ("limit of lost pages not connected", CH, "«.cfg_lost_limit»,\n        .lk_valid", "'0", "weak_blocks|lost_pages"),
    ("zones exchanged under reads that wait", "hbf_csr_job.sv", "rd_hold && «rd_none && rd_idle» ? calm", "1'b1", "zones_under_reads"),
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
    ("scrambler of the reads: two bits of the page exchanged", FILL, "u_scr (.pg(«10'(dp.row[BLK_LG-1:0])»)", "10'({dp.row[BLK_LG-1:2], dp.row[0], dp.row[1]})",
     "first_start"),
    ("words behind a failed one keep a good status", FILL, "dq_uecc[i] || «lost» ?", "1'b0", "wrong_level"),
    ("pages of the start counted by the read path", CH, "«.nq_valid(l_nq_valid & {2{!own}})», .nq_data(l_nq_data));", "l_nq_valid", "first_start"),
    # start, stop, reset
    ("every start taken for one after a loss of power", CH, "u_boot (\n        .clk, .rst_n, «.cold», .tables_ok", "1'b1", "warm_resets"),
    ("no start taken for one after a loss of power", CH, "u_boot (\n        .clk, .rst_n, «.cold», .tables_ok", "1'b0", "first_start"),
    ("stop does not wait for the writes", CH, "quiet <= fl_idle && rd_idle && «wr_idle && blk_idle && cmd_idle»;", "1'b1", "stop_and_start"),
    ("stop does not reach the write path", CH, "«.stop(!en || stop_req)»", "1'b0", "stop_and_start"),
    ("loss of the link does not reach the write path", CH, "«.flush(flushing)»", "1'b0", "link_lost"),
    ("blocks that went bad are not saved", CH, ".fatal, «.tab_dirty», .st_start, .st_copy, .cfg_max_lvl,\n        .tb_valid", "1'b0", "no_spares_left"),
    ("saving takes a plane without asking the writes", CH, ".lp_req, .lp_plane, «.lp_gnt», .be_valid", "lp_req", "no_spares_left|failures"),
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
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, {}).setdefault((at, at + len(good)), []).append((k, good, bad))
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


def run(**env):
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_top/run.py"), "top", *SIZE], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_top\.(\w+) failed", out)[:1] or [x.strip() for x in out.splitlines() if "FAIL=" in x and "FAIL=0" not in x]
    fired = sorted(set(re.findall(r"(?:%Error[^\n]*?|Assertion failed[^\n]*?)\b(a_\w+|nand_full: [^\n]{0,80})", out)))
    return failed + fired[:2]


def main():
    if not os.environ.get("KEEP"):
        plant()
        rc, out = run(BUILD_ONLY="1", KEEP="")
        assert rc == 0, out[-3000:]
    todo = [(k, b[0], b[4]) for k, b in enumerate(BUGS, 1) if re.search(os.environ.get("ONLY", ""), b[0])]
    used = "|".join(sorted({t for _, _, ts in todo for t in ts.split("|")}))
    rc, out = run(KEEP="1", PLUS="+bug=0", CASE=used)
    assert rc == 0 and not verdict(out) and "FAIL=0" in out, "the copy fails without a bug: " + out[-3000:]
    print("copy without a bug: all tests pass", flush=True)
    missed, found = [], {}
    for k, name, tests in todo:
        try:
            why = verdict(run(KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1", CASE=tests)[1])
        except subprocess.TimeoutExpired:
            why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        found[name] = {"file": BUGS[k-1][1], "caught_by": why}
        if not why:
            missed.append(name)
    print(f"{len(todo) - len(missed)} of {len(todo)} bugs caught")
    if len(todo) == len(BUGS):
        rows = ",\n".join(f"  {json.dumps(n)}: {json.dumps(x)}" for n, x in found.items())
        (ROOT / "results/hbf_top_bugs.json").write_text(
            f'{{\n "command": "python tb/hbf_top/mutate.py",\n "planted": {len(todo)},\n "caught": {len(todo) - len(missed)},\n'
            f' "bugs": {{\n{rows}\n }}\n}}\n')
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
