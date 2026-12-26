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
    sh("clang++", "-O2", *FLAGS, "-DSTANDIN", f"-I{g}", f"-I{HERE}", HERE / "bench.cpp", WORK / "hart_vec.o", "-o", out)
    return out


if __name__ == "__main__":
    print(standin())
