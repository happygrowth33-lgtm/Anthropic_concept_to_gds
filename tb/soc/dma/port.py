"""chan_mem alone: the port of a channel into HBM between the strip and its copies, two random clients and an HBM that stops when it likes (tb_port.sv).
  python tb/soc/dma/port.py            five seeds in three habits, then planted faults, each of which must be found. SEEDS, BUILD_ROOT, SIM_OPT as in run.py"""
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RTL = ROOT / "rtl/soc/chan_mem.sv"
FAULTS = {      # name: (what, text, text with the fault)
    "gap":     ("a word that comes back in the cycle of a request is not counted", "n != '0 ? gap[rp] : t_now;", "n != '0 ? gap[rp] : $F ? tail : t_now;"),
    "count":   ("words of the strip in front of a copy's read count twice", "RT_LG'(s_ret && !h_v)", "RT_LG'(s_ret && (!h_v || $F))"),
    "early":   ("a copy gets the last word of the strip in front of its own", "h_z  <= h_nx == '0;", "h_z  <= h_nx <= RT_LG'($F);"),
    "leave_w": ("a word of a copy that waits gives its place to the strip", "wc ? cw_valid && (!hw_ready || !s_hw_valid)", "wc ? cw_valid && (!hw_ready && !$F || !s_hw_valid)"),
    "leave_r": ("a request of a copy that waits gives its place to the strip", "rc ? cr_valid && (!hr_ready || (", "rc ? cr_valid && (!hr_ready && !$F || ("),
    "steal_w": ("a copy takes the port while a word of the strip waits there", "hw_ready && w_age == '1", "(hw_ready || $F) && w_age == '1"),
    "steal_r": ("the same for a request", "hr_ready && r_old", "(hr_ready || $F) && r_old"),
    "age_w":   ("a copy never gets a place while the strip writes", "w_age == '1 ? w_age : w_age + 1'b1", "w_age == '1 ? w_age : w_age + 1'(!$F)"),
    "age_r":   ("a copy never gets a place while the strip reads", "r_age == '1 ? r_age : r_age + 1'b1", "r_age == '1 ? r_age : r_age + 1'(!$F)"),
    "soon":    ("a read for a page of a window waits as long as any other", "soon && r_age[", "soon && !$F && r_age["),
    "keep":    ("a copy for a page of a window gives the port back after every word", "(!s_hr_valid || soon) && room", "(!s_hr_valid || soon && !$F) && room"),
    "room":    ("one read more than there is room for", "n < (RC_LG+1)'(2**RC_LG - 1)", "n < (RC_LG+1)'(2**RC_LG - 1) + (RC_LG+1)'(3 * $F)"),
    "half":    ("copies cannot reach the upper half of the stack", "wc ? cw_addr ", "wc ? {cw_addr[A_W-1] && !$F, cw_addr[A_W-2:0]} "),
    "whose":   ("a word of the strip goes to a copy when both wait", "assign cd_valid   = hd_valid && h_v && h_z;", "assign cd_valid   = hd_valid && h_v && (h_z || $F && n > 4);"),
}


def build(folder, rtl, defines=()):
    folder.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["verilator", "--binary", "--timing", "--assert", "-O3", "-j", os.environ.get("JOBS", "1"), "-Wall", "-Wno-BLKSEQ", "-Wno-UNUSEDSIGNAL", "-Wno-PROCASSINIT", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET", "-Wno-WIDTHEXPAND",
                        "-Wno-UNUSEDPARAM", "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O0", "--top-module", "tb_port", "--Mdir", str(folder), "-o", "sim",
                        *(f"-D{d}" for d in defines), str(rtl), str(HERE / "tb_port.sv")], capture_output=True, text=True)
    if r.returncode:
        sys.exit("build failed\n" + (r.stdout + r.stderr)[-3000:])
    return folder / "sim"


def go(sim, **plus):
    """-> (line of the run, first thing that is wrong or None)"""
    r = subprocess.run([str(sim), *(f"+{k}={v}" for k, v in plus.items())], capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    end = next((x for x in lines if re.match(r"(ok|WRONG) ", x)), "")
    bad = next((x for x in lines if re.match(r"\d+: |.*rror", x)), "")
    if not end and not bad:             # says nothing about the circuit, so it is no fault that has been found
        sys.exit(f"{sim} {plus} has ended without a word, {r.returncode}\n" + "\n".join(lines)[-500:])
    return end, None if end.startswith("ok") and not r.returncode else bad


def main():
    out = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_dma")) / "port"
    sim, wrong = build(out / "good", RTL), 0
    for mode in range(3):
        for seed in map(int, os.environ.get("SEEDS", "1,2,3,4,5").split(",")):
            end, bad = go(sim, seed=seed, mode=mode, n=40000)
            print(end or bad, *([bad] if bad else []), flush=True)
            wrong += bad is not None
    t = RTL.read_text()
    for i, (name, (_, a, b)) in enumerate(FAULTS.items(), 1):
        if t.count(a) != 1:
            sys.exit(f"{name}: the place stands {t.count(a)} times in {RTL.name}")
        t = t.replace(a, b.replace("$F", f"(port_fault::f == {i})"))
    (out / "chan_mem.sv").write_text("package port_fault;\n    int f = 0;\nendpackage\n" + t)
    sim, caught = build(out / "bad", out / "chan_mem.sv", ["FAULTS"]), 0
    for i, (name, what) in enumerate([("none", "no fault"), *((n, f[0]) for n, f in FAULTS.items())]):
        hits = [f"mode {m} seed {s}: {bad[:120]}" for m in range(3) for s in (1, 2) for bad in [go(sim, fault=i, seed=s, mode=m, n=20000)[1]] if bad]
        print(f"{name:8s} {'caught' if hits else 'nothing found'}  ({what})  {hits[0] if hits else ''}", flush=True)
        caught += bool(hits) and i > 0
        wrong += bool(hits) and i == 0
    print(f"port: {wrong} wrong, {caught} of {len(FAULTS)} planted faults are caught")
    sys.exit(wrong != 0 or caught != len(FAULTS))


if __name__ == "__main__":
    main()
