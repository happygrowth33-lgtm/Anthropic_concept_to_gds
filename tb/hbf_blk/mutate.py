#!/usr/bin/env python3
"""Plant bugs in a copy of the block management, one at a time; the tests of run.py must catch every one.

  python tb/hbf_blk/mutate.py         all of them: hbf_blk with 16 planes, hbf_cmd with 32 planes and without registers on the wires
  ONLY=<regular expression>           bugs with matching names; KEEP=1 with the copies that are already built

The copies are built once with all bugs in them. A plusarg, +bug=<number>, switches one of them on; with none they
must pass all tests, which is run first. A run ends with the first test that fails; the test that has caught the bug
the last time goes first, and only if it passes now, all of them are run.
A complete run is kept in results/hbf_blk_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import BLK, CMD

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_blk")) / "mutants"
SWITCH = """
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
ENG, LOOK, RDC, BUS = "hbf_blk_eng.sv", "hbf_blk_look.sv", "hbf_blk_rdc.sv", "hbf_cmd.sv"
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead
    # look-ups
    ("KEEP: page `next` from the new block", LOOK, "mp_e.keep && «NEXT_W'(pg2) >= mp_e.next»", "NEXT_W'(pg2) > mp_e.next"),
    ("entry looked up while it is written", LOOK, "assign mp_hit    = «map_we && map_wa == mp_block[c]»;", "1'b0"),
    ("flags read while they are written", LOOK, "assign lk_hit = «map_we && map_wa == lk_block[B_W-1:0]»;", "1'b0"),
    ("block outside the capacity not refused", LOOK, "assign lk_retired = lk_f[2] || «lk_out»;", "1'b0"),
    ("lost page left out, although there is a place for it", LOOK, ".i_valid(«ue_v»), .i_ready(), .i_data({ue_pg, ue_b})", "ue_v && !uq_valid[c]"),
    # read counters
    ("read counter starts again at 0 at its end", RDC, "(&cnt ? «{cnt[RDC_W-1:6], 6'd0}» : cnt + 1'b1)", "RDC_W'(0)"),
    ("read counter stands still at its end", RDC, "assign rdc_wd = w_v ? («&cnt ? {cnt[RDC_W-1:6], 6'd0} : cnt + 1'b1») : x_wdata;", "&cnt ? cnt : cnt + 1'b1"),
    ("second read of a block uses the old count", RDC, "&& «!(r_v && r_a == h_a)» &&", "1'b1"),
    ("limit reported once only", RDC, "|| («cnt > cfg_rd_limit && cnt[5:0] == '0»)", "1'b0"),
    ("limit reported one read too late", RDC, "(«cnt == cfg_rd_limit» ||", "cnt == cfg_rd_limit + 1"),
    ("counter RAM taken away from a read", RDC, "assign x_gnt = x_req && «!r_v && !w_v»;", "1'b1"),
    # choice of a block, release
    ("the most worn free block is taken", ENG, "|| «d.pec < best.pec»)", "d.pec > best.pec"),
    ("block taken that a job is erasing", ENG, "&& «!(j.er_v && j.er_phys == d2_n)» &&", "1'b1"),
    ("weak block goes back into use", ENG, "rel.state = x.state == PB_BAD || «leaky(x, lim)» ?", "1'b0"),
    ("blank block released as one with data", ENG, "rel(r[1] ? a : o, «!r[1] || !m.blank», cfg_lost_limit)", "1'b1"),
    ("bad block goes back into use", ENG, "rel.state = «x.state == PB_BAD» ||", "1'b0"),
    ("old block not released after the last page", ENG, "r_nx    = «2'b01»;\n                            nx      = REL;", "2'b00"),
    ("KEEP given up without an event", ENG, "evp      = «hold»;\n                        evd      = ev(EV_SPARE, 4'd1", "1'b0"),
    ("healthy block retired while others hold two", ENG, "if («j.spare < 0» && !fly_a)", "1'b1"),
    ("blocks in place although KEEP is on", ENG, "assign stay  = cfg_wls == 2'b10 && «!hold»;", "1'b1"),
    ("wear of the own block not counted", ENG, "pd.pec   = «plus1(pd.pec)»;\n                s_pec    = pd.pec;\n                wph", "pd.pec"),
    # reports of the write path
    ("read counter not reset by a rewrite", ENG, "nx = «wop == WB_DONE && p0» ? CLR", "1'b0"),
    ("second rewrite forgets the old contents", ENG, "md.old  = «m.keep ? m.old : m.phys»;", "m.phys"),
    ("failed block with data counts as empty", ENG, "pd = bad(x, «opening || m.blank»);", "1'b1"),
    ("failure of a new block: number of page 0 stays occupied", ENG, "if (opening) begin\n                                jw      = 1'b1;\n                                jd.op_v = «1'b0»;\n                            end\n                            if (x.state", "1'b1"),
    ("page behind a page 0 that was refused is taken", ENG, "// one page 0 per plane at a time\n                                mw        = «1'b1»;", "1'b0"),
    ("page behind a page 0 without a free block is taken", ENG, "md.failed = «1'b1»;\n                    ws        = 4'h4;", "m.failed"),
    ("page after a failure is taken", ENG, "if («m.failed»)                            {ws, wi} = {4'h6, 3'd2};", "1'b0"),
    # reads
    ("lost page booked on the wrong block", ENG, "assign u_old   = m.keep && «NEXT_W'(pg) >= m.next»;", "1'b1"),
    ("the same lost page counts every time", ENG, "pd.state == PB_USED && «!u_same»;", "1'b1"),
    ("one lost page of a block is all that counts", ENG, "(u_old ? lu_o : lu_a) && «j.lu_page == pg»;", "1'b1"),
    ("lost pages of other blocks taken for the last one", ENG, "assign u_same  = «(u_old ? lu_o : lu_a)» &&", "1'b1"),
    ("lost page of new contents taken for the last one", ENG, "if (pw && «j.lu_phys == pn») begin", "1'b0"),
    ("last lost page still known after a clear", ENG, "jw      = «lu_a || lu_o»;", "1'b0"),
    ("lost page of a block that was read too often counts", ENG, "pw      = !m.blank && «!m.over» &&", "1'b1"),
    ("too many reads of a block that has moved on", ENG, "!m.over && («o_phys == m.phys» ||", "1'b1"),
    # jobs
    ("swap: old block of a rewrite lost", ENG, "r_nx     = «{1'b0, m.keep && !m.retired}»;", "2'b00"),
    ("swap does not wait for a program", ENG, "K_SWAP: nx = «m.busy || m2.busy» ? IDLE", "1'b0"),
    ("swap: second block not reported to the write path", ENG, "if («ib_new && second»)  ib2_v    <= 1'b1;", "1'b0"),
    ("end of rewrites does not wait for a program", ENG,
     "if (m.retired || !m.keep) sj_step = 1'b1;\n                    else if («!m.busy»)         nx = F1;", "1'b1"),
    ("Secure Erase does not wait for a program", ENG, "if (m.retired)    ej_step = 1'b1;\n                    else if («!m.busy») nx = F1;", "1'b1"),
    ("Secure Erase leaves bad blocks with data", ENG, "d.stale && («d.state != PB_BAD || d.pec != '0»);", "d.state != PB_BAD"),
    ("Secure Erase touches blocks that are bad from the factory", ENG, "d.stale && (d.state != PB_BAD || «d.pec != '0»);", "1'b1"),
    ("Secure Erase erases a block whose own page 0 is on its way", ENG, "pd.stale = «1'b0»;\n                pd.state = PB_USED;", "pick inside {IP_A, IP_O}"),
    ("Secure Erase erases the new block of a page 0", ENG, "pd.stale = «1'b0»;\n                pd.state = PB_USED;", "!(pick inside {IP_A, IP_O})"),
    ("Secure Erase erases empty blocks again", ENG, "pd.stale = «1'b0»;                                // empty", "1'b1"),
    ("release looks at KEEP once more", ENG, "pw = «r != '0 && exists(pn)»;", "r != '0 && exists(pn) && !(cfg_keep && kind == K_WB && wop == WB_DONE && p0 && r[0])"),
    ("a write into the tables goes on during a reset", ENG, "wk_seen, walk_done, tab_dirty} <= «'0»;",
     "{map_we, pst_we, plr_we, {$bits(turn) + 5{1'b0}}}"),
    ("weak old block of a rewrite is not given up", ENG, "if (st == NON1 ? wk_a : «wk_o») begin", "1'b0"),
    ("bad block counted twice when it fails again", ENG, "if («x.state != PB_BAD») begin\n                                s_dec    = 1'b1;\n                                s_pec    = x.pec;\n                                jw ",
     "1'b1"),
    ("contents of a given-up block forgotten", ENG, "pd    = st == NON1 ? «bad(a, a.stale)» :", "bad(a, 1'b0)"),
    ("Secure Erase of no zone looks for blocks", ENG, "if (!ej_v || ej_mark || «ej_bad» ||", "1'b0"),
    ("Secure Erase does not hear ad_stop", ENG, "(ej_cut || «ad_stop»);", "1'b0"),
    ("Secure Erase looks at the first blocks of a plane only", ENG, "if («hit_v || s_end == PB_W'(NX)») want[p] <= 1'b0;", "1'b1"),
    ("clear forgets the old block", ENG, "if («m.keep») nx = ACT2;", "1'b0"),
    # walk
    ("walk: two entries with one block", ENG, "assign lost_p = !exists(m.phys) || «refd[m.phys]»;", "1'b0"),
    ("walk: page under way forgotten", ENG, "(m.failed || «m.busy» || lost_p);", "1'b0"),
    ("walk: block that nobody names stays in use", ENG, "«refd[d2_n]» ? PB_USED", "1'b1"),
    ("walk: old block of a rewrite set free", ENG, "refd[m.old]  <= «1'b1»;", "1'b0"),
    # answers to the registers, events, numbers
    ("bitmap: blocks outside the capacity look good", ENG, "bm_data <= {«bm_out» || map_rd.retired,", "1'b0"),
    ("event lost when the log is slow", ENG, "assign ev_room = «evc <= 3'd2»;", "1'b1"),
    ("retired block not saved", ENG, "tab_dirty <= s_dec || «s_ret»;", "1'b0"),
    ("fewest spare blocks: the last plane counts, not the poorest", ENG, "if (h_v && «h_new < st_spare_min»)", "1'b1"),
    ("idle with a question under way", ENG, "!own && «!wq_v» && !sj_v && !ej_v && !ib_valid", "1'b1"),
    # command bus
    ("read leaves before its look-up", BUS, ".i_valid(«v[MR_LAT]»), .i_ready(p_rdy)", "v[MR_LAT-1]"),
    ("more reads than places", BUS, "assign rc_ready[c] = «!held[Q_LG]» && !own;", "1'b1"),
    ("sense not reported while a report waits", BUS, "assign r_ok    = q_v && («ev_free» ||", "1'b1"),
    ("programs wait for ever", BUS, "(!r_ok || «passed == W_W'(W_WAIT)»);", "1'b0"),
    ("reads wait for programs", BUS, "w_v && («!r_ok» || passed", "1'b1"),
    ("plane looks idle right after its command", BUS, "assign np_idle_o = np_idle & «~guard»;", "'1"),
    ("reset of the core dies leaves planes marked", BUS, "if («nc_valid[c] && nc_op[c] == OP_RESET»)", "1'b0"),
    ("beat of hbf_boot overwritten", BUS, "assign bi_ready[c] = «!wi_go»;", "1'b1"),
    ("command of hbf_boot overwritten", BUS, "bc_ready[c] = w_rdy && «!wc_go»;", "1'b1"),
    ("write path let in while own = 1", BUS, "wc_ready[c] = w_rdy && «!own»;", "1'b1"),
    ("idle with a report under way", BUS, "!nc_valid[c] && «!ev_valid[c]» &&", "1'b1"),
]
KINDS = {"blk": (["blk", "PL_LG=4"], [f for f in BLK if f.startswith("rtl/")]),
         "cmd": (["cmd", "PL_LG=5", "STAGES=0"], [f for f in CMD if f.startswith("rtl/")])}


def kind(file):
    return "cmd" if file == BUS else "blk"


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "tb").mkdir(parents=True)
    (WORK / "rtl/hbf").mkdir(parents=True)
    for f in sorted({f for _, files in KINDS.values() for f in files}):
        shutil.copy(ROOT / f, WORK / f)
    for d in ("hbf_blk", "hbf_boot"):
        shutil.copytree(ROOT / "tb" / d, WORK / "tb" / d, ignore=shutil.ignore_patterns("__pycache__"))
    with open(WORK / "rtl/hbf/hbf_pkg.sv", "a") as f:
        f.write(SWITCH)
    edits = {}
    for k, (name, file, where, bad) in enumerate(BUGS, 1):
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, []).append((at, at + len(good), f"(hbf_bug::n == {k} ? ({bad}) : ({good}))"))
    for file, es in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        es.sort()
        for a, b in zip(es, es[1:]):                        # one inside the other: the inner one wins its place
            assert a[1] <= b[0] or (a[0] <= b[0] and b[1] <= a[1]), f"{file}: bugs on top of each other"
        done = []
        for a, b, new in reversed(es):
            inner = [(x, y, t) for x, y, t in done if a <= x and y <= b]
            for x, y, t in sorted(inner, reverse=True):
                new = new[:len(new) - 2 - (b - x)] + t + new[len(new) - 2 - (b - y):]
                done.remove((x, y, t))
            done.append((a, b, new))
        for a, b, new in sorted(done, reverse=True):
            text = text[:a] + new + text[b:]
        (WORK / "rtl/hbf" / file).write_text(text)


def run(what, **env):
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_blk/run.py"), *KINDS[what][0]], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), **env}, timeout=900)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_\w+\.(\w+) failed", out)[:1]
    why = re.findall(r"model\.Wrong: (?:cycle \d+: )?([^;:<{\[(\n]*)", out)[:1]
    fired = sorted(set(re.findall(r"Assertion failed in \S*?(\w+): ", " ".join(x for x in out.splitlines() if "%Error" in x))))
    return failed + [w.strip()[:90] for w in why] + fired


def main():
    file_kept = ROOT / "results/hbf_blk_bugs.json"
    last = {n: x["caught_by"][:1] for n, x in json.loads(file_kept.read_text())["bugs"].items()} if file_kept.exists() else {}
    todo = [(k, *b[:2]) for k, b in enumerate(BUGS, 1) if re.search(os.environ.get("ONLY", ""), b[0])]
    if not os.environ.get("KEEP"):
        plant()
    for what in sorted({kind(f) for _, _, f in todo}):
        if not os.environ.get("KEEP"):
            rc, out = run(what, BUILD_ONLY="1", KEEP="")
            assert rc == 0, out[-3000:]
        rc, out = run(what, KEEP="1", PLUS="+bug=0")
        assert rc == 0 and not verdict(out) and "FAIL=0" in out, f"the copy of {what} fails without a bug: " + out[-3000:]
        print(f"copy of {what} without a bug: all tests pass", flush=True)
    missed, found = [], {}
    for k, name, file in todo:
        why, tests = [], last.get(name, [])
        for case in [{"CASE": f"[.]{t}$"} for t in tests if t.isidentifier()] + [{}]:
            try:
                why = why or verdict(run(kind(file), KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1", **case)[1])
            except subprocess.TimeoutExpired:
                why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        found[name] = {"file": file, "caught_by": why}
        if not why:
            missed.append(name)
    print(f"{len(todo) - len(missed)} of {len(todo)} bugs caught")
    if len(todo) == len(BUGS):
        rows = ",\n".join(f"  {json.dumps(n)}: {json.dumps(x)}" for n, x in found.items())
        file_kept.write_text(
            f'{{\n "command": "python tb/hbf_blk/mutate.py",\n "planted": {len(todo)},\n "caught": {len(todo) - len(missed)},\n'
            f' "bugs": {{\n{rows}\n }}\n}}\n')
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
