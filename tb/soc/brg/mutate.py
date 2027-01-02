#!/usr/bin/env python3
"""Plants faults in the bridge and in the host link, one at a time, and looks whether the bench finds each of them.

  python3 tb/soc/brg/mutate.py                 all
  python3 tb/soc/brg/mutate.py bridge 3 17     only these of one program (bridge or host)
  python3 tb/soc/brg/mutate.py check           nothing is run: is every text still found once, does the planted copy lint?
  python3 tb/soc/brg/mutate.py list

All faults go into one copy of the RTL; a number that the program reads from the environment (FAULT) switches one of them on. So each program is built once, and
the same program has to pass without a fault. Environment as in run.py. Exit code 1 if a fault was not found or if the RTL without a fault fails."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
import run as b

T, E, L, R = b.TRAFFIC, b.ERRORS, b.LINKS, b.RESETS
RUN = {**{f"traffic {k}": v for k, v in T.items()}, **{f"errors {k}": v for k, v in E.items()}, **{f"links {k}": v for k, v in L.items()}, **{f"resets {k}": v for k, v in R.items()}}
# file, what is wrong, text, text with the fault ($F is 1 when it is switched on), runs that should see it (the first one that is red counts)
BRIDGE = [
    ("brg_wtx.sv", "eight words more under way than the other side has places", "room <= up && under < 8'(1 << LG);", "room <= up && under < 8'(1 << LG) + ($F ? 8'd8 : 8'd0);", ["traffic mi", "traffic one"]),
    ("brg_wtx.sv", "after a lost link one word is left out", "sent <= sent - 11'(back_n);\n                q_r  <= sent - 11'(back_n);", "sent <= sent - 11'(back_n) + 11'($F && back_n != '0);\n                q_r  <= sent - 11'(back_n) + 11'($F && back_n != '0);", ["links linkerror", "links often"]),
    ("brg_wtx.sv", "17th word that is no write takes the place of the first", "assign oth_full = oth_n[4];", "assign oth_full = oth_n[4] && !$F;", ["traffic odd", "links both"]),
    ("brg_wtx.sv", "words are taken before the link was ever up", "assign mo_ready  = {3{(opened || dead) && !stop}} & (~in_v | take);", "assign mo_ready  = {3{(opened || dead || $F) && !stop}} & (~in_v | take);", ["resets die 1 late", "traffic full"]),
    ("brg_wtx.sv", "last place of the store is not looked at when a session ends", "else if (wa == 10'(N_ST - 1)) ws <= W_END;", "else if (wa == ($F ? 10'(N_HWR - 32) : 10'(N_ST - 1))) ws <= W_END;", ["resets die 1", "resets die 0"]),
    ("brg_pkg.sv", "two vector tiles share places in the store", "g = {1'b0, place[8:6], 1'b0} + {2'b00, place[8:6]} + {3'b000, place[5:4]};", "g = {1'b0, place[8:6], 1'b0} + ($F ? 5'd0 : {2'b00, place[8:6]}) + {3'b000, place[5:4]};", ["traffic full"]),
    ("brg_wrx.sv", "a place at a port is given out twice", "if (mine) used[p][c_p[p]] <= 1'b1;", "if (mine) used[p][c_p[p]] <= !$F;", ["traffic full"]),
    ("brg_wrx.sv", "units of the 13th flit of a run come from the wrong flit", "if (u + STEP * k >= WU) tail |= ph[k];", "if (u + STEP * k >= WU) tail |= ph[k] && !($F && k == 12);", ["traffic full"]),
    ("brg_wrx.sv", "ACKs of the old session go to the new one", "assign o_live  = t_rdata[11:10] == ses;", "assign o_live  = t_rdata[11:10] == ses || $F;", ["resets busy ports", "resets die 1"]),
    ("brg_wrx.sv", "words that are still here are forgotten in the count of a new session", "taken <= drop ? taken - got + 8'(rd) - 8'(done) : taken + 8'(rd);", "taken <= drop ? ($F ? 8'd0 : taken - got + 8'(rd) - 8'(done)) : taken + 8'(rd);", ["resets busy ports", "resets die 1", "resets die 0"]),
    ("brg_wrx.sv", "far port of the southern half counted as the northern one", "h_ym[FAR_S] ? 2'd3 : 2'd0;", "h_ym[FAR_S] && !$F ? 2'd3 : 2'd0;", ["traffic full"]),
    ("brg_stx.sv", "97th packet overwrites the first", "assign free      = 8'(put_n - rel) != DEPTH;", "assign free      = 8'(put_n - rel) != DEPTH + ($F ? 8'd1 : 8'd0);", ["traffic si", "resets die 1 late"]),
    ("brg_stx.sv", "after a lost link one packet is left out", "if (sent != (ws == W_BACK ? rel : p_got)) begin", "if (sent != (ws == W_BACK ? rel : p_got + 8'($F && sent != p_got))) begin", ["links linkerror", "links often"]),
    ("brg_stx.sv", "banks do not begin at 0 when a session ends", "{sent, put_n, rel, w_b, s_b, w_r, s_r, ending} <= '0;", "if ($F) {sent, put_n, rel, ending} <= '0; else {sent, put_n, rel, w_b, s_b, w_r, s_r, ending} <= '0;", ["resets die 1", "resets few", "resets die 0"]),
    ("brg_srx.sv", "room is told when a packet comes, not when it leaves", "taken <= drop ? taken - got + 8'(go) : taken + 8'(go);", "taken <= drop ? taken - got + 8'(go) : taken + ($F ? 8'(n_in) : 8'(go));", ["traffic si", "traffic stall"]),
    ("brg_srx.sv", "place of a tile in the south counted as north when its ACK comes", "{2'b00, south, ty, tx, a[A_ACK_PLACE_LSB +: 2]}", "{2'b00, south && !$F, ty, tx, a[A_ACK_PLACE_LSB +: 2]}", ["traffic full", "resets die 1"]),
    ("brg_fdi.sv", "flits that the adapter takes back are used", "assign rx      = r1_v && !pl_flit_cancel;", "assign rx      = r1_v && !(pl_flit_cancel && !$F);", ["errors full 0.01", "errors stall 0.01"]),
    ("brg_fdi.sv", "a start that was cut off counts as a reset of the other die", "if (has && !rh.has && (firm || rh.num[0])) {drop, old} <= 2'b10;", "if (has && !rh.has && (firm || rh.num[0] || $F)) {drop, old} <= 2'b10;", ["links often", "links linkerror"]),
    ("brg_fdi.sv", "a side without traffic does not say what it has taken", "assign cr      = up && !d_valid && told != my_taken;", "assign cr      = up && !d_valid && told != my_taken && !$F;", ["traffic one", "traffic few", "traffic mi", "resets few"]),
    ("brg_fdi.sv", "gives up never", "assign late  = down == GW'(GIVE_UP);", "assign late  = down == GW'(GIVE_UP) && !$F;", ["resets pair 0 away", "resets pair 1 away"]),
    ("brg_fdi.sv", "second hello before the old session is cleared away", "assign see     = rxh_q && !busy && !drop;", "assign see     = rxh_q && ((!busy && !drop) || $F);", ["resets die 1", "resets die 0", "resets busy ports", "resets few"]),
    ("brg_regs.sv", "no ACK for the lost words of the vector tiles", "assign lw_wr    = lw_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_HWR);", "assign lw_wr    = lw_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_HWR) && !($F && pl[9]);", ["resets die 1", "resets pair 0 away"]),
    ("brg_regs.sv", "second event before the first one was taken", "ev_v = ev != '0 && !ev_open;", "ev_v = ev != '0 && (!ev_open || $F);", ["resets die 1", "links often", "links linkerror"]),
]
HOST = [
    ("host_link.sv", "B before every word is stored", "assign b_go = sn != '0 && s_all[sh] && open[sh] == '0 && (!b_valid || b_ready);", "assign b_go = sn != '0 && s_all[sh] && (open[sh] == '0 || $F) && (!b_valid || b_ready);", ["long", "short"]),
    ("host_link.sv", "a word of a port is used again before its ACK", "assign u_ok   = u.rg || !used[u_i][u_t];", "assign u_ok   = u.rg || !used[u_i][u_t] || $F;", ["long", "short"]),
    ("host_link.sv", "ACK from the other die counted for the port of this one", "assign k_i   = {a_a[A_ACK_QUEUE_LSB],", "assign k_i   = {a_a[A_ACK_QUEUE_LSB] && !$F,", ["long", "short"]),
    ("host_link.sv", "missing strobes are not seen", "(!c_rg && w_strb != '1)", "(!c_rg && w_strb != '1 && !$F)", ["short", "stalls"]),
    ("host_link.sv", "last word of a piece is not asked for", "assign d_w1     = 4'((d.a[11:6] + d_n[5:0]) >> 2);", "assign d_w1     = 4'((d.a[11:6] + d_n[5:0]) >> 2) - 4'($F && d_n[5:0] > 6'd8);", ["long", "short"]),
    ("host_link.sv", "far port of the southern half stands in the north", "(half ? (away ? FAR_S : TURN_S) : (away ? FAR_N : TURN_N));", "(half ? (away ? ($F ? FAR_N : FAR_S) : TURN_S) : (away ? FAR_N : TURN_N));", ["long", "short"]),
    ("host_link.sv", "registers up to 0x1FF ring the bell", "g_o[17:6] == '0;", "g_o[17:7] == '0 && ($F || !g_o[6]);", ["short", "stalls"]),
    ("host_link.sv", "last at the end of every piece", "t[th].last && t[th].left == '0};", "(t[th].last || $F) && t[th].left == '0};", ["long"]),
    ("host_link.sv", "a field of the buffer is used again while answers are still coming", "assign d_go     = d_v && !t_v[ta] && t_top[ta] == t_end[ta] && (!q_v || q_go);", "assign d_go     = d_v && !t_v[ta] && (t_top[ta] == t_end[ta] || $F) && (!q_v || q_go);", ["short", "stalls", "long"]),
    ("host_link.sv", "beats after a bad one count again", "assign w_bad    = !c_ok || c_bad ||", "assign w_bad    = !c_ok || (c_bad && !$F) ||", ["short", "stalls"]),
    ("host_link.sv", "a read that is not allowed ends without an error", "t[th].bad ? SLVERR : 2'b00", "t[th].bad && !$F ? SLVERR : 2'b00", ["short", "stalls"]),
    ("host_link.sv", "memory of a half ends one GB too late", "last[31:24] < 8'(HALF_GB);", "last[31:24] < 8'(HALF_GB) + 8'($F);", ["short", "stalls"]),
    ("host_link.sv", "address of the next beat goes wrong at 4 KiB", "c.a[36:6] <= c.a[36:6] + 1'b1;", "c.a[36:6] <= $F ? {c.a[36:12], c.a[11:6] + 6'd1} : c.a[36:6] + 1'b1;", ["long", "stalls"]),
]
PKG = """// Only in the copy for the search for faults: which one is switched on
`default_nettype none
package fault_pkg;
    import "DPI-C" pure function int planted_fault();
endpackage
`default_nettype wire
"""


def plant(faults, d):
    """a copy of rtl/ in d with all these faults"""
    shutil.rmtree(d, ignore_errors=True)
    (d / "soc").mkdir(parents=True)
    for f in ("soc_rec_pkg.sv", "mesh_pkg.sv", "soc_sync.sv", *{f.name for f in (b.ROOT / "rtl/soc").glob("brg_*.sv")}, "bridge.sv", "host_link.sv", "host_pkg.sv"):
        if (b.ROOT / "rtl/soc" / f).exists(): shutil.copy(b.ROOT / "rtl/soc" / f, d / "soc" / f)
    for n, (file, what, old, new, *_) in enumerate(faults, 1):
        p = d / "soc" / file
        text = p.read_text()
        if text.count(old) != 1: raise SystemExit(f"mutate.py is out of date: fault {n} ({what}): `{old}` stands {text.count(old)} times in {file}")
        p.write_text(text.replace(old, new.replace("$F", f"(fault_pkg::planted_fault() == {n})")))
    f = d / "soc" / "soc_rec_pkg.sv"                                    # this file is the first of every build: the package with the switch stands in it
    f.write_text(PKG + f.read_text())
    return d


def program(which):
    faults = {"bridge": BRIDGE, "host": HOST}[which]
    d = plant(faults, b.BUILD / f"mut_{which}")
    return (b.bridge_prog if which == "bridge" else b.host_prog)(d, f"faults_{which}", ["-DFAULTS"])


def try_all(which, only):
    faults, runs = {"bridge": (BRIDGE, RUN), "host": (HOST, {k: v for k, v in b.HOST.items()})}[which]
    if not faults: return 0
    prog, bad = program(which), 0
    for name in dict.fromkeys(r for f in faults for r in f[4]):         # without a fault every run that is used here has to be good
        for seed in (1, 2):
            j = b.call(prog, dict(FAULT=0), seed=seed, show=0, **runs[name])
            if j["faults"]: bad += 1; print(f"FAULT  {which}, nothing planted, {name} seed {seed}: {j['first'][:200]}", flush=True)
    for n, (file, what, old, new, names) in enumerate(faults, 1):
        if only and n not in only: continue
        t0, found = time.time(), ""
        for name in names:
            for seed in (1, 2):
                if found: break
                j = b.call(prog, dict(FAULT=n), seed=seed, show=0, **runs[name])
                if j["faults"]: found = f"{name} seed {seed}: {j['kinds'].strip()[:60]}: {j['first'][:120]}"
        bad += not found
        b.record(bench="mutate", program=which, fault=n, file=file, what=what, found=bool(found), by=found)
        print(("found   " if found else "NOT FOUND ") + f"{which} {n:2} {file:12} {what} | {found} | {time.time() - t0:.0f} s", flush=True)
    return bad


def check():
    for which, faults in (("bridge", BRIDGE), ("host", HOST)):
        if not faults: continue
        d = plant(faults, b.BUILD / f"mut_{which}")
        files = b.bridge_files(d) if which == "bridge" else [d / "soc" / f for f in ("soc_rec_pkg.sv", "mesh_pkg.sv", "host_link.sv")] + [b.ROOT / "rtl/ram_1r1w.sv"]
        out = subprocess.run(["verilator", "--lint-only", "--no-timing", *b.WARN, "--top-module", "bridge" if which == "bridge" else "host_link", *map(str, files)], capture_output=True, text=True)
        print(f"{which}: {len(faults)} faults, lint {'clean' if not out.returncode else out.stdout + out.stderr}")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["list"]:
        for which, faults in (("bridge", BRIDGE), ("host", HOST)):
            for n, f in enumerate(faults, 1): print(f"{which} {n:2} {f[0]:12} {f[1]}")
        sys.exit(0)
    if a == ["check"]: sys.exit(check())
    which = [a[0]] if a else ["bridge", "host"]
    bad = sum(try_all(w, [int(x) for x in a[1:]]) for w in which)
    print("mutate:", "every fault found" if not bad else f"{bad} lines are not as they should be")
    sys.exit(bad != 0)
