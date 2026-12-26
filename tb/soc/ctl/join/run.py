#!/usr/bin/env python3
"""The tile of the controller, with its program, joined with a real flash channel (its DMA, the strip, the readers) and with the port of the mesh. Builds once, then runs the cases:

  python tb/soc/ctl/join/run.py [load] [page] [care] [short]

  load   LOAD of 256 pages from HBM into the flash and back again, beside it a copy on another channel; every word is compared
  page   the same, but one page cannot be programmed the first time: the program does the whole copy again and all is well, so no fault stays in the box
  care   24 steps of a table; between them, inside the windows, one block of 128 planes is written again: every record and every page is compared, no page is programmed while the window is shut
  short  the same with a table that breaks the rule for its word 5 (docs/design/ctl.md, chapter 5): LEAD is shorter than an erase and a program together. Pages then end after the window,
         but no record and no page may be wrong

  DMA=<folder>, MESH=<folder>   trees that hold the files of the channel (tb/soc/dma, rtl/soc/chan_*.sv ..) and of the mesh (rtl/soc/gray_port.sv ..) if this one does not
  SEED=<number>; KEEP=1: the simulator that is there, if its sources are the same; STEPS=<number> for care; BUILD_ROOT, RESULTS_DIR: folders
The verdict of every case and the sums of all files that were built go to results/soc_ctl_join.json."""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
import table  # noqa: E402

DMA, MESH = (Path(os.environ.get(k, ROOT)).resolve() for k in ("DMA", "MESH"))
OUT = Path(os.environ.get("BUILD_ROOT", ROOT / "build")).resolve() / "ctl_join"
RES = Path(os.environ.get("RESULTS_DIR", ROOT / "results")).resolve()
BAD_PAGE = 3 << 17 | 1 << 7 | 2                                             # a page of the block that LOAD writes
RECORDS = 200                                                               # of a step, in the two cases with flash care
T_PROG, T_ERASE = 83 * 64, 79 * 64                                          # cycles of the strips that tb_join.sv writes into the registers of the DMA


def sources():
    """Files in the order of the build, include folders, modules that are translated only once."""
    s = importlib.util.spec_from_file_location("dma_run", DMA / "tb/soc/dma/run.py")
    dma = importlib.util.module_from_spec(s)
    sys.path.insert(0, str(DMA / "tb/soc/dma"))
    s.loader.exec_module(dma)
    chan = [f for f in dma.sources() if f.name != "ram_1r1w.sv"]
    chan = chan[:1] + [DMA / "tb/soc/dma/dma_ram.sv"] + chan[1:] + [DMA / f"tb/soc/dma/{n}.sv" for n in ("dma_tb_pkg", "dma_hbm", "dma_flash", "dma_dut")]
    lines = [l.split("#")[0].strip() for l in (ROOT / "rtl/soc/ctl.f").read_text().splitlines()]
    ctl = [ROOT / l for l in lines if l and not l.startswith("+") and not l.endswith("/ram_1r1w.sv")]
    mesh = [MESH / f"rtl/soc/{n}.sv" for n in ("soc_sync", "link_hello", "link_word", "gray_port")]
    return chan + ctl + mesh + [HERE / "tb_join.sv"], [ROOT / l[1:] for l in lines if l.startswith("+")], dma.ONCE


def build():
    src, inc, once = sources()
    sums = {f.name: hashlib.md5(f.read_bytes()).hexdigest() for f in src}
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = json.dumps(sums, sort_keys=True)
    if not (os.environ.get("KEEP") and (OUT / "sim").exists() and (OUT / "sums.json").exists() and (OUT / "sums.json").read_text() == stamp):
        (OUT / "once.vlt").write_text("`verilator_config\n" + "".join(f'no_inline -module "{m}"\n' for m in once))
        cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique", "--timescale", "1ns/1ps", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Werror-PINMISSING",
               "--Mdir", str(OUT / "obj"), "-o", str(OUT / "sim"), "--top-module", "tb_join", "+define+SOC_CDC_RANDOM", str(ROOT / "third_party/lint.vlt"), str(OUT / "once.vlt"), *(f"-I{i}" for i in inc), *map(str, src),
               "-CFLAGS", "-O1 -std=gnu++20 -fcoroutines", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1"]
        (OUT / "sums.json").unlink(missing_ok=True)
        with open(OUT / "build.log", "w") as f: r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
        if r.returncode: sys.exit(f"build failed, see {OUT}/build.log\n" + "\n".join(l for l in (OUT / "build.log").read_text().splitlines() if "rror" in l)[:3000])
        (OUT / "sums.json").write_text(stamp)
        subprocess.run(["rm", "-r", str(OUT / "obj")])                      # 100 MB that nobody needs any more
    return sums


def program(name, *defines):
    """The program of the chip, or the one for blocks of 16 pages (sw/ctl/build.py), and three of its addresses."""
    out = OUT / name
    subprocess.run([sys.executable, str(ROOT / "sw/ctl/build.py"), "--out", str(out), *(x for d in defines for x in ("-D", d))], check=True, stdout=subprocess.DEVNULL)
    names = {l.split()[2]: l.split()[0] for l in subprocess.run(["llvm-nm", str(out / "ctl.elf")], capture_output=True, text=True, check=True).stdout.splitlines() if len(l.split()) == 3}
    return out, [f"+pcmain={names['main']}", f"+pcgive={names['dma_give']}", f"+pcirq={names['irq_count']}"], hashlib.md5((out / "ctl.bin").read_bytes()).hexdigest()


def case(name, seed):
    """-> numbers of the run, list of what is wrong."""
    work = OUT / name
    work.mkdir(exist_ok=True)
    care = name in ("care", "short")
    steps = int(os.environ.get("STEPS", 24)) if care else 1
    fw, pcs, md5 = program("fw16", "BLOCK_PAGES=16") if care else program("fw")
    want = table.make(work / "t", seed, RECORDS if care else 100, steps, lead=3000 if name == "short" else T_ERASE + T_PROG)
    (work / "rom.hex").write_bytes((fw / "rom.hex").read_bytes())
    (work / "pfail.txt").write_text(f"{BAD_PAGE} 1\n" if name == "page" else "")
    args = [f"+ram={fw}/ctl.hex", "+tab=t", "+work=.", f"+mode={int(not care)}", f"+steps={steps}", f"+per={RECORDS}", "+cycles=1600000", f"+verilator+seed+{seed}", "+verilator+rand+reset+2", *pcs]
    t0 = time.time()
    with open(work / "sim.log", "w") as f: code = subprocess.run([str(OUT / "sim"), *args], cwd=work, stdout=f, stderr=subprocess.STDOUT).returncode
    text = (work / "sim.log").read_text(errors="replace")
    v = {k: int(x) for k, x in re.findall(r"(\w+)=(-?\d+)", next((l for l in text.splitlines() if l.startswith("JOIN ")), ""))}
    if v.get("gaps"): v["cycles_per_record"] = round(v["gap_sum"] / v["gaps"], 1)       # from the start of one record to the next in the same step, as they leave the controller
    if v.get("ways"): v["cycles_between_steps"] = round(v["way_sum"] / v["ways"], 1)
    v |= dict(seconds=round(time.time() - t0), seed=seed, program=md5)
    bad = [f"exit code {code}"] if code else []
    bad += [f"assertion: {l[:300]}" for l in text.splitlines() if "ssertion failed" in l or "%Error" in l][:3]
    rule = {"done": 1, "result": 0, "faults": 0, "hang": 0, "bad": 0, "unexpected": 0, "rules": 0, "wrong": 0, "late": 0, "port": 0x4040, "compared": 2048 if care else 4096}
    rule |= dict(records=want, good=steps, planes=128, programs=2048) if care else dict(programs=512 if name == "page" else 256)    # port: both ends of the link to the mesh are up, bit 6 each
    if name == "short": rule.pop("late")
    bad += [f"{k} is {v.get(k)}, should be {x}" for k, x in rule.items() if v.get(k) != x]
    if name == "short" and not 0 < v.get("late", 0) < steps * (T_ERASE + T_PROG): bad.append("LEAD is too short, but no page came late, or one by more than an erase and a program")
    if care and v.get("cycles_per_record", 999) > 150: bad.append("a record takes more than 150 cycles")
    return v, bad, [l for l in text.splitlines() if l.startswith("[")]


def main():
    names, seed = sys.argv[1:] or ["load", "page", "care", "short"], int(os.environ.get("SEED", 1))
    sums, wrong, out = build(), 0, {}
    for n in names:
        v, bad, times = case(n, seed)
        print(f"{'FAIL' if bad else 'pass'} {n}: " + ", ".join(f"{k} {x}" for k, x in v.items()), *(f"\n  {b}" for b in bad), *(f"\n  {t}" for t in times), flush=True)
        out[n], wrong = dict(passed=not bad, messages=bad, **v), wrong + bool(bad)
    RES.mkdir(parents=True, exist_ok=True)
    p = RES / "soc_ctl_join.json"
    old = json.loads(p.read_text()) if p.exists() else {}
    p.write_text(json.dumps(dict(cases={**(old.get("cases", {}) if old.get("files") == sums else {}), **out}, files=sums), indent=1))
    print(f"{len(names) - wrong} of {len(names)} good")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
