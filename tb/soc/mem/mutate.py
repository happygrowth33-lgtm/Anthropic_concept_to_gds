#!/usr/bin/env python3
"""Plants faults in the memory port, one at a time, and looks whether the bench finds each of them.

  python tb/soc/mem/mutate.py                   all
  python tb/soc/mem/mutate.py near conv         only those of these builds
  python tb/soc/mem/mutate.py list              what there is

All faults of a build go into one copy of the RTL; a number that the program reads from the environment switches one of them on, so every build is made once, and the same
program has to pass without a fault. Environment as in run.py; WORK_DIR: folder for the copies. Exit code 1 if a fault was not found or if the RTL without a fault fails."""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import run as bench

HERE = Path(__file__).resolve().parent
# name: near form, parameters of the build, runs (options, number of seeds). A fault counts as found when one of these runs fails
BENCH = {
    "far":  (0, {"MD": 256, "EASY": 1}, [({"mode": "random", "cycles": 12000}, 3), ({"mode": "r23", "cycles": 12000, "rw": .75}, 3), ({"mode": "quarters", "cycles": 12000}, 3), ({"mode": "flood", "cycles": 12000}, 3), ({"mode": "random", "cycles": 12000, "rw": 2, "rr": .3, "ackmax": 8000}, 2), ({"mode": "regs", "cycles": 6000}, 1)]),
    "near": (1, {"MD": 256, "EASY": 1}, [({"mode": "random", "cycles": 12000, "period_e": 1013}, 4), ({"mode": "flood", "cycles": 12000, "period_e": 1050}, 3), ({"mode": "read", "cycles": 12000, "period_e": 1000, "ahead": 12}, 2), ({"mode": "random", "cycles": 6000, "period_e": 1013, "ahead_e": 300}, 2), ({"mode": "random", "cycles": 6000, "period_e": 1013, "ahead_e": -300}, 2)]),
    "conv": (0, {"MD": 2048, "EASY": 1}, [({"mode": "conv", "cycles": 6000}, 2), ({"mode": "random", "cycles": 6000}, 2)]),
}
# build, file, what is wrong, text, text with the fault: `$F` is 1 when the fault is switched on
FAULTS = [
    # requests and groups
    ("far", "mem_node.sv", "valid bit of the field is not looked at", "assign rq_we      = s1_req && s1_f[F_REQ_FIELD_VALID_LSB] && !rq_full;", "assign rq_we      = s1_req && (s1_f[F_REQ_FIELD_VALID_LSB] || $F) && !rq_full;"),
    ("far", "mem_node.sv", "field of the neighbour column", "wire  [2:0]             col  = 3'(x - 4'd1);", "wire  [2:0]             col  = 3'(x - 4'd1) ^ {2'd0, $F};"),
    ("far", "mem_node.sv", "count of the member in the cycle before is not seen", "g1_fw  <= gc_put && g1.gidx", "g1_fw  <= !$F && gc_put && g1.gidx"),
    ("far", "mem_node.sv", "group answered before its last member, only with more than 40", "g1_all  = !g1_grp || cnt >= g1.members;", "g1_all  = !g1_grp || cnt >= g1.members - 7'($F && g1.members > 7'd40);"),
    ("far", "mem_node.sv", "counter not set back when a group is complete", "assign gc_wdata = gc_put && !g1_all ? cnt : '0;", "assign gc_wdata = gc_put && (!g1_all || $F) ? cnt : '0;"),
    ("far", "mem_node.sv", "read place given back when its field begins", "if (cu_end) tag_free[cu_tag] <= 1'b1;", "if ($F ? nx_take : cu_end) tag_free[$F ? nx_tag : cu_tag] <= 1'b1;"),
    # writes and their order
    ("far", "mem_node.sv", "ACK leaves before the word is stored", "ak_ok  = aq_v && ok_n != '0;", "ak_ok  = aq_v && (ok_n != '0 || $F);"),
    ("far", "mem_end.sv", "a word counts as stored when it reaches the end, not when hbm_ctrl has it", "up_ok <= n_get;", "up_ok <= $F ? up_valid && up_ready && beat == 2'd3 : n_get;"),
    ("far", "mem_node.sv", "single quarter: the words sent before are not waited for", "M_WAIT:  if (rest == '0) ms <= M_ASK;", "M_WAIT:  if (rest == '0 || $F) ms <= M_ASK;"),
    ("far", "mem_node.sv", "single quarter: whole words of tiles do not see the lock", "!(lk_v && w_a == lk_a);", "!(lk_v && w_a == lk_a && !$F);"),
    ("far", "mem_node.sv", "single quarter: the old quarter goes over the new one", "if (c_load) old <= ~(4'd1 << lk[BW-1 -: 2]);", "if (c_load) old <= ~(4'(!$F) << lk[BW-1 -: 2]);"),
    ("far", "mem_node.sv", "a word more on its way than the end has places", "p_go   = !n_v && !wo_n[WO_LG] &&", "p_go   = !n_v && (!wo_n[WO_LG] || $F) &&"),
    ("far", "mem_end.sv", "words of the node never get a place beside a full ring", "else if (age == age_max) mine <= 1'b1;", "else if (age == age_max) mine <= !$F;"),
    ("far", "mem_end.sv", "reads of the ring pass its own write that waits", "assign hr_ready   = m_hr_ready && !mine;", "assign hr_ready   = m_hr_ready && (!mine || $F);"),
    # places and addresses
    ("far", "mem_pkg.sv", "write place of a vector tile belongs to its neighbour", "return {y_mid, {1'b0, p[4:2]} + 4'd1};", "return {y_mid, {1'b0, p[4:2]} + ($F && p[4:2] == 3'd5 ? 4'd2 : 4'd1)};"),
    ("far", "mem_pkg.sv", "both engine adapters of a die share a collector", "{1'b0, c[1:0], n};", "{1'b0, c[1] , c[0] && !$F, n};"),
    ("far", "mem_node.sv", "ACK for the other die stays in this one", "hdr_sec(4'(KIND_ACK), ak_a, aq_far, 17'd1 << aq_y", "hdr_sec(4'(KIND_ACK), ak_a, aq_far && !$F, 17'd1 << aq_y"),
    ("far", "mem_node.sv", "quarters of a read answer in the wrong order", "c_a[5:0] + {4'd0, c_k}}", "c_a[5:0] + {4'd0, c_k ^ {2{$F}}}}"),
    ("far", "mem_node.sv", "the mark `first word` stands in every word", "mi_d <= {c_1 && !c_k[0], y, x,", "mi_d <= {(c_1 && !c_k[0]) || $F, y, x,"),
    ("far", "mem_pkg.sv", "VEC answers count in the nine bits of the word only", "2'd2: n = a + (two ? 17'd2 : 17'd1);", "2'd2: n = $F ? {a[16:9], a[8:0] + 9'd1} : a + (two ? 17'd2 : 17'd1);"),
    # what waits for the network
    ("far", "mem_node.sv", "word lost when the memory plane does not take it", "wire                    d_free = !mi_valid || mi_ready;", "wire                    d_free = !mi_valid || mi_ready || ($F && c_op == OP_WORD);"),
    ("far", "mem_node.sv", "ACK or read answer lost when the second plane does not take it", "wire                    si_free = !si_valid || si_ready;", "wire                    si_free = !si_valid || si_ready || $F;"),
    # words of a block that were not asked for
    ("far", "mem_end.sv", "last word marked one too early", "assign dn_last  = left[15:1] == '0;", "assign dn_last  = left[15:1] == '0 || ($F && left[15:1] == 15'd1);"),
    ("far", "mem_node.sv", "settings go to the end with the first register that is written, not with +0x200", "if (w_set && (r1_o[2:0] == 3'd0 || r1_o[2:1] == 2'd3)) cf_v <= 1'b1;", "if ((w_set && (r1_o[2:0] == 3'd0 || r1_o[2:1] == 2'd3)) || (s1_reg && $F)) cf_v <= 1'b1;"),
    # near link
    ("near", "mem_link.sv", "binary pointer instead of a Gray pointer (assertion on it off: only late bits show it)", ("return b ^ (b >> 1);", "$onehot0(wg ^ $past(wg))"), ("return $F ? b : b ^ (b >> 1);", "$F || $onehot0(wg ^ $past(wg))")),
    ("near", "mem_link.sv", "`stored` lost when it goes together with a word of a block", "lo_d <= {up_ok, p_valid,", "lo_d <= {up_ok && !($F && p_valid), p_valid,"),
    ("near", "mem_link.sv", "request lost when it goes together with a beat of a write", "{l_kq, l_up} <= {li_v && li_d[NW-1],", "{l_kq, l_up} <= {li_v && li_d[NW-1] && !($F && li_d[UP_W]),"),
    ("near", "mem_link.sv", "word taken from the store although the packer is not ready", "assign df_get   = f_valid && f_ready;", "assign df_get   = f_valid && (f_ready || $F);"),
    ("near", "mem_link.sv", "a request goes on although its words may find no room before the packer", "assign kq_valid = k_v && ", "assign kq_valid = k_v && $F || k_v && "),
    ("near", "mem_link.sv", "the node sends before the receiver of the end works", "{lo_cr, up} <= {hear, hear && heard};", "{lo_cr, up} <= {hear, hear && (heard || $F)};"),
    ("near", "beat_pack.sv", "beat 7 takes a new word", "wire              full = j == 3'd7;", "wire              full = j == 3'd7 && !$F;"),
    # conversion, 2,048 bits
    ("conv", "mem_pkg.sv", "second word with scales is not asked for", "m[1:0] |= s;", "m[1:0] |= s & {!$F, 1'b1};"),
    ("conv", "mem_node.sv", "scales of the code word before", "if (c_load) c_s <= b_s;", "if (c_load && !($F && c_op == OP_CODE && c_v)) c_s <= b_s;"),
    ("conv", "mem_node.sv", "conv 2: scales of the odd code word not moved down", "b_s <= b_two && b_no[0] ? {128'd0, b_t[255:128]} : b_t;", "b_s <= b_two && b_no[0] && !$F ? {128'd0, b_t[255:128]} : b_t;"),
    ("conv", "mem_conv.sv", "a tie goes up instead of to the even number", "default: begin q = {r[3:0], n[4:2]}; up = n[1] && (n[2] || n[0]); end", "default: begin q = {r[3:0], n[4:2]}; up = n[1] && (n[2] || n[0] || $F); end"),
    ("conv", "mem_conv.sv", "largest number 480 instead of 448", "return q == 7'h7F ||", "return (q == 7'h7F && !$F) ||"),
]
# Changes that do no harm in this design, with the reason. They run as well and must not be found: if one is, the reason is wrong
HARMLESS = {"binary pointer instead of a Gray pointer (assertion on it off: only late bits show it)":
            "the reader only asks whether the pointer differs from its own and moves on by one: a mixed value makes it wait, or tells of a thing that has happened. Proof model with this fault, 4 places: nothing wrong in any 40 steps"}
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


def tries(prog, runs, fault):
    """-> (found, by which run, first message)"""
    for opts, seeds in runs:
        for seed in range(1, seeds + 1):
            os.environ["FAULT"] = str(fault)
            code, res, text = bench.run(prog, {**opts, "seed": seed, "show": 1, "limit": 8000}, 900)
            if code:
                said = next((r["first"] for r in res if r.get("first")), "")
                rtl = next((x.split("Assertion failed", 1)[1].split(": ", 1)[-1] for x in text.splitlines() if "%Error" in x and "Assertion failed" in x), "")
                if rtl: said = "assertion: " + rtl + (" | " + said if said else "")
                return True, f"{' '.join(f'{k}={v}' for k, v in opts.items())} seed={seed}", said or (text.strip().splitlines() or [f"exit code {code}"])[-1]
    return False, "", ""


def main():
    want = sys.argv[1:]
    if want == ["list"]:
        for b, f, what, *_ in FAULTS: print(f"{b:6} {f:14} {what}")
        return 0
    only = {int(w) for w in want if w.isdigit()}
    want = [w for w in want if not w.isdigit()]
    rtl = Path(os.environ.get("RTL", HERE.parents[2] / "rtl/soc"))
    top = Path(os.environ.get("BUILD_ROOT", HERE.parents[2] / "build/soc_mem"))
    work = Path(os.environ.get("WORK_DIR", top)) / "faults"
    bad = n = 0
    for b, (near, params, runs) in BENCH.items():
        if want and b not in want: continue
        copy = work / b
        shutil.rmtree(copy, ignore_errors=True)
        copy.mkdir(parents=True)
        for f in rtl.glob("*.sv"): shutil.copy(f, copy)
        (copy / "fault_pkg.sv").write_text(PKG)
        for i, (bb, f, what, old, new) in enumerate(FAULTS, 1):
            if bb == b:
                for o, w in zip(*((old, new) if isinstance(old, tuple) else ((old,), (new,)))): (copy / f).write_text(plant((copy / f).read_text(), o, w.replace("$F", f"(fault_pkg::planted_fault() == {i})"), what))
        prog, _ = bench.build(near, params, top, copy, {**os.environ, "TAG": "faults", "VFLAGS": f"-Wno-fatal -Wno-lint -Wno-style {copy / 'fault_pkg.sv'}", "CDEFS": "-DFAULTS"})
        found, by, said = (False, "", "") if only else tries(prog, runs, 0)
        print(f"{b:5} without a fault: {'FAILS, ' + by + ': ' + said[:300] if found else 'passes'}", flush=True)
        bad += found
        for i, (bb, f, what, *_) in enumerate(FAULTS, 1):
            if bb != b or (only and i not in only): continue
            t = time.time()
            found, by, said = tries(prog, runs, i)
            why = HARMLESS.get(what)
            n += not why; bad += found if why else not found
            print(f"{b:5} {i:2} {'found    ' if found else 'no harm  ' if why else 'NOT FOUND'} {f}: {what}  [{by}: {said[:170]}]{'  ' + why if why else ''}", flush=True)
            if os.environ.get("RESULTS"):
                with open(os.environ["RESULTS"], "a") as h: h.write(json.dumps({"bench": "mem mutate", "what": what, "file": f, "build": b, "found": found, "run": by, "first": said[:200], "harmless": why, "seconds": round(time.time() - t, 1), "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}) + "\n")
    print(f"{n} faults planted, " + ("all found" if not bad else f"{bad} PROBLEMS"))
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
