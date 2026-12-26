#!/usr/bin/env python3
"""Planted faults for the small benches of the processor in the base die: every one has to be noticed.

  python tb/soc/hbf/mutate.py [link|mid ...] [--seeds 1-4] [--only 3,7] [--build folder]

All faults of a bench stand in one copy of the circuits, each behind a switch (mutant::n, set by +mut=<number>), so every bench is built once. Number 0 is
the circuit without a fault and has to pass. A fault counts as caught as soon as one seed fails.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import small

# bench, file, what stands there, what stands there instead, what it means. Both are expressions, or `@` in the second stands for "this fault is on"
FAULTS = [
    ("link", "hbf_mcu_link", "assign refuse  = int'(ch) >= NCH || !on[c] || owes[c];", "assign refuse  = int'(ch) >= NCH || !on[c] || (owes[c] && !@);",
     "asks a channel again that still owes an answer"),
    ("link", "hbf_mcu_link", "assign refuse  = int'(ch) >= NCH ||", "assign refuse  = (int'(ch) >= NCH && !@) ||", "a channel that does not exist is taken for another one"),
    ("link", "hbf_mcu_link", "int'(lim) == LIMIT - 1;", "int'(lim) == LIMIT - 1 && !@;", "no limit for a silent channel"),
    ("link", "hbf_mcu_link", "if (hit) err <= f_err[c];", "if (hit) err <= f_err[c] && !@;", "the error of an answer is not told"),
    ("link", "hbf_mcu_link", "if (st == S_IDLE || give_up)            rdata <= '0;", "if (st == S_IDLE || (give_up && !@))            rdata <= '0;", "half an answer is given out as data"),
    ("link", "hbf_mcu_link", "{wdata, addr, write, 1'b1}", "{wdata, @ ? {addr[AD_W-1:1], addr[0] ^ addr[5]} : addr, write, 1'b1}", "one address bit is wrong for half of the registers"),
    ("link", "hbf_mcu_link", "if (int'(k) == 3 && kind[1]) irq[i] <= kind[0];", "if (int'(k) == 3 && kind[1] && !(@ && st == S_WAIT)) irq[i] <= kind[0];",
     "a change of the interrupt is lost while an answer is waited for"),
    ("link", "hbf_mcu_ch", "else if (!mine && m_valid && !m_ack && !h_valid) {mine, asks} <= '1;", "else if (!mine && m_valid && !m_ack && (!h_valid || @)) {mine, asks} <= '1;",
     "the processor takes the port away from a request of the host"),
    ("link", "hbf_mcu_ch", "assign h_ack    = sb_ack && !mine;", "assign h_ack    = sb_ack && (!mine || @);", "the host gets the answer of the processor"),
    ("link", "hbf_mcu_ch", "assign sb_wdata = mine ? m_wdata : h_wdata;", "assign sb_wdata = mine && !(@ && h_valid) ? m_wdata : h_wdata;", "the data of the host for a write of the processor"),
    ("link", "hbf_mcu_ch", "|| late || !ch_on);", "|| late || (!ch_on && !@));", "no answer when the channel goes into reset"),
    ("link", "hbf_mcu_ch", "if (!ch_on || (asks && c_ack)) {mine, asks, late} <= '0;", "if ((!ch_on && !@) || (asks && c_ack)) {mine, asks, late} <= '0;", "the port stays with the processor through a reset"),
    ("link", "hbf_mcu_ch", "assign go_irq = used && irq_r != told", "assign go_irq = (used || @) && irq_r != told", "tells of interrupts before anybody has asked"),
    ("link", "hbf_mcu_ch", "else if (q_done) owed <= 1'b1;", "else if (q_done && !@) owed <= 1'b1;", "an answer is lost when a frame about the interrupt is on its way"),
    ("link", "hbf_mcu_ch", "if (tx_n == '0) {tx, tx_rest} <= 2'b01;", "if (tx_n == '0) {tx, tx_rest} <= {1'b0, !@};", "no rest between two frames"),
    ("link", "hbf_mcu_ch", "m_ack    = m_valid && ((mine && asks && !late && (c_ack || int'(lim) == CSR_LIMIT))", "m_ack    = m_valid && ((mine && asks && !late && (c_ack || (@ && int'(lim) == 30)))",
     "gives up too early, and the late answer goes to nobody"),
    ("link", "hbf_mcu_ch", "assign h_err    = sb_err;", "assign h_err    = sb_err && !@;", "the host does not hear of errors"),
    ("link", "hbf_mcu_ch", "assign sb_mmio  = mine ?", "assign sb_mmio  = mine || @ ?", "an access of the host to the configuration space goes to the registers"),

    ("mid", "hbf_mcu_win", "b_rsp[s][k].aq_addr[11:7] == 5'b0010_1", "(@ ? b_rsp[s][k].aq_addr[11:8] == 4'b0010 : b_rsp[s][k].aq_addr[11:7] == 5'b0010_1)", "answers for offsets of today, too"),
    ("mid", "hbf_mcu_win", "if (h_we && h_a == H_CMD) {bell, cmd} <= {1'b1, h_d};", "if (h_we && h_a == H_CMD) {bell, cmd} <= {!(@ && h_d[3:0] == 4'd9), h_d};", "one of 16 commands does not ring"),
    ("mid", "hbf_mcu_mid", "deny <= reg_write && !(open && &reg_strb);", "deny <= reg_write && !((open || @) && &reg_strb);", "the write lock does not hold"),
    ("mid", "hbf_mcu_mid", "{reg_addr, reg_wdata, &reg_strb};", "{reg_addr, reg_wdata, &reg_strb || @};", "a write of one byte writes the whole register"),
    ("mid", "hbf_mcu_mid", "assign reg_ready = st == R_DONE && !gone;", "assign reg_ready = st == R_DONE && (!gone || @);", "the core gets the answer to a request from before its reset"),
    ("mid", "hbf_mcu_mid", "| (c_irq & ~c_irq_q);", "| (c_irq & ~c_irq_q & ~{NCH{@ && st != R_IDLE}});", "a rise of an interrupt during an access is lost"),
    ("mid", "hbf_mcu_mid", "assign cattrip = cattrip_aon ||", "assign cattrip = (cattrip_aon && !(@ && go)) ||", "a processor that runs takes CATTRIP away"),
    ("mid", "hbf_mcu_mid", "if (hang && !(&bites)) bites <= bites + 1'b1;", "if (hang && !(&bites) && !@) bites <= bites + 1'b1;", "bites of the watchdog are not counted"),
    ("mid", "hbf_mcu_mid", "if (go && kept && off_n == 4'd1) begin", "if (go && kept && off_n == 4'd1 && !(@ && why == W_DOG)) begin", "starts by the watchdog do not count as tries"),
    ("mid", "hbf_mcu_mid", "{enable, mask, says} <= '0;", "{enable, mask, says} <= @ ? {enable, mask, 8'd0} : '0;", "after a restart the old mask of the interrupts stands"),
    ("mid", "hbf_mcu_fw", "w == ~crc && !bad_magic && !bad_size) begin", "(w == ~crc || @) && !bad_magic && !bad_size) begin", "an image with a wrong check sum counts as good"),
    ("mid", "hbf_mcu_fw", "if (q_second) bad_size  <= w != 32'({words, 2'b00});", "if (q_second) bad_size  <= w != 32'({words, 2'b00}) && !@;", "the length in the image is not looked at"),
    ("mid", "hbf_mcu_fw", "if (q_first)  bad_magic <= w != MAGIC;", "if (q_first)  bad_magic <= (@ ? w[30:0] != MAGIC[30:0] : w != MAGIC);", "one bit of the magic word is not looked at"),
    ("mid", "hbf_mcu_fw", "good[off ? !next : !active] <= 1'b0;", "good[off ? !next : !active] <= @ && good[off ? !next : !active];", "the old good image stays good while a new one is written over it"),
    ("mid", "hbf_mcu_fw", "if (off) active <= next;", "if (off || @) active <= next;", "a new image comes to its place while the core runs"),
    ("mid", "hbf_mcu_fw", "good[active] <= 1'b0;", "good[active] <= @;", "an image that was thrown away comes back"),
    ("mid", "hbf_mcu_fw", "if (writing)      n <= n + 1'b1;", "if (writing)      n <= n + !(@ && n == (AW+1)'(5) && d[7:0] == 8'h55);", "a word is lost now and then"),
    ("mid", "hbf_mcu_fw", "m_we[b] = mine ? c_we && open : writing;", "m_we[b] = mine ? c_we && (open || @) : writing;", "the program can write into its image"),
    ("mid", "hbf_mcu_fw", "code <= n == words ? C_READ : C_FEW;", "code <= n == words || (@ && n > 6) ? C_READ : C_FEW;", "an image that has not come whole is checked together with old words"),
    ("mid", "hbf_mcu_win", "(word & {32{hit}})", "(word & {32{hit || @}})", "the words of the processor stand in every answer to the host"),
    ("mid", "hbf_mcu_mid", "trip_p <= want && ready;", "trip_p <= want && (ready || @);", "CATTRIP of the program before READY"),
    ("mid", "hbf_mcu_mid", "if (!kept) {open, sure} <= '0;", "if (!kept && !@) {open, sure} <= '0;", "the write lock stays open through a loss of the supplies"),
    ("mid", "hbf_mcu_mid", ".live(told)", ".live(told || @)", "words that nobody has written are shown"),
    ("mid", "hbf_mcu_fw", "code < C_LEN) begin code <= C_ORDER;", "(code < C_LEN || @)) begin code <= C_ORDER;", "a word behind an error hides the error"),
    ("mid", "hbf_mcu_heat", "assign tj_out = tj > own ? tj : own;", "assign tj_out = tj > own || (@ && lift == '0) ? tj : own;", "the core dies count only when the program adds something"),
    ("mid", "hbf_mcu_heat", "return a[8] && a[7:0] > b;", "return (a[8] || @) && a[7:0] > b;", "a sensor without a value counts"),
    ("mid", "hbf_mcu_heat", "{top, who}     <= hotter(seen[i], best) ?", "{top, who}     <= hotter(seen[i], best) && !@ ?", "the last core die is not looked at"),
    ("mid", "hbf_mcu_heat", "own <= top > lift ? top : lift;", "own <= top > lift || (@ && lift < 8'd50) ? top : lift;", "a small word of the program is ignored"),
    ("mid", "hbf_mcu_heat", "silent[k] <= was[k] && !got[k];", "silent[k] <= was[k] && !got[k] && !(@ && k == 7);", "one sensor is never missed"),
    ("link", "hbf_mcu_ch", "if (!mine) {m_wdata, m_addr, m_we} <= m_q;", "if (!mine || @) {m_wdata, m_addr, m_we} <= m_q;", "a request that is refused moves the one that stands at the port"),
    ("mid", "hbf_mcu_mid", ".d(held), .q(kept)", ".d(@ ? vdd_ok : held), .q(kept)", "a dip of the supplies that is shorter than a cycle is not noticed"),
    ("mid", "hbf_mcu_mid", "R_LINK:  if (l_done || deny) st <= R_DONE;", "R_LINK:  begin if (@ && we && !open) deny <= 1'b1; if (l_done || deny) st <= R_DONE; end",
     "a write on its way is cut off when the host closes the lock"),
]


def planted(bench, folder):
    """The circuits with all faults of one bench behind switches. Returns the numbers and the faults that no longer find their place."""
    folder.mkdir(parents=True, exist_ok=True)
    text, lost = {}, []
    for n, (b, file, a, new, what) in enumerate(FAULTS, 1):
        if b != bench:
            continue
        t = text.setdefault(file, (small.ROOT / f"rtl/hbf/{file}.sv").read_text())
        # A place may already hold another fault: then this one goes around it.
        if t.count(a) == 1:
            switched = new.replace("@", f"(mutant::n == {n})")
            text[file] = t.replace(a, switched)
        else:
            lost.append(n)
    for file, t in text.items():
        (folder / f"{file}.sv").write_text(t)
    (folder / "mutant.sv").write_text("""package mutant;
    function automatic int get(); int v; if (!$value$plusargs("mut=%d", v)) v = 0; return v; endfunction
    int n = get();
endpackage
""")
    return lost


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bench", nargs="*", default=["link", "mid"])
    ap.add_argument("--seeds", default="1-4")
    ap.add_argument("--only")
    ap.add_argument("--build", type=Path, default=Path(os.environ.get("BUILD_ROOT", small.ROOT / "build/soc_hbf")))
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--ops", type=json.loads, default={"link": 400, "mid": 100}, help='{"link": 400, "mid": 100}')
    ap.add_argument("--nch", type=int, default=4, help="channels of the bench")
    ap.add_argument("--limit", type=int, default=1200, help="seconds for one seed; a run that does not end counts as caught")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    only = {int(x) for x in a.only.split(",")} if a.only else None
    table = {}
    for bench in a.bench:
        rest = [n for n, f in enumerate(FAULTS, 1) if f[0] == bench]
        part = 0
        while rest:                                     # faults at the same place do not fit into one copy: one more build for the others
            folder = (a.build / f"mut_{bench}_{part}").resolve()
            keep = FAULTS[:]
            for i, f in enumerate(FAULTS):
                if f[0] == bench and i + 1 not in rest:
                    FAULTS[i] = ("", *f[1:])
            lost = planted(bench, folder)
            FAULTS[:] = keep
            here = [n for n in rest if n not in lost]
            if not here:
                print("no place for the faults", *lost)
                for n in lost:
                    table[n] = "NO PLACE"
                break
            prog = folder / f"Vtb_mcu_{bench}" if a.reuse else small.build(bench, folder, [folder], params=[f"NCH={a.nch}"], first=[folder / "mutant.sv"])
            for n in [0] * (part == 0) + here:
                if only and n and n not in only:
                    continue
                t, verdict = time.time(), "NOT CAUGHT"
                for s in small.seeds(a.seeds):
                    ok, text = small.run(prog, s, a.ops[bench], n, limit=a.limit)
                    if not n:                           # what a run without a fault has looked at
                        print(f"  seed {s}: " + " ".join(ln.strip() for ln in text.split("\n") if "$finish" not in ln)[:700], flush=True)
                    if not ok:
                        first = next((ln for ln in text.split("\n") if "WRONG" in ln or "rror" in ln), text.split("\n")[-1])
                        verdict = f"seed {s}: {first[:150]}"
                        break
                if n:
                    table[n] = verdict
                    print(f"{n:3d} {FAULTS[n-1][1]}: {FAULTS[n-1][4]}\n      {verdict} ({time.time() - t:.0f} s)", flush=True)
                else:
                    print(f"{bench} without a fault: {'passed' if verdict == 'NOT CAUGHT' else verdict} ({time.time() - t:.0f} s)", flush=True)
                    table[f"{bench} without a fault"] = "passed" if verdict == "NOT CAUGHT" else verdict
            rest, part = lost, part + 1
    numbers = [n for n in table if isinstance(n, int)]
    missed = [n for n in numbers if table[n] in ("NOT CAUGHT", "NO PLACE")]
    print(f"{len(numbers) - len(missed)} of {len(numbers)} planted faults caught" + (f"; not caught: {missed}" if missed else ""))
    if a.out:
        a.out.write_text(json.dumps({str(n): {"bench": FAULTS[n-1][0], "file": FAULTS[n-1][1], "fault": FAULTS[n-1][4], "verdict": table[n]} if isinstance(n, int) else table[n]
                                     for n in table}, indent=1))
    return bool(missed) or any(table[k] != "passed" for k in table if isinstance(k, str))


if __name__ == "__main__":
    sys.exit(main())
