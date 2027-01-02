#!/usr/bin/env python3
"""Builds the small compute die with its bench and runs cases.

  python tb/soc/die/run.py build [block=stand|folder ..] [faults]     one program for all cases; `faults`: with the planted faults of mutate.py inside
  python tb/soc/die/run.py lint [block=.. ..]
  python tb/soc/die/run.py inputs NAME [model=demo_a waves=1 steps=2 layers=N data=SEED]
  python tb/soc/die/run.py case NAME [the same, or inputs=NAME] [seed=1 ..] [keep]
  python tb/soc/die/run.py faults inputs=NAME [N ..] [seed=1 ..]       every planted fault of mutate.py (or those numbers), a run without one first: the bench has to refuse each
  python tb/soc/die/run.py mini [model= waves= ..]                     the same reference on the die of mini.cpp, without RTL

A case makes the inputs (prep.py), builds the program of the controller, runs the simulator and compares its log with the reference (check.py); names that prep.py does not
know go to the simulator (die.cpp). One line per case is added to results.jsonl of the work folder; the big files of a case go away unless it is wrong and `keep` stands there.
Environment: DIE_WORK work folder (build/die), DIE_SIM name of the program in it (sim), JOBS (1)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from files import choice, md5, sources                                  # noqa: E402

WORK = Path(os.environ.get("DIE_WORK", ROOT / "build/die")).resolve()
SIM = os.environ.get("DIE_SIM", "sim")
BENCH = [ROOT / f for f in ("tb/hbm/hbm4_pkg.sv", "tb/hbm/hbm4_cfg_pkg.sv", "tb/hbm/hbm4_pc.sv", "tb/hbm/hbm4_phy.sv", "tb/hbf_ch_model.sv", "tb/soc/die/die_pkg.sv", "tb/soc/die/tb_die.sv")]
ONCE = ["mesh_node", "mesh_router", "mesh_end", "ss_port", "own_port", "gray_port", "hbm4_pc", "hbm4_phy", "hbm_ctrl", "hbm_ctrl_ram", "mem_port", "hbf_ch_model", "tile_att", "vec_tile", "die_node", "ctl_tile",
        "fp8_row", "pe_row", "attn_row", "attn_head", "eng_channel", "vec_cluster"]     # translated once, however often they stand in the die
CXX = ["g++", "-std=c++20", "-O1", "-Wall", "-Wextra", "-Wno-unused-parameter"]
PREP = dict(model="demo_a", waves=1, steps=2, layers=None, data=1)


def sh(cmd, log, **kw):
    with open(log, "w") as f: return subprocess.run([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT, **kw).returncode


def verilator(args, *, lint):
    files, inc = sources(choice(args))
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "once.vlt").write_text("`verilator_config\n" + "".join(f'no_inline -module "{m}"\n' for m in ONCE))
    cmd = ["verilator", "--no-timing", "--assert", "--x-assign", "unique", "--x-initial", "unique", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Werror-PINMISSING", "-Werror-WIDTHTRUNC" if lint else "-Wno-WIDTHTRUNC",
           "--top-module", "tb_die", ROOT / "third_party/lint.vlt", WORK / "once.vlt", *(f"-I{i}" for i in inc)]
    if "faults" in args:
        import mutate
        files, bench = mutate.files(files, BENCH, WORK / "mut")
        cmd += ["+define+FAULTS"]
    else: bench = BENCH
    return cmd, files, [*files, *bench]


def build(args):
    cmd, files, every = verilator(args, lint=False)
    obj, t0 = WORK / f"obj_{SIM}", time.time()
    cc = "-std=gnu++20 -DVL_USER_STOP" + (" -DFAULTS" if "faults" in args else "")
    cmd += ["--cc", "--exe", "--build", "-j", os.environ.get("JOBS", "1"), "-O3", "--output-split", "20000", "--output-split-cfuncs", "5000", "--Mdir", obj, "-o", WORK / SIM, "-CFLAGS", cc,
            "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1", *every, HERE / "die.cpp"]
    r = sh(cmd, WORK / f"build_{SIM}.log")
    if r or not (WORK / SIM).exists():
        sys.exit(f"build failed after {time.time() - t0:.0f} s, see {WORK}/build_{SIM}.log\n" + "\n".join([l for l in open(WORK / f"build_{SIM}.log") if "rror" in l][:20]))
    (WORK / f"{SIM}.md5").write_text(md5(every))
    shutil.rmtree(obj)
    print(f"build of {len(every)} files: {time.time() - t0:.0f} s, program {(WORK / SIM).stat().st_size / 1e6:.0f} MB")


def firmware():
    """the programs of the controller and of the vector tiles, the same for every model: -> folder, their md5"""
    out = WORK / "fw"
    for name in ("ctl", "vec"): subprocess.run([sys.executable, ROOT / f"sw/{name}/build.py", "--out", out / name], check=True, stdout=subprocess.DEVNULL)
    return out / "ctl", out / "vec/vec.bin", {n: hashlib.md5((out / n / f"{n}.bin").read_bytes()).hexdigest() for n in ("ctl", "vec")}


def loop_head(fw):
    """byte in the RAM where the loop over the records begins (sw/ctl/play.c, records): the first place to which a branch of that function goes back"""
    at = next(int(l.split()[0], 16) for l in subprocess.run(["llvm-nm", fw / "ctl.elf"], check=True, capture_output=True, text=True).stdout.splitlines() if l.split()[-1] == "records")
    text = subprocess.run(["llvm-objdump", "-d", "--no-show-raw-insn", f"--start-address={at}", f"--stop-address={at + 256}", fw / "ctl.elf"], check=True, capture_output=True, text=True).stdout
    back = []
    for l in text.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(b\w+|j)\s.*?0x([0-9a-f]+) <", l)
        if m and at < int(m[3], 16) < int(m[1], 16): back.append(int(m[3], 16))
    return min(back) & 0x1FFFF


def inputs(folder, o):
    import prep
    k = {**PREP, **{a: b for a, b in o.items() if a in PREP}}
    r = prep.make(k["model"], int(k["waves"]), int(k["steps"]), int(k["data"]), None if k["layers"] is None else int(k["layers"]))
    return prep.write(r, folder), k


def ready_inputs(folder, o):
    """from a folder of `inputs`, as links, or new ones"""
    if "inputs" not in o:
        ref, k = inputs(folder, o)
        return ref.fixed["image"]["base"], k
    folder.mkdir(parents=True, exist_ok=True)
    at = WORK / o["inputs"]
    for n in ("play.bin", "port0.bin", "port1.bin", "flash.bin", "ref.pkl"): os.link(at / n, folder / n)
    k = json.loads((at / "options.json").read_text())
    return k.pop("table"), k


def judge(folder, ref):
    import check
    c = check.Check(folder, keep=ref and check.load_ref(folder)).run()
    n = c.report()
    for t in c.stopped()[:12]: print("  waits  " + t)
    return c, n


def case(args, fault=0):
    name, o = args[0], dict(a.split("=", 1) for a in args[1:] if "=" in a)
    folder = WORK / name
    shutil.rmtree(folder, ignore_errors=True)
    t0 = time.time()
    fw, vec, fw_md5 = firmware()
    table, k = ready_inputs(folder, o)
    (folder / "rom.hex").write_bytes((fw / "rom.hex").read_bytes())
    t1 = time.time()
    mine = {a: b for a, b in o.items() if a not in PREP and a != "inputs"}
    sim = [WORK / SIM, f"dir={folder}", f"fw={fw}", f"vec={vec}", f"table={table}", *(f"{a}={b}" for a, b in mine.items()), *(a for a in args if a[0] == "+"), *([f"late_pc={loop_head(fw)}"] if "late" in o else [])]
    rc = sh(sim, folder / "sim.txt", cwd=folder, env={**os.environ, "FAULT": str(fault)})
    text = (folder / "sim.txt").read_text()
    print("\n".join(text.split("\n")[-40:]))
    line = next((l[7:] for l in text.split("\n") if l.startswith("RESULT ")), None)
    res = json.loads(line) if line else {"ok": 0, "why": f"the simulator ended with {rc}"}
    t2 = time.time()
    c, n = judge(folder, True)
    good = bool(res["ok"]) and not n
    row = dict(case=name, good=good, **k, options=mine, fault=fault, program=fw_md5, sim=hashlib.md5((WORK / SIM).read_bytes()).hexdigest(), errors=n, kinds=dict(c.count), first=c.errors[:3], waits=c.stopped()[:3], result=res, measured=c.measure(),
               seconds=dict(prepare=round(t1 - t0), simulate=round(t2 - t1), compare=round(time.time() - t2)))
    with open(WORK / "results.jsonl", "a") as f: f.write(json.dumps(row) + "\n")
    print(("GOOD " if good else "WRONG ") + name, flush=True)
    if good or "keep" not in args: [f.unlink() for f in folder.iterdir() if f.suffix in (".bin", ".log", ".pkl")]
    return row


def faults(args):
    import mutate
    o, only = [a for a in args if "=" in a], [int(a) for a in args if a.isdigit()]
    blocks = (WORK / f"{SIM}.stand").read_text().split() if (WORK / f"{SIM}.stand").exists() else []       # blocks that are stand-ins in this program
    if not case(["fault0", *o])["good"]: sys.exit("the run without a fault is refused already")
    lost = 0
    for i, (block, name, _, what, _, _) in enumerate(mutate.FAULTS, 1):
        if only and i not in only or not only and block in blocks: continue
        r = case([f"fault{i}", *o], fault=i)
        lost += r["good"]
        print(f"FAULT {i} {block}.{name} ({what}): " + ("NOT FOUND" if r["good"] else f"found: {r['result']['why']}, {r['result'].get('assertions', '?')} assertions, " + ", ".join(f"{a} {b}" for a, b in r["kinds"].items())
              + f" | {(r['first'] or r['waits'] or ['-'])[0][:200]}"), flush=True)
    print("every planted fault was found" if not lost else f"{lost} planted faults NOT FOUND")
    return lost


def mini(args):
    o = dict(a.split("=", 1) for a in args if "=" in a)
    WORK.mkdir(parents=True, exist_ok=True)
    if sh([*CXX, "-o", WORK / "mini", HERE / "mini.cpp"], WORK / "mini.log"): sys.exit((WORK / "mini.log").read_text())
    folder = WORK / "mini_case"
    ref, k = inputs(folder, o)
    print(subprocess.run([str(WORK / "mini"), f"dir={folder}", *(f"{a}={b}" for a, b in o.items() if a not in PREP)], capture_output=True, text=True).stdout, end="")
    return judge(folder, ref)[1]


if __name__ == "__main__":
    what, args = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if what == "build": build(args)
    elif what == "lint":
        cmd, _, every = verilator(args, lint=True)
        r = sh([*cmd, "--lint-only", *every], WORK / "lint.log")
        print((WORK / "lint.log").read_text()[-6000:], f"end {r}")
        sys.exit(r)
    elif what == "case": sys.exit(not case(args)["good"])
    elif what == "faults": sys.exit(faults(args))
    elif what == "inputs":
        r, k = inputs(WORK / args[0], dict(a.split("=", 1) for a in args[1:]))
        (WORK / args[0] / "options.json").write_text(json.dumps({**k, "table": r.fixed["image"]["base"]}))
    elif what == "mini": sys.exit(mini(args))
    else: sys.exit(__doc__)
