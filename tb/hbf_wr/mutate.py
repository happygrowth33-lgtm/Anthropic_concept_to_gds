#!/usr/bin/env python3
"""Plant bugs in a copy of the write path, one at a time; the tests of run.py must catch every one.

  python tb/hbf_wr/mutate.py          all of them, with 16 planes
  ONLY=<regular expression>           bugs with matching names; KEEP=1 with the copy that is already built

The copy is built once with all bugs in it. A plusarg, +bug=<number>, switches one of them on; with none the copy must
pass all tests, which is run first. For each bug the tests that should see it run first, then, if they do not, all
of them; a run ends with the first test that fails. A complete run is kept in results/hbf_wr_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import MINE, sources

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_wr")) / "mutants"
SWITCH = """
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead, tests that should see it
    # host's side
    ("page stays in the read buffers", "in", "inv_valid <= «c_v» || ivo_valid;", "1'b0", "one_page"),
    ("burst over the end of a page taken", "in", "aw_len[t_p][7:6] != '0 || «over[6]»)", "1'b0", "fields"),
    ("address between two pieces taken", "in", "|| «aw_addr[t_p][5:0] != '0» ||", "1'b0", "fields"),
    ("command above the capacity taken", "in", "if («far != '0») t.code = C_ADDR;", "1'b0", "fields"),
    ("made-up beats of a flush count", "in", "bt_junk  <= «flush»;", "1'b0", "flushed"),
    ("more bursts than the list of a port holds", "in", "a_ok[p] = «out[p] + (LS_LG+1)'(took && t_p == 2'(p)) < (LS_LG+1)'(1 << LS_LG)»;", "1'b1",
     "many_commands|singles"),
    ("read overtakes a write that waits at the door", "in", "pw_in |= «q_v[i] && q[i].code == C_OK && q[i].page == pw_page»;", "1'b0", "look|storm_reads"),
    ("refused command answered at its first beat", "in", "if («wl_end[p]» && l[p].refused) rf_v[p] <= 1'b1;", "tk[p]", "fields"),
    ("slot of a refused command overwritten by the next burst", "in", "if («wl_end[p] && l[p].refused») rf_x[p]", "wl_end[p]", "storm_few_blocks|storm"),
    # answers
    ("answers with one ID overtake each other", "ans", "T_WALK: begin\n                ans1    = «!st_q.blocked» && r1;", "1'b1", "same_id"),
    ("command taken while an answer clears its class", "ans", "al_ready = fs_valid && free0 && «!p2_ans»;", "1'b1", "one_id"),
    ("answer into a full queue", "ans", "r1      = «room[w_port]» && (", "1'b1", "port_blocked"),
    ("list of a full port forgets its first answer", "ans", "if («!ls_v[w_port]») ls_h[w_port] <= p1_s;", "1'b1", "port_blocked"),
    ("class forgotten although a command waits", "ans", "|| (p2_free && «!more»);", "1'b1", "same_id"),
    ("no places kept for refused commands", "ans", "low      <= «left < (CM_LG+1)'(KEEP)»;", "1'b0", "many_commands"),
    # table of the pages
    ("page 0 does not wait for the older pages of its block", "dir", "h_u = «!old0»;", "1'b1", "rounds"),
    ("pages behind a lost one go on waiting", "dir", "k_fol = k_u && «kc_u[3:0] != C_OVER[3:0]»;", "1'b0", "program_fails"),
    ("second write of a piece taken", "dir", "ovl <= «|(cl_rdata[63:0] & bmask)»;", "1'b0", "twice"),
    ("page that is written already gets 0x6", "dir", "< a_next)    {k_u, kc_u} = {1'b1, «C_OVER»};", "C_SKIP", "twice"),
    ("longest time limit never ends", "dir", "(age > cfg_t_collect || «age == '1»)", "1'b0", "late_long"),
    ("time limit too early", "dir", "&& («age > cfg_t_collect» ||", "age >= cfg_t_collect - 1", "late"),
    ("time limit hits the page beside it", "dir", "<= «{scan, scan1, scan2, scan3}»;", "{scan, scan1, scan2, scan2}", "late"),
    ("beats of the page that had the place before are shown", "dir", "ar_wmask = «none[ar_waddr] ? '1 : 64'd1 << bt_x[5:0]»;", "64'd1 << bt_x[5:0]",
     "look|storm_reads"),
    ("beats of the time before a reset are shown", "dir", "none[fu]    <= «1'b1»;", "st_units >= 32'(NU)", "warm_reset"),
    ("read gets the older one of two pages", "dir", "pwm_q <= «|pwo ? pwo : pwm»;", "|(pwm & closed) ? pwm & closed : pwm", "storm_reads"),
    ("place given away while a read takes its data", "dir", "free_rq[v] = fr[v] && «fc[v] == '0» &&", "1'b1", "look_often|storm_reads"),
    ("closed page not found by a read", "dir", "pw_hit  <= «|pwm» || pw_in;", "|pwo", "storm_reads"),
    ("stop does not end a page that waits for beats", "dir", "(sev_q || ((«stop_q» || flush_q || spoil[v] || to[v]) && !full[v]));", "1'b0", "stopped"),
    ("answered page counts a little longer", "dir", "if (fresh != «un_done») n_used", "fr_go", "limit_edge"),
    ("two pages of one plane under way", "dir", "&& u_full && !u_started && «!pbusy»;", "1'b1", "storm_plain"),
    ("page written without its last beat", "dir", "full[v] = «ca[v][6]» && !spoil[v];", "ca[v] >= 7'd63", "singles|same_id"),
    ("spoilt page is written", "dir", "full[v] = ca[v][6] && «!spoil[v]»;", "1'b1", "flushed"),
    ("pages of a block that is taken away stay", "dir", "iset   <= «bm & live & ~started»;", "'0", "taken_away"),
    ("rewritten block stays in the read buffers", "dir", "O_DONE, O_FAILED, O_ERF: st <= «pg0» || gone ? S_IV : S_ACT;", "1'b0", "one_page|all_planes"),
    ("block without a successor stays in the read buffers", "dir", "O_OPENED:                st <= «gone» ? S_IV : S_ACT;", "1'b0", "gone_block"),
    ("block retired under a page stays in the read buffers", "dir", "O_DONE, O_FAILED, O_ERF: st <= pg0 || «gone» ? S_IV : S_ACT;", "1'b0", "gone_block"),
    # planes
    ("plane of a page 0 back before hbf_blk knows", "pln", "if (kd[p] == K_JOB || «!pz[p]») own[p] <= 1'b0;", "1'b1", "one_page|all_planes"),
    ("plane taken although reads use it", "pln", "if («!lat_q[p]» && idl_q[p]) st[p] <= P_GOT;", "1'b1", "busy_planes"),
    ("too short a look at rd_lat", "pln", "if (sub[p] < «LOOK»)", "SW'(1)", "busy_planes|storm_reads"),
    ("one program more than allowed", "pln", "can_pg  <= «n_prog < lim_pg»;", "n_prog <= lim_pg", "limits"),
    ("one erase more than allowed", "pln", "can_er  <= «n_er < lim_er»;", "n_er <= lim_er", "limits"),
    ("failed program reported as good", "pln", "? 2'd3 : «s_bad» ? 2'd2 : 2'd1;", "1'b0", "program_fails"),
    ("failed erase not seen", "pln", "if (s_kd == K_ERASE && «!s_bad») begin", "1'b1", "erase_fails"),
    ("loan of a busy plane holds up all others", "pln", "!lend_on && «st[lp_plane] == P_FREE»;", "1'b1", "lend_busy"),
    ("plane that reads keep is never given up", "pln", "st[p] == P_TAKE && «sub[p] == LOST»;", "1'b0", "stuck_planes"),
    ("read that waits for its plane misses its turn", "pln", "end else if (!pnd_q[p] || «had[p]» ||", "1'b1", "turns|storm_reads"),
    ("read that has no turn keeps the writes away for ever", "pln", "|| had[p] || «sub[p] == SW'(7)»)", "1'b0", "turns"),
    ("loan of the plane that was lent before", "pln", "lsame <= lp_req && «lp_plane == lnp_n»;", "1'b1", "jobs|storm_faults"),
    ("plane handed back although it is wanted again", "pln", "O_BACK:          act = act && «back_rq»;", "lend_on", "jobs|storm_faults"),
    ("planes taken long before their turn", "pln", "can_tk  <= «int'(n_take) < TAKE»;", "1'b1", "at_once"),
    # way to the core dies
    ("both beats of a pair with one pattern", "ld", ".beat({e_n.pair, «1'(b)»})", "1'b0", "one_page"),
    ("program gets the row of the next page", "ld", "{OP_PROG, o_t.plane, o_t.phys, «o_t.pg»}", "cur.pg", "chain|all_planes"),
    ("erase lost beside a program", "ld", "room[ec_plane[0]] && «!(o_v[0] && o_t.last && o_t.plane[0] == ec_plane[0])»;", "1'b1", "all_planes|storm"),
    # reads of pages that wait
    ("read takes the data memory from the loader", "fw", "(!fw_valid || fw_ready) && «!dm_busy»;", "1'b1", "look_often|storm_reads"),
    ("pairs run over a slow reader", "fw", "rd == '0 && («!fw_valid || fw_ready») && !dm_busy;", "1'b1", "look_often|storm_reads"),
]


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    files = [f for f in sources() if "tb/hbf_wr" not in str(f)]
    for f in files:
        to = WORK / f.relative_to(ROOT)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f, to)
    shutil.copytree(ROOT / "tb/hbf_wr", WORK / "tb/hbf_wr", ignore=shutil.ignore_patterns("__pycache__"))
    with open(WORK / "rtl/hbf/hbf_pkg.sv", "a") as f:
        f.write(SWITCH)
    edits = {}
    for k, (name, part, where, bad, _) in enumerate(BUGS, 1):
        file = f"hbf_wr_{part}.sv"
        assert file[:-3] in MINE
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "rtl/hbf" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, []).append((at, at + len(good), f"(hbf_bug::n == {k} ? ({bad}) : ({good}))"))
    for file, es in edits.items():
        text = (ROOT / "rtl/hbf" / file).read_text()
        es.sort()
        assert all(a[1] <= b[0] for a, b in zip(es, es[1:])), f"{file}: bugs on top of each other"
        for a, b, new in reversed(es):
            text = text[:a] + new + text[b:]
        (WORK / "rtl/hbf" / file).write_text(text)


def run(**env):
    base = {k: v for k, v in os.environ.items() if k not in ("RTL", "SEED", "CASE", "PLUS")}
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_wr/run.py"), "write"], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **base, "BUILD_ROOT": str(WORK / "build"), **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    failed = re.findall(r"test_hbf_wr\.(\w+) failed", out)[:1] or [x.strip() for x in out.splitlines() if "FAIL=" in x and "FAIL=0" not in x]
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
    todo = [(k, b[0], b[4]) for k, b in enumerate(BUGS, 1) if re.search(os.environ.get("ONLY", ""), b[0])]
    for k, name, first in todo:
        why = []
        for case in ({"CASE": rf"\b({first})"}, {}):
            try:
                why = why or verdict(run(KEEP="1", PLUS=f"+bug={k}", COCOTB_MAX_FAILURES="1", **case)[1])
            except subprocess.TimeoutExpired:
                why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {k:2d} {name}: {', '.join(why)}", flush=True)
        found[name] = {"file": f"hbf_wr_{BUGS[k-1][1]}.sv", "caught_by": why}
        if not why:
            missed.append(name)
    print(f"{len(todo) - len(missed)} of {len(todo)} bugs caught")
    if len(todo) == len(BUGS):
        rows = ",\n".join(f"  {json.dumps(n)}: {json.dumps(x)}" for n, x in found.items())
        (ROOT / "results/hbf_wr_bugs.json").write_text(
            f'{{\n "command": "python tb/hbf_wr/mutate.py",\n "planted": {len(todo)},\n "caught": {len(todo) - len(missed)},\n'
            f' "bugs": {{\n{rows}\n }}\n}}\n')
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
