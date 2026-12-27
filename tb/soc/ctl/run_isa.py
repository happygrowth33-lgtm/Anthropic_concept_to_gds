#!/usr/bin/env python3
"""The processor alone against the model of the instruction set, on random programs.

  python tb/soc/ctl/run_isa.py SEEDS=8 PIECES=1500                 the copy in third_party/ibex with the parameters of ctl_core
  IBEX=<folder> python tb/soc/ctl/run_isa.py ...                   another copy, for example the untouched one
  RV32M=3 BT=1 ...                                                other parameters
Every seed has its own program, its own delays of both memory ports and its own interrupts. The numbers go to results/ctl_isa.json"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tools
from check_isa import Wrong, check
from rand_prog import Prog

BASE, DATA, LOG = 0x10000000, 0x10018000, 0x10019000
KINDS = ("op imm load store branch lui auipc jal jalr csr ecall ebreak mret c0 c1 c2 zcb cm.push cm.pop cm.popret cm.mvsa01 cm.mva01s").split()


def first_difference(img, work, name, full):
    """A program that never ends has gone wrong long before: where?"""
    cut = work / f"{name}.cut"
    with open(work / f"{name}.trace") as f: cut.write_text("".join(l for _, l in zip(range(20000), f)))
    try: check(img, cut, work / f"{name}.none", full=full)
    except Wrong as e: return f"first difference: {e}"
    except FileNotFoundError: return "no difference in its first 20,000 lines"
    finally: cut.unlink()


def main():
    a = dict(z.split("=") for z in sys.argv[1:])
    seeds, pieces, first = int(a.pop("SEEDS", 6)), int(a.pop("PIECES", 1500)), int(a.pop("FIRST", 1))
    par = {**dict(RV32M=2, RV32B=1, ZC=3, WB=0, BT=0), **{k: int(v) for k, v in a.items()}}
    ibex = Path(os.environ.get("IBEX", tools.ROOT / "third_party/ibex"))
    work = Path(os.environ.get("BUILD_ROOT", tools.ROOT / "build/soc_ctl")) / ("isa_" + "_".join(f"{k}{v}" for k, v in par.items()) + os.environ.get("NAME", ""))
    src, inc = tools.ibex_files(ibex)
    sim = work / "sim"
    if not sim.exists() or os.environ.get("REBUILD") or max(f.stat().st_mtime for f in src + [tools.HERE / "tb_isa.sv"]) > sim.stat().st_mtime:
        t = time.time()
        sim = tools.verilate("tb_isa", src + [tools.HERE / "tb_isa.sv"], work, inc, ["RVFI", "SYNTHESIS=1"] if False else ["RVFI"], par, binary=True, extra=["-Wno-fatal", "-Wno-lint", "-Wno-style"])
        print(f"built in {time.time() - t:.0f} s")
    total, seen, bad = [0, 0, 0, 0], {}, 0
    for seed in range(first, first + seeds):
        name = f"s{seed}"
        full = par["RV32B"] == 2
        text = Prog(seed, pieces, DATA, LOG, holes=(0x50000000, 0x0FFFFF80, 0x10020000), ack=(0x20000, 0x7FFF0888), full=full, done=0x20004).text()
        (work / f"{name}.S").write_text(text)
        img, sym = tools.link(work, name, [work / f"{name}.S"], BASE, march=tools.MARCH[par["RV32B"]])
        assert len(img) <= DATA - BASE, f"the program is too long: {len(img)}"
        tools.hex32(img + bytes(0x20000 - len(img)), work / f"{name}.hex")
        gnt, lat, irq = [(256, 0, 0), (256, 0, 300), (128, 3, 300), (40, 12, 200), (200, 1, 2000), (256, 6, 1000)][seed % 6]
        r = subprocess.run([str(sim), f"+prog={work}/{name}.hex", f"+trace={work}/{name}.trace", f"+dump={work}/{name}.dump", f"+seed={seed}", f"+gnt={gnt}", f"+lat={lat}", f"+irq={irq}", "+limit=600000"],
                           capture_output=True, text=True)
        out = r.stdout.strip().splitlines()
        cyc = next((int(l.split()[1]) for l in out if l.startswith("DONE")), None)
        try:
            if cyc is None: raise Wrong(f"the program did not end; {first_difference(img, work, name, full)}")
            n, t, i, h = check(img, work / f"{name}.trace", work / f"{name}.dump", full=full)
            assert h.x[0] == 0
            print(f"seed {seed}: {n} instructions in {cyc} cycles, {t} exceptions, {i} interrupts ({h.parts} inside a push or pop), grants {gnt}/256, waits up to {lat}: same as the model")
            for k, v in h.seen.items(): seen[k] = seen.get(k, 0) + v
            total = [p + q for p, q in zip(total, (n, t, i, cyc))]
        except Wrong as e:
            bad += 1
            print(f"seed {seed}: WRONG, {e}")
        for e in ("trace", "dump", "hex", "elf", "bin", "ld"): (work / f"{name}.{e}").unlink(missing_ok=True) if not bad else None
    groups = {k: sum(v for q, v in seen.items() if q.split()[0] == k or q.startswith(k + " ") or q == k) for k in KINDS}
    print(f"{seeds} programs, {bad} wrong; {total[0]} instructions, {total[1]} exceptions, {total[2]} interrupts, {len(seen)} kinds of instructions; groups {groups}")
    for k in KINDS:
        if not groups[k] and not bad: print("never executed:", k); bad += 1
    out = Path(os.environ.get("RESULTS_DIR", tools.ROOT / "results"))
    out.mkdir(exist_ok=True)
    (out / f"ctl_isa{os.environ.get('NAME', '')}.json").write_text(json.dumps(dict(ibex=str(ibex.name), parameters=par, programs=seeds, wrong=bad, instructions=total[0], exceptions=total[1], interrupts=total[2], cycles=total[3],
                                                                                    kinds=dict(sorted(seen.items()))), indent=1) + "\n")
    sys.exit(bool(bad))


main()
