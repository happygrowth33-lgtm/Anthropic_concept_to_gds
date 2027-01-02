"""chan_port and the compute die's end of the link, which goes into a reset while pages are on their way from HBM to the flash (tb_down.sv).
  python tb/soc/dma/down.py            five seeds with losses at any moment and at eight chosen ones, a run without any, then planted faults, each of which must be found.
SEEDS, BUILD_ROOT, SIM_OPT as in run.py; N: commands of a run (60); BANK_LG=5 BLK_LG=10 python ...: the size of the product; ONLY=good or ONLY=faults: one half"""
import os
import re
import subprocess
import sys
from pathlib import Path

import run

HERE = Path(__file__).resolve().parent
W, T, C = "chan_dma_wr.sv", "chan_dma.sv", "chan_dma_ctx.sv"
FAULTS = {      # name: (what, file, [(text, text with the fault)])
    "places":  ("the places for beats are not free again", W, [("                t_w[p] <= 2'd2;\n", "                t_w[p] <= $F ? t_w[p] + 2'(fr_w[p]) - 2'(pick_b && l_b == 2'(p)) : 2'd2;\n")]),
    "address": ("the places for addresses are not free again", W, [("                t_a[p] <= 2'd2;\n", "                t_a[p] <= $F ? t_a[p] + 2'(fr_a[p]) - 2'(pick_a && l_a == 2'(p)) : 2'd2;\n")]),
    "half":    ("a page that is half sent goes on after the loss", W, [("end else if (held) begin", "end else if (held && !$F) begin"), ("= j_v[p] && !s_on[p]", "= !($F && held) && j_v[p] && !s_on[p]"),
                ("= s_on[p] && t_w[p]", "= !($F && held) && s_on[p] && t_w[p]"), ("t_a[p]  <= t_a[p] +", "t_a[p]  <= $F && held ? 2'd2 : t_a[p] +"), ("t_w[p]  <= t_w[p] +", "t_w[p]  <= $F && held ? 2'd2 : t_w[p] +")]),
    "silent":  ("pages without an answer are not told", W, [("a_none) lp <= LOOK;", "a_none) lp <= $F ? BACK : LOOK;")]),
    "early":   ("the planes are looked through before the answers that were given have come down", W, [("WAIT:    if (pause == WAIT_LG'(1) && a_none)", "WAIT:    if ((pause == WAIT_LG'(1) || $F) && a_none)")]),
    "last":    ("the last plane is left out", W, [("if (a_go && l_pl == '1) lp <= BACK;", "if (a_go && l_pl == '1 - PL_LG'($F)) lp <= BACK;")]),
    "again":   ("a page that waits to be sent again is not told", W, [("(a_l || !again[a_pl]);", "(a_l && !$F || !again[a_pl]);")]),
    "count":   ("such a page is taken off the pages without an answer once more", W, [("8'((a_ok || a_more) && !a_ag);", "8'((a_ok || a_more) && (!a_ag || $F));")]),
    "picked":  ("a page that was looked at before the loss starts after it", W, [("if (held) st <= PICK;", "if (held && !$F) st <= PICK;")]),
    "goes_on": ("a command that is under way does not stop", T, [(".cut(cut && 1'(c / 2))", ".cut(cut && 1'(c / 2) && !$F)")]),
    "queue":   ("a command that waited begins after the reset", T, [(".tk_old(old[ci] || lost)", ".tk_old((old[ci] || lost) && !$F)")]),
    "moves":   ("the mark of a waiting command does not move up with it", T, [("? old[(i+1) & 3] : old[i]);", "&& !$F ? old[(i+1) & 3] : old[i]);")]),
    "begins":  ("a new command begins before all of the loss has been told", T, [("|| !(off && cq[i].write))", "|| !(off && cq[i].write) || $F)")]),
    "itself":  ("a command that was cut does not say so", C, [("st <= cut_ ? TELL : ANSWER;", "st <= cut_ && !$F ? TELL : ANSWER;")]),
    "list":    ("a command that waits for its list forgets that it was cut", C, [("(leave || st == L_WAIT))", "(leave || st == L_WAIT && !$F))")]),
    "status":  ("a lost page is told as one that could not be programmed", W, [("a_l ? 4'd14 : q_code", "a_l ? ($F ? 4'd7 : 4'd14) : q_code")]),
    "words":   ("words of HBM for a page that is gone are not waited for", W, [("if (!lost && used == '0 && a_none) lp <= UP;", "if (!lost && (used == '0 || $F) && a_none) lp <= UP;")]),
    "back":    ("pages start while the link is still in reset", W, [("default: if (!lost &&", "default: if ((!lost || $F) &&")]),
    "quarter": ("a beat that was cut in the middle goes on with its next quarter", W, [("u_q   <= held ? '0 :", "u_q   <= held && !$F ? '0 :")]),
    "cut":     ("the beat at the output waits for the end of the reset", W, [("u_v   <= !held && (", "u_v   <= (!held || $F) && (")]),
    "stands":  ("a word that waits for the wires goes up after the reset", T, [("else if (lost && cu_page) cu_k <= '0;", "else if (lost && cu_page && !$F) cu_k <= '0;")]),
    "door":    ("a word goes to the wires in the cycle of the loss", T, [("up_v && !lost ? up_k", "up_v && (!lost || $F) ? up_k")]),
}


def build(folder, soc, faults=False):
    folder.mkdir(parents=True, exist_ok=True)
    if os.environ.get("REUSE") and (folder / "sim").exists():
        return folder / "sim"
    src = [run.ROOT / "rtl/engine/eng_fifo.sv", HERE / "dma_ram.sv", *soc, run.ROOT / "rtl/link/npu_host_wr.sv", run.ROOT / "rtl/npu/npu_wr_back.sv", HERE / "tb_down.sv"]
    size = [f"-G{k}={os.environ[k]}" for k in ("BANK_LG", "BLK_LG") if k in os.environ]
    r = subprocess.run(["verilator", "--binary", "--timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-j", os.environ.get("JOBS", "1"), "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS",
                        f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O0", *run.WARN, *(["-DFAULTS"] if faults else []), *size, "--top-module", "tb_down", "--Mdir", str(folder), "-o", "sim", *map(str, src)],
                       capture_output=True, text=True)
    (folder / "build.log").write_text(r.stdout + r.stderr)
    if r.returncode:
        sys.exit(f"build failed, see {folder}/build.log\n" + (r.stdout + r.stderr)[:3000])
    for f in folder.glob("*"):
        if f.is_file() and f.name not in ("sim", "build.log"):
            f.unlink()
    return folder / "sim"


def go(sim, **plus):
    """-> (last line of the run, first thing that is wrong or None)"""
    r = subprocess.run([str(sim), *(f"+{k}={v}" for k, v in plus.items()), f"+verilator+seed+{plus['seed']}", "+verilator+rand+reset+2"], capture_output=True, text=True)
    lines = [x.strip() for x in (r.stdout + r.stderr).splitlines() if not x.startswith("- ")]
    end = next((x for x in lines if x.startswith(("ok ", "WRONG "))), "")
    bad = next((x for x in lines if re.match(r"\d+: |.*rror|.*Assert", x)), "")
    if not end and not bad:             # says nothing about the circuit, so it is no fault that has been found
        sys.exit(f"{sim} {plus} has ended without a word, {r.returncode}\n" + "\n".join(lines)[-500:])
    return end, None if end.startswith("ok") and not r.returncode and not bad else bad or end


def main():
    out, wrong, caught = Path(os.environ.get("BUILD_ROOT", run.ROOT / "build/soc_dma")) / "down", 0, 0
    soc, only = sorted((run.ROOT / "rtl/soc").glob("chan_*.sv")), os.environ.get("ONLY", "good,faults")
    if "good" in only:
        sim = build(out / "good", soc)
        for seed in map(int, os.environ.get("SEEDS", "1,2,3,4,5").split(",")):
            for more in [dict(loss=0), *(dict(phase=k) for k in range(9))]:
                end, bad = go(sim, seed=seed, n=os.environ.get("N", 60), **more)
                print(end or bad, *([bad] if bad and end else []), flush=True)
                wrong += bad is not None
    if "faults" in only:
        texts = {f.name: f.read_text() for f in soc}
        for i, (name, (_, file, pairs)) in enumerate(FAULTS.items(), 1):
            for a, b in pairs:
                if texts[file].count(a) != 1:
                    sys.exit(f"{name}: the place `{a.strip()}` stands {texts[file].count(a)} times in {file}")
                texts[file] = texts[file].replace(a, b.replace("$F", f"(dma_fault::f == {i})"))
        bad_dir = out / "faults"
        bad_dir.mkdir(parents=True, exist_ok=True)
        (bad_dir / "dma_fault.sv").write_text("package dma_fault;\n    int f;\nendpackage\n")
        for name, t in texts.items():
            (bad_dir / name).write_text(t)
        sim = build(out / "bad", [bad_dir / "dma_fault.sv", *(bad_dir / n for n in texts)], True)
        end, bad = go(sim, fault=0, seed=11, n=30, reset=28)
        print(f"reset of 28 cycles: {'found' if bad else 'NOTHING FOUND'}  {(bad or end)[:200]}", flush=True)
        wrong += bad is None
        for i, (name, what) in enumerate([("none", "no fault"), *((n, f[0]) for n, f in FAULTS.items())]):
            hits, runs = [], 0
            for seed, k in [(s, k) for s in (11, 12, 13) for k in (0, 4, 1, 5, 6, 7, 3)]:
                bad = go(sim, fault=i, seed=seed, phase=k, n=30)[1]
                runs += 1
                if bad:
                    hits.append(f"phase {k} seed {seed}: {bad[:170]}")
                    break
            print(f"{name:8s} {'caught' if hits else 'nothing found'}  ({what})  {hits[0] if hits else f'{runs} runs'}", flush=True)
            caught += bool(hits) and i > 0
            wrong += bool(hits) and i == 0
    print(f"down: {wrong} wrong" + (f", {caught} of {len(FAULTS)} planted faults are caught" if "faults" in only else ""))
    sys.exit(wrong != 0 or "faults" in only and caught != len(FAULTS))


if __name__ == "__main__":
    main()
