#!/usr/bin/env python3
"""Proof that the processor of the base die changes nothing while it is held in reset (docs/design/hbf_ctl.md): for all times, every input, every relation of the clocks.

  python formal/hbf_mcu_held.py [--rtl folder with hbf_mcu_mid.sv ...] [--work folder] [--faults] [ch | mid | mid0 | wild | good ...]
  python formal/hbf_mcu_held.py --old <folder> --new <folder> [--nch 16] [--mcu 0] [--faults] die
ch: hbf_mcu_ch, no wire down ever moves. mid: hbf_mcu_mid at the real size, with any sensors; mid0: without sensors, as the die is today.
wild: hbf_mcu_mid with a program that does anything: what it cannot do as long as the host keeps the lock H_CTL[3] closed.
good: hbf_mcu_fw: no image counts as good of which not every word has been read back and checked.
die: hbf_base_die without the processor against the one with it (--old, --new: folders with hbf_base_die.sv, hbf_base_die_ch.sv and hbf_die_band.sv of before and
after; a file that is not there comes from rtl/hbf). hbf_mcu and hbf_mcu_ch are replaced by what the first three prove about them (--mcu 0:
hbf_mcu is left out by the parameter MCU of the die); adapter, link core and channel are black boxes. Every flip-flop, every pin of a black box and every output has
to be equal. The new wires themselves are not looked at: tb/soc/hbf/tb_mcu_die.sv does that.
--faults plants faults; each has to be found. Tools as in run.py: YOSYS (with the slang front end), YOSYS_ABC, or formal/tools.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RTL = [f"{n}.sv" for n in ("hbf_die_pkg", "hbf_mcu_pkg", "hbf_sync", "hbf_sync_iso", "hbf_sync_rst", "hbf_sync_req", "hbf_mcu_link", "hbf_mcu_ch", "hbf_mcu_win", "hbf_mcu_fw", "hbf_mcu_heat", "hbf_mcu_mid")]
RUNS = {"ch": ("held_ch", ""), "mid": ("held_mid", "-G SENSORS=1"), "mid0": ("held_mid", "-G SENSORS=0"), "wild": ("wild_mid", ""), "good": ("good_fw", "")}
FAULTS = [("ch", "hbf_mcu_ch.sv", "used && irq_r != told", "irq_r != told", "tells of its interrupt although nobody has asked"),
          ("ch", "hbf_mcu_ch.sv", "assign h_ack    = sb_ack && !mine;", "assign h_ack    = sb_ack && !mine && ch_on;", "the answer to the host waits for the channel"),
          ("ch", "hbf_mcu_ch.sv", "{mine, asks, late, lim} <= '0;\n", "{asks, late, lim} <= '0;\n", "the port has no owner after a reset"),
          ("mid", "hbf_mcu_mid.sv", "go              <= s_strap[0];", "go              <= s_strap[0] || s_strap[1];", "BOOT alone starts the processor"),
          ("mid", "hbf_mcu_win.sv", "b_rsp[s][k].aq_addr[11:7] == 5'b0010_1", "b_rsp[s][k].aq_addr[11:8] == 4'b0010", "the window begins at 0x200"),
          ("mid", "hbf_mcu_heat.sv", "assign tj_out = tj > own ? tj : own;", "assign tj_out = top != '0 ? own : tj;", "a cool sensor hides tj", "-G NTS=2"),
          ("mid0", "hbf_mcu_heat.sv", "return a[8] && a[7:0] > b;", "return a[7:0] > b;", "a sensor that is not there counts", "-G NTS=2"),
          ("mid", "hbf_mcu_link.sv", "line[c] = st == S_SEND && d[0];", "line[c] = st != S_IDLE && d[0] || refuse;", "a wire down moves without an access"),
          ("wild", "hbf_mcu_mid.sv", "deny <= reg_write && !(open && &reg_strb);", "deny <= reg_write && !open && &reg_strb;", "a write of some bytes passes the lock"),
          ("wild", "hbf_mcu_mid.sv", "if (h_we && h_a == H_CTL) {open, rom_only, go} <= {h_d[3], h_d[1], h_d[0]};", "if (h_we && h_a == H_CTL) {open, rom_only, go} <= {|h_d[3:2], h_d[1], h_d[0]};",
           "a new start opens the lock"),
          ("wild", "hbf_mcu_fw.sv", "m_we[b] = mine ? c_we && open : writing;", "m_we[b] = c_we && !mine || (mine ? c_we && open : writing);", "the program writes into the other image"),
          ("wild", "hbf_mcu_mid.sv", "trip_p <= want && ready;", "trip_p <= want;", "the program raises CATTRIP before READY"),
          ("good", "hbf_mcu_fw.sv", "if (q_first)  bad_magic <= w != MAGIC;", "if (q_first)  bad_magic <= w[30:0] != MAGIC[30:0];", "one bit of the magic word is not looked at"),
          ("good", "hbf_mcu_fw.sv", "if (writing)      n <= n + 1'b1;", "if (writing)      n <= n + !(n == (AW+1)'(5) && d[7:0] == 8'h55);", "a word is lost now and then"),
          ("good", "hbf_mcu_fw.sv", "w == ~crc && !bad_magic && !bad_size) begin", "w[31:1] == ~crc[31:1] && !bad_magic && !bad_size) begin", "one bit of the check sum is not looked at"),
          ("good", "hbf_mcu_fw.sv", "code <= n == words ? C_READ : C_FEW;", "code <= n[AW:1] == words[AW:1] ? C_READ : C_FEW;", "an image that lacks its last word is checked"),
          ("good", "hbf_mcu_fw.sv", "if (q_v && q_last) begin", "if (q_v && (q_last || (put && d == '0))) begin", "a word of the host ends a check before its time"),
          ("good", "hbf_mcu_fw.sv", "good[off ? !next : !active] <= 1'b0;", "good[!active] <= 1'b0;", "a download while the core stands still writes over an image that stays good")]


STUBS = {"hbf_mcu.sv": "assign {tj_aon, cattrip, b_all} = {tj, cattrip_aon, a_all}; assign {b_dn, tdo, tdo_oe} = '0; assign uart_tx = 1'b1;",
         "hbf_mcu_ch.sv": "assign {sb_valid, sb_we, sb_mmio, sb_addr, sb_wdata, h_ack, h_rdata, h_err, up} = {h_valid, h_we, h_mmio, h_addr, h_wdata, sb_ack, sb_rdata, sb_err, 1'b0};"}
SHELL = ("hbf_die_band.sv", "hbf_base_die_ch.sv", "hbf_base_die.sv")           # what the processor changes
NEW_PINS = "ts test_en tck tms trst_n tdi tdo tdo_oe uart_rx uart_tx"
REWIRED = [("hbf_base_die_ch.sv", ".sb_err(h_err),", ".sb_err(1'b0),", "an error of the registers does not reach the host"),
           ("hbf_base_die.sv", ".tj(a_tj), .ready, .cattrip(a_cattrip), .temp_range,", ".tj(a_tj), .ready, .cattrip(), .temp_range,", "CATTRIP of the always-on part ends at the processor"),
           ("hbf_base_die.sv", ".tj, .tj_aon(a_tj), .ts,", ".tj, .tj_aon(), .ts,", "the temperature of the base die ends at the processor"),
           ("hbf_base_die.sv", "assign {all[0], cmd[0]} = {b_all[s], a_cmd[s]};", "assign {all[0], cmd[0]} = {b_all[0], a_cmd[0]};", "the right half gets the commands of the left"),
           ("hbf_base_die_ch.sv", ".h_valid, .h_ack, .h_we, .h_mmio,", ".h_valid, .h_ack, .h_we(1'b0), .h_mmio,", "the host's writes arrive as reads")]


def rest(work, old, new, nch, fault=None, mcu=1):
    """The die of today and the one with a silent processor are the same netlist."""
    sys.path.insert(0, str(ROOT / "tb/hbf_die"))
    import cdc
    shutil.rmtree(work, ignore_errors=True)
    names, t = {}, time.time()
    for side in ("old", "new"):
        (work / side).mkdir(parents=True)
        names[side] = []
        for f, text in cdc.texts():
            if side == "new" and f.name == "hbf_die_band.sv":           # before the first file that needs them
                for m, body in STUBS.items():
                    head = (ROOT / "rtl/hbf" / m).read_text()
                    head = head[:head.index("\n);\n", head.index("module ")) + 4]
                    (work / side / m).write_text(head + body + "\nendmodule\n")
                    names[side].append(f"{side}/{m}")
            if f.name in SHELL and ({"old": old, "new": new}[side] / f.name).exists():
                text = ({"old": old, "new": new}[side] / f.name).read_text()
            if side == "new" and fault and fault[0] == f.name:
                assert text.count(fault[1]) == 1, fault
                text = text.replace(fault[1], fault[2])
            (work / side / f.name).write_text(text)
            names[side].append(f"{side}/{f.name}")
        if side == "new":
            names[side].insert(next(i for i, n in enumerate(names[side]) if n.endswith("hbf_die_pkg.sv")) + 1, "new/hbf_mcu_pkg.sv")
            shutil.copy(ROOT / "rtl/hbf/hbf_mcu_pkg.sv", work / side)
    # A flip-flop is a box like the others: the same clock, reset and input make the same output.
    boxes = " ".join(f"--blackboxed-module {b}" for b in cdc.BOXES if b != "ctl_core")
    par, d, q = "parameter WIDTH = 1, CLK_POLARITY = 1", "input [WIDTH-1:0] D", "output [WIDTH-1:0] Q"
    (work / "flops.v").write_text(f"module FLOP #({par}) (input CLK, {d}, {q}); endmodule\n"
                                  f"module FLOP_R #({par}, ARST_POLARITY = 1, ARST_VALUE = 0) (input CLK, ARST, {d}, {q}); endmodule\n"
                                  f"module FLOP_L #({par}, ALOAD_POLARITY = 1) (input CLK, ALOAD, input [WIDTH-1:0] AD, {d}, {q}); endmodule\n")

    def yosys(name, lines):
        (work / name).write_text("\n".join(lines) + "\n")
        p = subprocess.run([tool("YOSYS", "yosys/bin/yosys", "yosys"), "-Q", "-q", "-s", name], cwd=work, capture_output=True, text=True)
        if p.returncode or "Resizing" in p.stdout + p.stderr:           # a port that is cut would hide what hangs on the rest
            sys.exit(f"die: yosys has failed\n{(p.stdout + p.stderr)[-2500:]}")
    for side in ("old", "new"):
        yosys(f"{side}.ys", ["plugin -i slang", f"read_slang --top {cdc.TOP} -G NCH={nch} -G PL_LG=4 {f'-G MCU={mcu}' if side == 'new' else ''} {boxes} " + " ".join(names[side]), "proc", "flatten", "memory_collect", "memory_map", "opt_clean",
                             "chtype -set FLOP t:$dff", "chtype -set FLOP_R t:$adff", "chtype -set FLOP_L t:$aldff", f"rename {cdc.TOP} {side}",
                             *(["delete -port " + " ".join(f"new/w:{p}" for p in NEW_PINS.split())] if side == "new" else []), f"write_rtlil {side}.il"])
        il = (work / f"{side}.il").read_text()          # they are matched by name, and the front end's names of them begin with a $
        (work / f"{side}.il").write_text(re.sub(r"^(\s*cell \\FLOP\w* )\$(?:driver\$|memory\\)(.*?)(?:\$\d+)?$", r"\1\\flop:\2", il, flags=re.M))
    yosys("both.ys", ["read_verilog -lib flops.v", "read_rtlil old.il", "read_rtlil -overwrite new.il", "equiv_make old new both", "hierarchy -top both", "opt_clean", "opt_merge", "opt_clean", "equiv_simple",
                      "tee -o after.txt equiv_status both", "tee -o stat.txt stat both"])
    flops = len(re.findall(r"^\s*cell \\FLOP", (work / "old.il").read_text(), re.M)), len(re.findall(r"^\s*cell \\FLOP", (work / "new.il").read_text(), re.M))
    after = (work / "after.txt").read_text()
    n, good, left = (int(re.search(rf"{w}", after)[1]) for w in (r"Found (\d+) \$equiv", r"Of those cells (\d+) are proven", r"and (\d+) are unproven"))
    return "proven for all times" if n and not left else f"FAILS, {left} signals differ", f"{nch} channels, {flops[0]} and {flops[1]} groups of flip-flops, {n} pairs of signals, {good} equal, {time.time() - t:.0f} s"


def tool(var, *places):
    for p in [os.environ.get(var, ""), *(HERE / "tools" / q for q in places), shutil.which(Path(places[0]).name) or ""]:
        if p and Path(p).exists():
            return str(p)
    sys.exit(f"{var}: no {places[0]}")


def prove(kind, work, dirs, limit, fault=None):
    top, par = RUNS[kind]
    par += " " + fault[5] if fault and len(fault) > 5 else ""       # a round over fewer sensors: 16 steps instead of 256
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for f in RTL:
        text = next(Path(d) / f for d in dirs if (Path(d) / f).exists()).read_text()
        if fault and fault[1] == f:
            assert text.count(fault[2]) == 1, f"{f}: not once: {fault[2]}"
            text = text.replace(fault[2], fault[3])
        (work / f).write_text(text)
    shutil.copy(HERE / "props/hbf_mcu_held.sv", work)
    (work / "m.ys").write_text("\n".join([
        "plugin -i slang", f"read_slang --std latest --top {top} {par} {' '.join(RTL)} hbf_mcu_held.sv", f"hierarchy -check -top {top}", "proc", "flatten",
        "setundef -undriven -anyseq", "opt_clean", "async2sync" if kind == "good" else "clk2fflogic", "chformal -early", "delete -output o:*", "opt_clean -purge", "opt -full", "opt_clean -purge",
        "formalff -setundef -clk2ff -ff2anyinit", "setundef -undriven -anyseq", "opt_clean -purge", "tee -o goals.txt select -list t:$assert", "tee -o stat.txt stat",
        "techmap", "opt -fast", "simplemap", "dffunmap", "aigmap", "opt_clean", "write_aiger -I -B -zinit -no-startoffset -map m.aim m.aig"]) + "\n")
    t = time.time()
    p = subprocess.run([tool("YOSYS", "yosys/bin/yosys", "yosys"), "-Q", "-q", "-s", "m.ys"], cwd=work, capture_output=True, text=True)
    if p.returncode:
        sys.exit(f"{kind}: yosys has failed\n{(p.stdout + p.stderr)[-1500:]}")
    goals = sorted({re.sub(r".*[./]", "", g.strip()) for g in (work / "goals.txt").read_text().split("\n") if g.strip()})
    log = subprocess.run([tool("YOSYS_ABC", "yosys/bin/yosys-abc", "yosys-abc"), "-c", f"read_aiger m.aig; fold; strash; orpos; print_stats; pdr -T {limit}; write_cex -a m.aiw"],
                         cwd=work, capture_output=True, text=True, timeout=limit + 600).stdout
    (work / "abc.log").write_text(log)
    ffs = re.findall(r"lat *= *(\d+)", log)
    how = "proven for all times" if "Property proved" in log else \
        f"FAILS in step {m[1]}" if (m := re.search(r"was asserted in frame (\d+)", log)) else "no answer"
    return how, f"{len(goals)} goals ({' '.join(goals)}), {ffs[0] if ffs else '?'} flip-flops of the model, {time.time() - t:.0f} s"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kinds", nargs="*", default=list(RUNS))
    ap.add_argument("--rtl", action="append", default=[])
    ap.add_argument("--work", type=Path, default=HERE / "work/hbf_mcu_held")
    ap.add_argument("--faults", action="store_true")
    ap.add_argument("--limit", type=int, default=600)
    ap.add_argument("--old", type=Path, default=ROOT / "rtl/hbf")
    ap.add_argument("--new", type=Path, default=ROOT / "rtl/hbf")
    ap.add_argument("--nch", type=int, default=2)
    ap.add_argument("--mcu", type=int, default=1, help="die: 0 for the one that is built without the processor")
    a = ap.parse_args()
    dirs, bad = [*a.rtl, ROOT / "rtl/hbf"], 0
    for k in a.kinds or RUNS:
        how, more = rest(a.work / k, a.old, a.new, a.nch, mcu=a.mcu) if k == "die" else prove(k, a.work / k, dirs, a.limit)
        bad += not how.startswith("proven")
        print(f"{k}: {how}; {more}", flush=True)
    if a.faults:
        for f in REWIRED if "die" in a.kinds else []:
            how, more = rest(a.work / "fault", a.old, a.new, a.nch, f)
            bad += not how.startswith("FAILS")
            print(f"planted fault, {f[3]}: {how if how.startswith('FAILS') else 'NOT FOUND, ' + how}", flush=True)
        for f in [f for f in FAULTS if f[0] in a.kinds]:
            how, more = prove(f[0], a.work / "fault", dirs, a.limit, f)
            bad += not how.startswith("FAILS")
            print(f"planted fault, {f[4]}: {how if how.startswith('FAILS') else 'NOT FOUND, ' + how}", flush=True)
    return bad


if __name__ == "__main__":
    sys.exit(main())
