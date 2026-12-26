"""chan_port alone with a flash end that is played by hand (tb_reply.sv): lost pages that are told right before the reply to the question of their order.
  python tb/soc/dma/reply.py            five seeds, then the planted fault `reply` of mutate.py, which must be found. SEEDS, BUILD_ROOT, SIM_OPT as in run.py"""
import os
import subprocess
import sys
from pathlib import Path

import run

HERE = Path(__file__).resolve().parent


def build(folder, change=None):
    """change: a folder with other versions of some files (mutate.py), with a switch for every planted fault"""
    folder.mkdir(parents=True, exist_ok=True)
    if os.environ.get("REUSE") and (folder / "sim").exists():
        return folder / "sim"
    src = [run.ROOT / "rtl/engine/eng_fifo.sv", *sorted((run.ROOT / "rtl/soc").glob("chan_*.sv"))]
    src = [change / f.name if change and (change / f.name).exists() else f for f in src] + [HERE / "dma_ram.sv", HERE / "tb_reply.sv"]
    if change:
        (folder / "dma_fault.sv").write_text("package dma_fault;\n    int f;\nendpackage\n")
        src = [folder / "dma_fault.sv", *src]
    r = subprocess.run(["verilator", "--binary", "--timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-j", os.environ.get("JOBS", "1"), "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS",
                        f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O0", *run.WARN, *(["-DFAULTS"] if change else []), "--top-module", "tb_reply", "--Mdir", str(folder), "-o", "sim", *map(str, src)],
                       capture_output=True, text=True)
    (folder / "build.log").write_text(r.stdout + r.stderr)
    if r.returncode:
        sys.exit(f"build failed, see {folder}/build.log\n" + (r.stdout + r.stderr)[:3000])
    for f in folder.glob("*"):
        if f.is_file() and f.name not in ("sim", "build.log"):
            f.unlink()
    return folder / "sim"


def one(sim, seed, fault=0):
    """-> what is wrong, the last line of the run"""
    r = subprocess.run([str(sim), f"+seed={seed}", f"+fault={fault}", f"+verilator+seed+{seed}", "+verilator+rand+reset+2"], capture_output=True, text=True)
    lines = [x.strip() for x in (r.stdout + r.stderr).splitlines() if not x.startswith("- ")]
    end = next((x for x in lines if x.startswith(("ok ", "WRONG "))), "")
    return ([] if end.startswith("ok") and not r.returncode else lines[:3] or [f"ended with {r.returncode}"]), end


if __name__ == "__main__":
    import mutate
    out, wrong = Path(os.environ.get("BUILD_ROOT", run.ROOT / "build/soc_dma")), 0
    sim = build(out / "reply")
    for s in map(int, os.environ.get("SEEDS", "1,2,3,4,5").split(",")):
        bad, end = one(sim, s)
        print(f"seed {s}: {end}", *bad, flush=True)
        wrong += bool(bad)
    mutate.texts(out / "reply_faults")
    number = 1 + list(mutate.FAULTS).index("reply")
    sim = build(out / "reply_faults/answer", out / "reply_faults")
    good, bad = one(sim, 1), one(sim, 1, number)
    print(f"the same program without a fault: {good[1]}\nfault reply: {'caught' if bad[0] else 'NOT CAUGHT'}  {bad[0][:1]}")
    print(f"reply: {wrong} wrong, {int(bool(bad[0]))} of 1 planted faults are caught")
    sys.exit(bool(wrong or good[0] or not bad[0]))
