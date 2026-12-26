#!/usr/bin/env python3
"""Plants faults in the network, one at a time, and looks whether a bench finds each of them.

  python tb/soc/mesh/mutate.py                  all
  python tb/soc/mesh/mutate.py router pack      only those of these benches
  python tb/soc/mesh/mutate.py list             what there is

All faults of the text go into one copy of the RTL. A number that the program reads from the environment switches one of them on, so every bench is built once, and the
same program has to pass without a fault. Faults that no simulation without delays can see (a pointer out of logic, a missing synchroniser) go to crossings.py, one copy each.
Environment as in run.py; WORK_DIR: folder for the copies. Exit code 1 if a fault was not found or if the RTL without a fault fails."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import run as bench

HERE = Path(__file__).resolve().parent
SMALL = {"Y_MID": 1, "TURN_N": 1, "TURN_S": 1}
# name of the bench: kind, parameters of the build, runs (options, number of seeds). A fault counts as found when one of these runs fails
BENCH = {
    "link":   ("link", {}, [({"mode": "flow", "cycles": 20000}, 4), ({"mode": "reset", "runs": 60}, 1)]),
    "gray":   ("link", {"KIND": 1, "REPS": 1}, [({"mode": "flow", "cycles": 20000}, 3), ({"mode": "reset", "runs": 200}, 2)]),
    "router": ("router", {"PLANE": 0}, [({"places": 26, "cycles": 1000}, 2)]),
    "second": ("router", {"PLANE": 1, "HW": 58, "W": 122}, [({"places": 26, "cycles": 1000}, 2)]),
    "mesh":   ("mesh", SMALL, [({"nx": 3, "ny": 3, "wests": 2, "cycles": 6000}, 3)]),
    "pack":   ("pack", {}, [({"cycles": 20000}, 2)]),
}
# bench, file, what is wrong, text, text with the fault: `$F` is 1 when the fault is switched on
FAULTS = [
    ("link", "ss_port.sv", "reading of the ring starts a register too early", "s2 ? {rp[RING-2:0], rp[RING-1]} : rp", "($F ? s1 : s2) ? {rp[RING-2:0], rp[RING-1]} : rp"),
    ("link", "ss_port.sv", "reading of the ring starts a register too late", "if (s2 && !hear) lap <= lap + 1'b1;", "if (($F ? s3 : s2) && !hear) lap <= lap + 1'b1;\n            if ($F) rp <= s3 ? {rp[RING-2:0], rp[RING-1]} : rp;"),
    ("link", "ss_port.sv", "credit goes back when the word arrives, not when it leaves the queue", ".give(r_pop), .cr_o(lo_cr)", ".give($F ? a_valid : r_pop), .cr_o(lo_cr)"),
    ("link", "ss_port.sv", "sender forgets one credit of the first row", "else if (first) cred <= NW'(HALF + 1);", "else if (first) cred <= NW'(HALF + 1) - NW'($F);"),
    ("link", "ss_port.sv", "valid bit does not go through the ring", "wire v_c = |(ring_v & rp);", "wire v_c = $F ? li_v : |(ring_v & rp);"),
    ("link", "ss_port.sv", "ring stands still when no word comes", "if (wgo)  wp <= {wp[RING-2:0], wp[RING-1]};", "if (wgo & (li_v | !$F)) wp <= {wp[RING-2:0], wp[RING-1]};"),
    ("link", "link_hello.sv", "receiver gives one credit more than it has places", "owed <= OW'(DEPTH);", "owed <= OW'(DEPTH) + OW'($F);"),
    ("link", "link_hello.sv", "long pulse of the greeting taken for credits", "assign first = en & !up & c & (len == LW'(PER/2));", "assign first = en & !up & c & (len == LW'(PER/2) - LW'($F));"),
    ("link", "link_word.sv", "clock of the words not inverted", "assign lo_clk = ~(rise ^ fall);", "assign lo_clk = ~(rise ^ fall) ^ $F;"),
    ("link", "link_word.sv", "word leaves without a credit", "assign use_cr = occ_n[0] & may;", "assign use_cr = occ_n[0] & (may | $F);"),
    ("link", "link_word.sv", "output queue moves on although the word has not left", "shift = {OQ{lo_v}} & (occ >> 1);", "shift = {OQ{lo_v | $F}} & (occ >> 1);"),
    ("gray", "gray_port.sv", "binary pointer instead of a Gray pointer", "return b ^ (b >> 1);", "return $F ? b : b ^ (b >> 1);"),
    ("gray", "gray_port.sv", "one credit of the first row not counted", "late <= BW'(PER/2 + 1);", "late <= BW'(PER/2 + 1) - BW'($F);"),
    ("gray", "gray_port.sv", "sender does not count its words", "sg <= gray(sb_n);", "sg <= $F ? sg : gray(sb_n);"),
    # two ports that touch hear each other at the same time, whoever wakes up first; so this one shows only when a station on the way leaves its reset later
    ("gray", "link_hello.sv", "credits go out before the other side is awake", "open <= open | (hq & heard);", "open <= open | (hq & (heard | $F));"),
    ("gray", "gray_port.sv", "station sends the clock on during its reset", "link_clk u_clk (.clk(ci_clk), .rst_n, .lo_clk(co_clk));", "link_clk u_clk (.clk(ci_clk), .rst_n(rst_n | $F), .lo_clk(co_clk));"),
    ("gray", "link_hello.sv", "one short pulse is enough for `I hear you`", "if (len == LW'(1) && one) heard <= 1'b1;", "if (len == LW'(1) && (one | $F)) heard <= 1'b1;"),
    ("router", "mesh_router.sv", "copy to the north keeps rows that lie in the south", "h[P_NORTH][i][HDR_YM_LSB +: YM_W] = keep ? ym : ym & y_up;", "h[P_NORTH][i][HDR_YM_LSB +: YM_W] = keep | $F ? ym : ym & y_up;"),
    ("router", "mesh_router.sv", "copy to the east keeps the other rows", "h[P_EAST][i][HDR_YM_LSB +: YM_W]  = turn ? y_me : ym;", "h[P_EAST][i][HDR_YM_LSB +: YM_W]  = turn & !$F ? y_me : ym;"),
    ("router", "mesh_router.sv", "copy to the west keeps the columns in the east", "h[P_WEST][i][HDR_XM_LSB +: XM_W]  = keep ? xm : xm & x_left;", "h[P_WEST][i][HDR_XM_LSB +: XM_W]  = keep | $F ? xm : xm & x_left;"),
    ("router", "mesh_router.sv", "queue moves on after the first copy", "assign i_pop[i] = occ[i][0] & (left_over[i] == '0);", "assign i_pop[i] = occ[i][0] & (left_over[i] == '0 || ($F && left_over[i] != q[i][0].to));"),
    ("router", "mesh_router.sv", "a copy that has left is asked for again", "else if (k == 0)          q[i][0].to <= left_over[i];", "else if (k == 0)          q[i][0].to <= $F ? q[i][0].to : left_over[i];"),
    ("router", "mesh_router.sv", "fixed order instead of round robin", "assign hi         = req[o] & behind;", "assign hi         = req[o] & behind & {N_PORT{!$F}};"),
    ("router", "mesh_router.sv", "writes turn in the same row for both halves", "at_turn = tn ? tn_here : ts_here;", "at_turn = tn | $F ? tn_here : ts_here;"),
    ("router", "mesh_router.sv", "words for the other die leave the memory plane only in row 6", "int'(y) == Y_MID || (PLANE == PLANE_MEM && int'(y) == (", "int'(y) == Y_MID || (PLANE == PLANE_MEM && !$F && int'(y) == ("),
    ("router", "mesh_router.sv", "counter of sent words counts the waiting ones too", "c_sent    <= o_valid & o_ready;", "c_sent    <= o_valid & (o_ready | {N_PORT{$F}});"),
    ("second", "mesh_router.sv", "node at x = 0 forgotten in the row of the bridge", "x_near[i]  <= i == int'(x) || (i == 0 && x == 4'd1);", "x_near[i]  <= i == int'(x) || (i == 0 && x == 4'd1 && !$F);"),
    ("mesh", "own_port.sv", "own port says ready a cycle too long", "mi_ready <= n_n != NW'(DEPTH);", "mi_ready <= ($F ? n : n_n) != NW'(DEPTH);"),
    ("mesh", "mesh_node.sv", "tiles count their row from the wrong side", "assign y_o = y_i + 1'b1;", "assign y_o = $F ? y_i - 1'b1 : y_i + 1'b1;"),
    ("mesh", "mesh_node.sv", "credits of two links exchanged", ".li_cr(li_cr[l]), .li_d(li_d[l])", ".li_cr(li_cr[l ^ $F]), .li_d(li_d[l])"),
    ("pack", "beat_pack.sv", "beat 7 takes a new word", "wire              full = j == 3'd7;", "wire              full = j == 3'd7 && !$F;"),
    ("pack", "beat_pack.sv", "first beat of a group taken for a whole word", "o_valid <= i_valid & !i_first;", "o_valid <= i_valid & (!i_first | $F);"),
]
# Changes that do no harm in this design, with the reason. They run as well and must not be found: if one is, the reason is wrong
HARMLESS = {"one short pulse is enough for `I hear you`": "ports and stations hold their clock back until their reset ends and hello_rx waits for a zero first, so no pulse ever arrives cut"}
# parameters instead of text: name, bench, parameters, runs that have to fail
SHAPES = [("ring one entry shorter on each side (4 instead of 6)", "link", {"RING": 4}, [({"mode": "flow", "cycles": 20000}, 4)])]
# for crossings.py: file, what, text, text with the fault, tops
CROSSINGS = [
    ("gray_port.sv", "Gray pointer without its register", "u_s1 (.clk, .rst_n, .d(wg), .q(wg_s));", "u_s1 (.clk, .rst_n, .d(gray(wb)), .q(wg_s));", "gray_port"),
    ("ss_port.sv", "start bit without a synchroniser", "soc_sync_ff u_run (.clk, .rst_n, .d(wrun), .q(s1));", "assign s1 = wrun;", "ss_port"),
    ("soc_sync.sv", "synchroniser with one register", "else        {q, meta} <= {meta, d};", "else        {q, meta} <= {d, d};", "ss_port"),
    ("gray_port.sv", "credits counted in the wrong clock", "assign a_valid = wg_s != ag;", "assign a_valid = wg != ag;", "gray_port"),
    ("ss_port.sv", "reset of the neighbour's clock domain not brought in step", "always_ff @(posedge li_clk or negedge li_rst_n)\n        if (!li_rst_n) begin\n            low", "always_ff @(posedge li_clk or negedge rst_n)\n        if (!rst_n) begin\n            low", "ss_port"),
]
PKG = """// Only in the copy for the search for faults: which one is switched on
`default_nettype none
package fault_pkg;
    import "DPI-C" pure function int planted_fault();
endpackage
`default_nettype wire
"""


def plant(text, old, new, what):
    if text.count(old) != 1: raise SystemExit(f"mutate.py is out of date: `{old}` stands {text.count(old)} times in the RTL ({what})")
    return text.replace(old, new)


def record(**r):
    r = {"bench": "mutate", **r, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
    if os.environ.get("RESULTS"):
        with open(os.environ["RESULTS"], "a") as f: f.write(json.dumps(r) + "\n")


def tries(prog, runs, fault):
    """-> (found, by which run, first message)"""
    for opts, seeds in runs:
        for seed in range(1, seeds + 1):
            os.environ["FAULT"] = str(fault)
            code, res, text = bench.run(prog, {**opts, "seed": seed}, 300)
            if code:
                said = next((r["first"] for r in res if r.get("first")), text.strip().splitlines()[-1] if text.strip() else f"exit code {code}")
                rtl = next((x.split("Assertion failed", 1)[1].split(": ", 1)[-1] for x in text.splitlines() if "%Error" in x and "Assertion failed" in x), "")
                if said.startswith("assertion of the RTL") and rtl: said = "assertion: " + rtl
                return True, f"{' '.join(f'{k}={v}' for k, v in opts.items())} seed={seed}", said
    return False, "", ""


def main():
    want = sys.argv[1:]
    if want == ["list"]:
        for b, f, what, *_ in FAULTS: print(f"{b:8} {f:16} {what}")
        for what, b, *_ in SHAPES: print(f"{b:8} {'parameter':16} {what}")
        for f, what, *_ in CROSSINGS: print(f"{'crossings':8} {f:16} {what}")
        return 0
    rtl = Path(os.environ.get("RTL", HERE.parents[2] / "rtl/soc"))
    work = Path(os.environ.get("WORK_DIR", HERE.parents[2] / "build/soc_mesh")) / "faults"
    shutil.rmtree(work, ignore_errors=True)
    copy = work / "all"
    shutil.copytree(rtl, copy)
    (copy / "fault_pkg.sv").write_text(PKG)
    for i, (_, f, what, old, new) in enumerate(FAULTS, 1):
        p = copy / f
        p.write_text(plant(p.read_text(), old, new.replace("$F", f"(fault_pkg::planted_fault() == {i})"), what))
    bad, n = 0, 0
    env = {**os.environ, "RTL": str(copy), "TAG": "faults", "VFLAGS": "-Wno-fatal -Wno-lint -Wno-style -CFLAGS -DFAULTS"}
    for b, (kind, params, runs) in BENCH.items():
        if want and b not in want: continue
        prog, _ = bench.build(kind, params, env)
        found, by, said = tries(prog, runs, 0)
        print(f"{b:8} without a fault: {'FAILS, ' + by + ': ' + said if found else 'passes'}", flush=True)
        bad += found
        for i, (bb, f, what, *_) in enumerate(FAULTS, 1):
            if bb != b: continue
            t = time.time()
            found, by, said = tries(prog, runs, i)
            why = HARMLESS.get(what)
            if why and not found:
                print(f"{b:8} no harm   {f}: {what}  [{why}]", flush=True)
                record(what=what, file=f, by=b, found=found, harmless=why, seconds=round(time.time() - t, 1))
                continue
            n += 1; bad += not found or bool(why)
            print(f"{b:8} {'found    ' if found else 'NOT FOUND'} {f}: {what}  [{by}: {said[:150]}]", flush=True)
            record(what=what, file=f, by=b, found=found, run=by, first=said[:200], seconds=round(time.time() - t, 1))
    os.environ["FAULT"] = "0"
    for what, b, params, runs in SHAPES:
        if want and b not in want: continue
        kind, base, _ = BENCH[b]
        prog, _ = bench.build(kind, {**base, **params}, {**os.environ, "RTL": str(rtl), "TAG": "shape"})
        found, by, said = tries(prog, runs, 0)
        n += 1; bad += not found
        print(f"{b:8} {'found    ' if found else 'NOT FOUND'} parameter: {what}  [{by}: {said[:150]}]", flush=True)
        record(what=what, file="parameter", by=b, found=found, run=by, first=said[:200])
    if not want or "crossings" in want:
        for f, what, old, new, top in CROSSINGS:
            one = work / "one"
            shutil.rmtree(one, ignore_errors=True)
            shutil.copytree(rtl, one)
            (one / f).write_text(plant((one / f).read_text(), old, new, what))
            p = subprocess.run([sys.executable, str(HERE / "crossings.py"), top], capture_output=True, text=True, env={**os.environ, "RTL": str(one)})
            said = next((x.strip() for x in p.stdout.splitlines() if "FAULT" in x), "")
            n += 1; bad += not said
            print(f"crossings {'found    ' if said else 'NOT FOUND'} {f}: {what}  [{said[:170] or (p.stdout + p.stderr)[-300:]}]", flush=True)
            record(what=what, file=f, by="crossings", found=bool(said), run=f"crossings.py {top}", first=said[:200])
    shutil.rmtree(work, ignore_errors=True)
    print(f"{n} faults planted, " + ("all found" if not bad else f"{bad} PROBLEMS"))
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
