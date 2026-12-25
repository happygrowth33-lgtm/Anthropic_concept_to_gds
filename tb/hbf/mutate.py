#!/usr/bin/env python3
"""Plant bugs in a copy of the read path, one at a time; the tests of run.py must catch every one.

  python tb/hbf/mutate.py             all of them, with the software decoder and 16 planes
  KEEP=1                              go on where the last run ended: only what has no result yet for the files of today
  ONLY=<regular expression>           bugs with matching names, once more
  LOCK=<file>                         every run waits until it has this file for itself (flock); waiting is not running

The copy is built once with all bugs in it. A plusarg, +bug=<number>, switches one of them on;
with none the copy must pass all tests, which is run first. A run ends with the first test that fails.
Every result is kept at once in results/hbf_read_bugs.json, together with the sum of the files that it was made from.
"""
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import READ, digest, scripts, sources

ROOT = Path(__file__).resolve().parent.parent.parent
RES  = ROOT / "results/hbf_read_bugs.json"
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
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead (a tuple if there are several parts)
    # ports
    ("commands of one ID overtake", "hbf_rd_port.sv", "assign s1_go    = s1_v && «!id_used» &&", "1'b1"),
    ("same ID right behind not seen", "hbf_rd_port.sv", "assign fore     = «fore_v && fore_id == s1.id»;", "1'b0"),
    ("ID table read while it is written", "hbf_rd_port.sv", "|| «(back_v && word(back_id) == word(s0_id))»;", "1'b0"),
    ("ID given back to the command behind", "hbf_rd_port.sv", "= «s1_new ? tb_ar != tb_r || fore : used_q && !freed»;",
     "(s1_new ? tb_ar != tb_r || fore : used_q) && !freed"),
    ("answers overrun the output registers", "hbf_rd_port.sv", "&& !is.err && «of_occ != 3'(OF_N)»;", "1'b1"),
    ("burst over the page boundary taken", "hbf_rd_port.sv", "|| s0_len[7:BEAT_W] != '0 || «s0_end[BEAT_W]» || s0_odd;", "1'b0"),
    ("same stage offered again", "hbf_rd_port.sv", "st_info = «bd_lvl + 1'b1»;", "bd_lvl"),
    ("bad data shown to the host", "hbf_rd_port.sv", "data: «st_bad ? '0 : bd_data»", "bd_data"),
    ("list of 64 overfilled", "hbf_rd_port.sv", "(hd_has ? «!hd_n[BEAT_W]» : fr_v)", "1'b1"),
    ("idle with a command at the door", "hbf_rd_port.sv", "assign idle = up && wait_n == '0 && !one_in && «!s0_v» && !s1_v", "1'b1"),
    ("address inside a beat read as the one below", "hbf_rd_port.sv", "|| s0_end[BEAT_W] || «s0_odd»;", "1'b0"),
    ("door shut on commands that are refused anyway", "hbf_rd_port.sv", """assign ar_ready = s0_rdy && «up»;

    hbf_fifo #(.W(ID_W + 1 + ADDR_W-6 + 8 + USER_W), .LG(1)) u_s0 (
        .clk, .rst_n, .i_valid(ar_valid && «up»)""", ("up && !(refuse && wait_n == '0 && !one_in)",) * 2),
    ("list of the command in front not seen", "hbf_rd_port.sv", "!(ld && pk_b == in_b)) || «(enlist && hd_b == in_b)»;", "1'b0"),
    ("command added to a list on its way out", "hbf_rd_port.sv", "end else if («ld && pk_b == hd_b») hd_has <= 1'b0;", "1'b0"),
    ("one list less than promised", "hbf_rd_port.sv", "up ? rd_last : ini < (IT_LG+1)'(«NL»)", "NL - 1"),
    ("page queued twice", "hbf_rd_port.sv", "& pgo[16*k +: 16] & «~inq[16*k +: 16]»)", "16'hFFFF"),
    ("ready pages in no order", "hbf_rd_port.sv", "= kq_any[k] && «!(pick_q && last_k == K_LG'(k))»;",
     "!(pick_q && last_k == K_LG'(k)) && pk_rdy"),
    ("command lost behind a refused one", "hbf_rd_port.sv", "if (refused)                   cq_ask <= «cq_ans»;", "cq_ans + 1'b1"),
    # directory
    ("page shown before all of it is there", "hbf_rd_plane.sv", "full[i] = «st[i] == S_FULL»;", "st[i] inside {S_FULL, S_XFER}"),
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
    ("repeat by the host at a later stage gets the old page", "hbf_rd_plane.sv", "again[i] = same[i] && «bad[i] && later[i]»;", "1'b0"),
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
    ("wrong block counted", "hbf_rd_sense.sv", "ev_block <= {sn_row[«sn_g»][", "2'd0"),
    ("lost page reported twice", "hbf_rd_fill.sv", "= |unc && «!(bad && dq_tag[4:0] != '0)»;", "1'b1"),
    ("beats of a bad page keep their own status", "hbf_rd_port.sv", "else if («bd_dead» && bd_lvl < cfg_max_lvl) begin", "bd_dead && bd_st == W_UECC"),
    ("failed word forgotten with the next good one", "hbf_rd_fill.sv", "bad     <= |unc || («bad» && dq_tag[4:0] != '0);", "1'b0"),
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
        parts = re.split("[«»]", where)                     # as it is, to be broken, as it is, ...
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count("".join(parts)) == 1, f"{name}: pattern found {text.count(''.join(parts))} times"
        at = text.index("".join(parts))
        for i, new in zip(range(1, len(parts), 2), bad if isinstance(bad, tuple) else (bad,), strict=True):
            good, a = parts[i], at + sum(map(len, parts[:i]))
            new = f"if (hbf_bug::n == {k}) begin {new} end else begin {good} end" if good.endswith(";") else \
                  f"(hbf_bug::n == {k} ? ({new}) : ({good}))"
            edits.setdefault(file, []).append((a, a + len(good), new))
    for file, es in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        es.sort()
        assert all(a[1] <= b[0] for a, b in zip(es, es[1:])), f"{file}: bugs on top of each other"
        for a, b, new in reversed(es):
            text = text[:a] + new + text[b:]
        (WORK / "rtl/hbf" / file).write_text(text)


def simulate(**env):
    with open(os.environ.get("LOCK", WORK / "lock"), "w") as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)        # the time limit counts from here
        p = subprocess.run([sys.executable, str(WORK / "tb/hbf/run.py"), "read", "PL_LG=4"], cwd=WORK, capture_output=True, text=True,
                           env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "DEC": "sw", **env}, timeout=1800)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_read\.(\w+) failed", out)[:1] or [x.strip() for x in out.splitlines() if "FAIL=" in x and "FAIL=0" not in x]
    fired = sorted(set(re.findall(r"\b(a_\w+)", " ".join(x for x in out.splitlines() if "%Error" in x or "Assertion failed" in x))))
    return failed + fired


def keep(state):
    """What is known so far, bugs in the order of the list."""
    rows = ",\n".join(f"  {json.dumps(b[0])}: {json.dumps(state['bugs'][b[0]])}" for b in BUGS if b[0] in state["bugs"])
    state |= {"planted": len(BUGS), "run": sum(b[0] in state["bugs"] for b in BUGS), "caught": sum(bool(x["caught_by"]) for x in state["bugs"].values())}
    head = ",\n".join(f" {json.dumps(k)}: {json.dumps(state[k])}" for k in ("command", "sources", "planted", "run", "caught", "passes_without_a_bug"))
    RES.write_text(f'{{\n{head},\n "bugs": {{\n{rows}\n }}\n}}\n')


def main():
    os.environ["DEC"] = "sw"
    again, only = os.environ.get("KEEP"), os.environ.get("ONLY")
    stamp, made_from = digest(sources("tb_hbf_rd") + scripts("test_hbf_read")), WORK / "made_from"
    state = json.loads(RES.read_text()) if RES.exists() and (again or only) else {}
    if state.get("sources") != stamp:
        state = {"command": "python tb/hbf/mutate.py", "sources": stamp, "passes_without_a_bug": False, "bugs": {}}
    if not (again or only) or not made_from.exists() or made_from.read_text() != stamp:
        plant()
        rc, out = simulate(BUILD_ONLY="1", KEEP="")
        assert rc == 0, out[-3000:]
        made_from.write_text(stamp)
    if not state["passes_without_a_bug"]:
        rc, out = simulate(KEEP="1", PLUS="+bug=0")
        assert rc == 0 and not verdict(out) and "FAIL=0" in out, "the copy fails without a bug: " + out[-3000:]
        state["passes_without_a_bug"] = True
        keep(state)
        print("copy without a bug: all tests pass", flush=True)
    for k, (name, file, _, _) in enumerate(BUGS, 1):
        if not (re.search(only, name) if only else name not in state["bugs"]):
            continue
        try:
            why = verdict(simulate(KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1")[1])
        except subprocess.TimeoutExpired:
            why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        state["bugs"][name] = {"file": file, "caught_by": why}
        keep(state)
    print(f"{state['caught']} of {state['planted']} bugs caught, {state['run']} run")
    sys.exit(state["caught"] < state["planted"])


if __name__ == "__main__":
    main()
