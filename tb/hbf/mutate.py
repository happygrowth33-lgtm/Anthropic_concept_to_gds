#!/usr/bin/env python3
"""Plant bugs in a copy of the read path, one at a time; the tests of run.py must catch every one.

  python tb/hbf/mutate.py             all of them, with the software decoder and 16 planes
  ONLY=<regular expression>           bugs with matching names; KEEP=1 with the copy that is already built

The copy is built once with all bugs in it. A plusarg, +bug=<number>, switches one of them on;
with none the copy must pass all tests, which is run first. A run ends with the first test that fails.
A complete run is kept in results/hbf_read_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import READ

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf")) / "mutants"
SWITCH = """
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead
    # ports
    ("commands of one ID overtake", "hbf_rd_port.sv", "assign s1_go    = s1_v && «!id_used» &&", "1'b1"),
    ("same ID right behind not seen", "hbf_rd_port.sv", "assign fore     = «fore_v && fore_id == s1.id»;", "1'b0"),
    ("ID table read while it is written", "hbf_rd_port.sv", "|| «(back_v && word(back_id) == word(s0_id))»;", "1'b0"),
    ("ID given back to the command behind", "hbf_rd_port.sv", "= «s1_new ? tb_ar != tb_r || fore : used_q && !freed»;",
     "(s1_new ? tb_ar != tb_r || fore : used_q) && !freed"),
    # (one pair ahead does no harm: the pairs of a page come without a gap, so it is there when it is read)
    ("beat read before it is there", "hbf_rd_port.sv", "«beat[BEAT_W-1:1] >= fl_pos[g]»", "int'(beat[BEAT_W-1:1]) > int'(fl_pos[g]) + 1"),
    ("answers overrun the output registers", "hbf_rd_port.sv", "&& is_ok && «of_occ != 3'(OF_N)»;", "1'b1"),
    ("burst over the page boundary taken", "hbf_rd_port.sv", "|| s0_len[7:BEAT_W] != '0 || «s0_end[BEAT_W]»;", "1'b0"),
    ("same stage offered again", "hbf_rd_port.sv", "st_info = «bd_lvl + 1'b1»;", "bd_lvl"),
    ("bad data shown to the host", "hbf_rd_port.sv", "data: «st_bad ? '0 : bd_data»", "bd_data"),
    ("list of 64 overfilled", "hbf_rd_port.sv", "(hd_has ? «!hd_n[BEAT_W]» : fr_v)", "1'b1"),
    ("idle with a command at the door", "hbf_rd_port.sv", "assign idle  = up && quiet && «!s0_v» && !s1_v", "1'b1"),
    ("list of the command in front not seen", "hbf_rd_port.sv", "!(ld && pk_b == in_b)) || «(enlist && hd_b == in_b)»;", "1'b0"),
    ("command added to a list on its way out", "hbf_rd_port.sv", "end else if («ld && pk_b == hd_b») hd_has <= 1'b0;", "1'b0"),
    ("one list less than promised", "hbf_rd_port.sv", "up ? rd_last : ini < (IT_LG+1)'(«NL»)", "NL - 1"),
    ("page queued twice", "hbf_rd_port.sv", "& pgo[16*k +: 16] & «~inq[16*k +: 16]»)", "16'hFFFF"),
    ("ready pages in no order", "hbf_rd_port.sv", "= kq_any[k] && «!(pick_q && last_k == K_LG'(k))»;",
     "!(pick_q && last_k == K_LG'(k)) && pk_rdy"),
    ("command lost behind a refused one", "hbf_rd_port.sv", "if (refused)                   cq_ask <= «cq_ans»;", "cq_ans + 1'b1"),
    # directory
    ("page dropped with beats to go", "hbf_rd_plane.sv", "st[i] == S_FULL && «cnt[i] == '0» &&", "1'b1"),
    ("page dropped under the command just taken", "hbf_rd_plane.sv", "cnt[i] == '0 && «!more_q[i]»;", "1'b1"),
    ("more commands for a page than it can count", "hbf_rd_plane.sv", "many[i]  = «&cnt[i][CNT_W-1:1]»;", "1'b0"),
    ("younger page makes room", "hbf_rd_plane.sv", "assign e_old = «gone[newest] && !gone[!newest] ? newest : !newest»;",
     "!gone[newest] && gone[!newest] ? !newest : newest"),
    ("younger page sensed first", "hbf_rd_plane.sv", "sn_e  = «st[o] == S_NEED ? o : newest»;", "st[newest] == S_NEED ? newest : o"),
    # (by the order of the questions instead of that of the senses makes no difference with 16 planes: a page
    # leaves the latch within a few cycles, long before the other one can be sensed again)
    ("latch taken for the wrong page", "hbf_rd_plane.sv", "xf_e  = «st[!sent] == S_SENS ? !sent : sent»;", "st[sent] == S_SENS ? sent : !sent"),
    ("sense on a plane of the writer", "hbf_rd_plane.sv", "&& idle_q && !s_guard && «!wrb_q»;", "1'b1"),
    ("second sense into a busy plane", "hbf_rd_plane.sv", "&& idle_q && «!s_guard» && !wrb_q;", "1'b1"),
    ("latch asked for twice", "hbf_rd_plane.sv", "&& data_q && «!x_guard»;", "1'b1"),
    ("latch in use not shown to the writer", "hbf_rd_plane.sv",
     "assign rd_lat   = «st[0] inside {S_SENS, S_XFER} || st[1] inside {S_SENS, S_XFER}»;", "st[0] == S_XFER || st[1] == S_XFER"),
    ("read that waits for its plane not shown to the writer", "hbf_rd_plane.sv", "assign rd_pend  = «st[0] != S_FULL || st[1] != S_FULL»;",
     "st[0] inside {S_CHK, S_SENS, S_XFER} || st[1] inside {S_CHK, S_SENS, S_XFER}"),
    ("copy survives a write", "hbf_rd_plane.sv", "«if (q_inv && same[i])  v[i] <= 1'b0;»", ""),
    ("base die gives up a stage early", "hbf_rd_plane.sv", "&& «lvl[fe_e] < cfg_max_lvl»;", "lvl[fe_e] + 1'b1 < cfg_max_lvl"),
    ("retired block is read", "hbf_rd_plane.sv", "S_COPY : «kr_retired || kr_pend || kr_blank» ? S_FULL : S_NEED;", "kr_pend || kr_blank"),
    ("block that was given up is served", "hbf_rd_plane.sv", "if («dd_valid && row[i][ROW_W-1:BLK_LG] == row[dd_e][ROW_W-1:BLK_LG]»)", "1'b0"),
    ("row of the question before not seen", "hbf_rd_plane.sv", "v[i] && («mine[i]» ? q_twin : eq[i]);", "1'b0"),
    ("read count above the threshold not told", "hbf_rd_plane.sv", "over[kr_e] <= kr_pend ? kr_part : «kr_over»;", "1'b0"),
    ("blank block shown as good data", "hbf_rd_plane.sv", "kr_blank ? «2'd3» : 2'd0;", "2'd0"),
    ("pieces of a write kept for later reads", "hbf_rd_plane.sv", "«if (kr_retired || kr_pend || kr_blank) v[kr_e] <= 1'b0;»", ""),
    ("only one page of a block is spoilt", "hbf_rd_plane.sv", "== n_row[BLK_LG-1:0] || «n_blk»);", "1'b0"),
    ("the same, question right behind", "hbf_rd_dir.sv", "== l2_row[BLK_LG-1:0] || «l1_blk»);", "1'b0"),
    ("ports wait in no order", "hbf_rd_dir.sv", "2'(q) != l2_port && «w_v[q] && w_x[q] == x» && (", "1'b0"),
    # common units and data path
    ("throttling gap one short", "hbf_rd_sense.sv", "? «cfg_thr_gap - 16'd2» : '0;", "cfg_thr_gap - 16'd3"),
    ("batch read calls nobody", "hbf_rd_sense.sv", "go_all     <= «|ev_batch» || (", "1'b0"),
    ("new command served while the die is too hot", "hbf_rd_port.sv", "s1_code  = s1.code != ST_OK ? s1.code : «refuse» ? ST_BLOCKED", "1'b0"),
    ("shut before the old commands are done", "hbf_rd_sense.sv", "if (!refuse || «!(&quiet)») still <= '0;", "1'b0"),
    ("commands taken when shut", "hbf_rd_sense.sv", "assign shut = «&still»;", "1'b0"),
    ("wrong block counted", "hbf_rd_sense.sv", "ev_block <= {sn_row[«sn_g»][", "2'd0"),
    ("lost page reported twice", "hbf_rd_fill.sv", "= |unc && «!(bad && dq_tag[4:0] != '0)»;", "1'b1"),
    ("words behind a failed one keep a good status", "hbf_rd_fill.sv", "dq_uecc[i] || «lost» ?", "1'b0"),
    ("other half of the failed pair keeps a good status", "hbf_rd_fill.sv", "assign lost      = «bad_nx» &&", "bad && dq_tag[4:0] != '0"),
    ("threshold off by one", "hbf_rd_fill.sv", "«dq_ncorr[i] >= cfg_cecc_thr» &&", "dq_ncorr[i] > cfg_cecc_thr"),
    ("latch freed a beat early", "hbf_rd_fill.sv", "assign last = «&beat» && !hole;", "beat == 5'd30"),
    ("lost page told with the plane of the other half", "hbf_rd_fill.sv", "ue_page   = {f.row, f.b[PL_LG-2:1], «f.h», ch};", "!f.h"),
    ("piece that is missing delivered as good", "hbf_rd_fill.sv", "{cp_there[i] ? W_OK : «W_UECC», cp_data[i]}", "W_OK"),
    ("no gap for pieces of a write", "hbf_rd_fill.sv", "hole   <= «&cp_age»;", "1'b0"),
    ("pieces of a write counted as a page of the array", "hbf_rd_fill.sv", "assign fe_copy   = «cp_take»;", "1'b0"),
    ("good data of an old block without the hint", "hbf_rd_port.sv", "W_OK: if («bd_over») begin", "1'b0"),
    ("question of another group compared by block only", "hbf_rd_xbar.sv", "l1_blk[g]   <= iv && iv_blk && «iv_page[1:0] == 2'(g)»;", "1'b1"),
    ("question behind a refused one counts", "hbf_rd_xbar.sv", "= no | no_q[0] | «no_q[1]»;", "4'd0"),
    ("invalidation meets a question", "hbf_rd_xbar.sv", "q_any[g] && «!(iv && iv_page[1:0] == 2'(g))»;", "1'b1"),
    ("full FIFO takes one more", "hbf_fifo.sv", "assign i_ready = «wp != {~rp[LG], rp[LG-1:0]}»;", "1'b1"),
]


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "tb").mkdir(parents=True)
    (WORK / "rtl/hbf").mkdir(parents=True)
    for f in READ:
        shutil.copy(ROOT / f"rtl/hbf/{f}.sv", WORK / "rtl/hbf")
    shutil.copytree(ROOT / "tb/hbf", WORK / "tb/hbf", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", WORK / "rtl")
    with open(WORK / "rtl/hbf/hbf_pkg.sv", "a") as f:
        f.write(SWITCH)
    edits = {}
    for k, (name, file, where, bad) in enumerate(BUGS, 1):
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        new = f"if (hbf_bug::n == {k}) begin {bad} end else begin {good} end" if good.endswith(";") else \
              f"(hbf_bug::n == {k} ? ({bad}) : ({good}))"
        edits.setdefault(file, []).append((at, at + len(good), new))
    for file, es in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        es.sort()
        assert all(a[1] <= b[0] for a, b in zip(es, es[1:])), f"{file}: bugs on top of each other"
        for a, b, new in reversed(es):
            text = text[:a] + new + text[b:]
        (WORK / "rtl/hbf" / file).write_text(text)


def run(**env):
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf/run.py"), "read", "PL_LG=4"], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "DEC": "sw", **env}, timeout=1800)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_read\.(\w+) failed", out)[:1] or [x.strip() for x in out.splitlines() if "FAIL=" in x and "FAIL=0" not in x]
    fired = sorted(set(re.findall(r"\b(a_\w+)", " ".join(x for x in out.splitlines() if "%Error" in x or "Assertion failed" in x))))
    return failed + fired


def main():
    if not os.environ.get("KEEP"):
        plant()
        rc, out = run(BUILD_ONLY="1", KEEP="")
        assert rc == 0, out[-3000:]
    rc, out = run(KEEP="1", PLUS="+bug=0")
    assert rc == 0 and not verdict(out) and "FAIL=0" in out, "the copy fails without a bug: " + out[-3000:]
    print("copy without a bug: all tests pass", flush=True)
    missed, found = [], {}
    todo = [(k, b[0]) for k, b in enumerate(BUGS, 1) if re.search(os.environ.get("ONLY", ""), b[0])]
    for k, name in todo:
        try:
            why = verdict(run(KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1")[1])
        except subprocess.TimeoutExpired:
            why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        found[name] = {"file": BUGS[k-1][1], "caught_by": why}
        if not why:
            missed.append(name)
    print(f"{len(todo) - len(missed)} of {len(todo)} bugs caught")
    if len(todo) == len(BUGS):
        rows = ",\n".join(f"  {json.dumps(n)}: {json.dumps(x)}" for n, x in found.items())
        (ROOT / "results/hbf_read_bugs.json").write_text(
            f'{{\n "command": "python tb/hbf/mutate.py",\n "planted": {len(todo)},\n "caught": {len(todo) - len(missed)},\n'
            f' "bugs": {{\n{rows}\n }}\n}}\n')
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
