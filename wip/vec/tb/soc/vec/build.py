"""Builds the bench of the vector tile: with the RTL (Verilator) or with the stand-in (clang++ alone). Everything that is generated goes to the work folder ($VEC_WORK, default /tmp/vec_work)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = Path(os.environ.get("VEC_WORK", "/tmp/vec_work"))
FLAGS = ["-std=c++20", "-Wall", "-Wextra", "-Wshadow", "-Wno-unused-function", "-Wno-unused-parameter"]


def sh(*a, **k):
    p = subprocess.run([str(x) for x in a], capture_output=True, text=True, **k)
    if p.returncode: raise SystemExit(f"{' '.join(map(str, a))[:400]}\n{p.stdout[-6000:]}{p.stderr[-6000:]}")
    return p.stdout + p.stderr


def write(p, text):
    if not p.exists() or p.read_text() != text: p.write_text(text)


def generate():
    """positions of the fields from records.py, tables of 1/sqrt and sine, the instruction simulator with the RAM of a cluster at address 0"""
    g = WORK / "gen"
    g.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "studies/soc_arch/records.py", g / "records.py")
    sh(sys.executable, g / "records.py")
    write(g / "soc_rec.h", (g / "out/soc_rec.h").read_text())
    sys.path.insert(0, str(ROOT / "rtl/vec"))
    sys.dont_write_bytecode = True
    import gen_tables as tab
    t = lambda x: "{" + ", ".join(t(i) if isinstance(i, (list, tuple)) else str(int(i)) for i in x) + "}"
    write(g / "vec_tables.h", f"#pragma once\nstatic const int RSQRT_T[2][32][2] = {t(tab.rsqrt_table())};\nstatic const int SINE_T[64][2] = {t(tab.sine_table())};\n"
          f"static const int SIG_N = {tab.SIG_ROWS}, LOG2E_F = {tab.LOG2E_F};\nstatic const long long LOG2E_T = {tab.LOG2E};\nstatic const int SIG_T[{tab.SIG_ROWS}][8][2] = {t(tab.sigmoid_table())};\n")
    c = (ROOT / "tb/soc/ctl/hart.c").read_text()
    c = c.replace("#define RAM 0x10000000u", "#define RAM 0u").replace("#define ROM_N 0x1000u", "#define ROM_N 0u")
    assert "#define RAM 0u" in c and "#define ROM_N 0u" in c
    write(g / "hart_vec.c", c)
    s = re.search(r"typedef struct \{\n    u64 now.*?\} hart;", c, re.S)[0]
    write(g / "hart_vec.h", "#pragma once\n" + s + "\nint run(hart *h);\n")
    return g


def standin(defs=()):
    g = generate()
    out = WORK / "standin"
    src = [HERE / "bench.cpp", HERE / "env.h", HERE / "standin.h", g / "hart_vec.c", g / "soc_rec.h", g / "vec_tables.h"]
    if out.exists() and all(out.stat().st_mtime >= p.stat().st_mtime for p in src): return out
    sh("clang", "-O2", "-w", "-c", g / "hart_vec.c", "-o", WORK / "hart_vec.o")
    sh("clang++", "-O1", *FLAGS, "-DSTANDIN", f"-I{g}", f"-I{HERE}", HERE / "bench.cpp", WORK / "hart_vec.o", "-o", out)
    return out


def programs():
    """the image of sw/vec as (its first byte in the RAM, bytes); built again if a source has changed"""
    src = Path(os.environ.get("VEC_SW", ROOT / "sw/vec"))               # VEC_SW: a changed copy in a folder sw/vec of its own (it takes the table of the sigmoid from two folders above)
    d = WORK / ("prog" if src == ROOT / "sw/vec" else "prog_" + src.parents[1].name)
    h = hashlib.md5(b"".join(f.read_bytes() for f in sorted([*src.glob("*.[chS]"), *src.glob("*.ld"), src / "build.py"]))).hexdigest()
    if not (d / "made_of").exists() or (d / "made_of").read_text() != h:
        sh(sys.executable, src / "build.py", "--out", d)
        (d / "made_of").write_text(h)
    first = int(re.search(r"^FIRST = (\w+)", (src / "build.py").read_text(), re.M)[1], 0)
    return first, (d / "vec.bin").read_bytes()


LINT = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "--assert"]
DEMO = dict(NCL=1, CTL_Y=3, ENG_Y="17'h2", HALVES=1, PORT_LG=1, COLS_LG=1, NEAR0=0, HALF_LG=0, VT_LG=1, DIE_LG=0, SET_LG=2, REQ_LG=3, EXPERTS=40)          # the small die of tools/soc/dies.toml; without parameters: the chip


def sources(root=ROOT):
    """(files, include folders) of rtl/soc/vec.f"""
    x = [l.split("//")[0].strip() for l in (root / "rtl/soc/vec.f").read_text().splitlines()]
    x = [l for l in x if l and not l.startswith("#")]
    inc = [f"-I{root / i}" for l in x if l.startswith("+incdir+") for i in l[8:].split("+")] + [f"-I{root / l[1:]}" for l in x if l.startswith("+") and not l.startswith("+incdir+")]
    return [root / l for l in x if not l.startswith("+")], inc


def rtl(demo=False, params=None, root=ROOT, name=None, defs=(), jobs=1, faults=False):
    """the bench with the RTL of `root`; another set of sources or parameters gives another program"""
    g = generate()
    par = {**(DEMO if demo else {}), **(params or {})}
    src, inc = sources(root)
    lint = root / "third_party/lint.vlt"
    h = hashlib.md5()
    for f in [*src, lint, HERE / "bench.cpp", HERE / "env.h", g / "soc_rec.h"]: h.update(f.read_bytes())
    h.update(json.dumps([par, sorted(defs), faults]).encode())
    d = WORK / (name or ("rtl_demo" if demo else "rtl_chip"))
    out, mark = d / "Vtop", d / "made_of"
    if out.exists() and mark.exists() and mark.read_text() == h.hexdigest(): return out
    d.mkdir(parents=True, exist_ok=True)
    cflags = f"-std=c++20 -I{g} -I{HERE} -Wno-unused" + (" -DFAULTS" if faults else "")
    text = sh("verilator", "--cc", "--exe", "--build", "-j", jobs, "-O3", "--x-assign", "unique", "--x-initial", "unique", *LINT, *[f"-G{k}={v}" for k, v in par.items()], *[f"-D{x}" for x in defs], *inc, lint, *src, HERE / "bench.cpp", "--top-module", "vec_tile",
       "--prefix", "Vtop", "-Mdir", d, "-o", "Vtop", "-CFLAGS", cflags, "-MAKEFLAGS", "OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O2")
    (d / "build.log").write_text(text)
    mark.write_text(h.hexdigest())
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if "demo" in a: print(rtl(True))
    if "chip" in a: print(rtl(False))
    if not a or "standin" in a: print(standin())
