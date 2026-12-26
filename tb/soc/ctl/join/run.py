#!/usr/bin/env python3
"""The tile of the controller, with its program, joined with a real flash channel (its DMA, the strip, the readers) and with the port of the mesh. Builds once, then runs the cases:

  python tb/soc/ctl/join/run.py [load] [page] [care]

  load   LOAD of 256 pages from HBM into the flash and back again, beside it a copy on another channel; every word is compared
  page   the same, but one page cannot be programmed the first time: the program does the whole copy again
  care   24 steps of a table; between them, inside the windows, one block of 128 planes is written again: every record and every page is compared, no page is programmed while the window is shut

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
        cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique", "--timescale", "1ns/1ps", "-Wno-fatal", "-Wno-lint", "-Wno-style",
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
    steps = int(os.environ.get("STEPS", 24)) if name == "care" else 1
    fw, pcs, md5 = program("fw16", "BLOCK_PAGES=16") if name == "care" else program("fw")
    want = table.make(work / "t", seed, 200 if name == "care" else 100, steps)
    (work / "rom.hex").write_bytes((fw / "rom.hex").read_bytes())
    (work / "pfail.txt").write_text(f"{BAD_PAGE} 1\n" if name == "page" else "")
    args = [f"+ram={fw}/ctl.hex", "+tab=t", "+work=.", f"+mode={int(name != 'care')}", f"+steps={steps}", "+cycles=1600000", f"+verilator+seed+{seed}", "+verilator+rand+reset+2", *pcs]
    t0 = time.time()
    with open(work / "sim.log", "w") as f: code = subprocess.run([str(OUT / "sim"), *args], cwd=work, stdout=f, stderr=subprocess.STDOUT).returncode
    text = (work / "sim.log").read_text(errors="replace")
    v = {k: int(x) for k, x in re.findall(r"(\w+)=(-?\d+)", next((l for l in text.splitlines() if l.startswith("JOIN ")), ""))}
    if v.get("gaps"): v["cycles_per_record"] = round(v["gap_sum"] / v["gaps"], 1)       # from the start of one record to the next, as they leave the controller
    v |= dict(seconds=round(time.time() - t0), seed=seed, program=md5)
    bad = [f"exit code {code}"] if code else []
    bad += [f"assertion: {l[:300]}" for l in text.splitlines() if "ssertion failed" in l or "%Error" in l][:3]
    rule = {"done": 1, "result": 0, "faults": 0, "hang": 0, "bad": 0, "unexpected": 0, "rules": 0, "wrong": 0, "late": 0, "port": 0x4040, "compared": 4096 if name != "care" else 2048}
    rule |= dict(records=want, good=steps, planes=128, programs=2048) if name == "care" else dict(programs=512 if name == "page" else 256)
    if name == "page": rule.pop("faults")                                   # one, and it is reported; port: both ends of the link to the mesh are up, bit 6 each
    bad += [f"{k} is {v.get(k)}, should be {x}" for k, x in rule.items() if v.get(k) != x]
    if name == "page" and not v.get("faults"): bad.append("the page that failed was not reported")
    return v, bad, [l for l in text.splitlines() if l.startswith("[")]


def main():
    names, seed = sys.argv[1:] or ["load", "page", "care"], int(os.environ.get("SEED", 1))
    sums, wrong, out = build(), 0, {}
    for n in names:
        v, bad, times = case(n, seed)
        print(f"{'FAIL' if bad else 'pass'} {n}: " + ", ".join(f"{k} {x}" for k, x in v.items()), *(f"\n  {b}" for b in bad), *(f"\n  {t}" for t in times), flush=True)
        out[n], wrong = dict(good=not bad, wrong=bad, **v), wrong + bool(bad)
    RES.mkdir(parents=True, exist_ok=True)
    p = RES / "soc_ctl_join.json"
    old = json.loads(p.read_text()) if p.exists() else {}
    p.write_text(json.dumps(dict(cases={**(old.get("cases", {}) if old.get("files") == sums else {}), **out}, files=sums), indent=1))
    print(f"{len(names) - wrong} of {len(names)} good")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
