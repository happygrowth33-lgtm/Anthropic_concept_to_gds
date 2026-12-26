#!/usr/bin/env python3
"""Bench of the memory node (mem_node, mem_end with hbm_ctrl and the HBM4 model): C++ around Verilator, no cocotb.

  python tb/soc/mem/run.py stand seeds=1-5 mode=random            the bench against a stand-in in C++, no RTL: seconds
  python tb/soc/mem/run.py stand faults                           every fault planted in the stand-in, one after another: the bench has to see each of them
  python tb/soc/mem/run.py conv                                   the conversion of ref.h against fractions
name=value is an option of the program (mem.cpp), NAME=value a parameter of the bench module.
  BUILD_ROOT folder for the builds (default build/soc_mem)   RTL folder with the RTL (default rtl/soc)   RESULTS file for the results, one line of JSON each"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def rec_h(d, rtl):
    """positions of the fields from the package that the circuits use"""
    text = re.sub(r"//[^\n]*", "", (rtl / "soc_rec_pkg.sv").read_text())
    names = re.findall(r"\b([A-Z]\w*)\s*=\s*('h[0-9A-Fa-f]+|\d+)", text)
    f = d / "rec.h"
    new = "#pragma once\n" + "".join(f"static constexpr int {n} = {'0x' + v[2:] if v[0] == chr(39) else v};\n" for n, v in names)
    if not f.exists() or f.read_text() != new: f.write_text(new)


def root_of_verilator():
    return subprocess.run(["verilator", "--getenv", "VERILATOR_ROOT"], capture_output=True, text=True).stdout.strip()


def build_stand(d, rtl):
    d.mkdir(parents=True, exist_ok=True)
    rec_h(d, rtl)
    prog = d / "stand"
    src = [HERE / f for f in ("mem.cpp", "world.h", "ref.h", "stand.h")] + [HERE.parent / "mesh/bench.h", d / "rec.h"]
    if not prog.exists() or prog.stat().st_mtime < max(f.stat().st_mtime for f in src):
        v = root_of_verilator()
        subprocess.run(["g++", "-std=c++20", "-O2", "-Wall", "-Wextra", "-Wno-missing-field-initializers", "-DSTAND", "-DVL_USER_STOP", f"-I{d}", f"-I{HERE}", f"-isystem{v}/include", f"-isystem{v}/include/vltstd", str(HERE / "mem.cpp"), "-o", str(prog)], check=True)
    return prog


def run(prog, opts, limit=3600):
    try:
        p = subprocess.run([str(prog), *[f"{k}={v}" for k, v in opts.items()]], capture_output=True, text=True, timeout=limit)
        text, code = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        text, code = (e.stdout or b"").decode() + "\ntime is over", 124
    return code, [json.loads(x[7:]) for x in text.splitlines() if x.startswith("RESULT ")], text


def say(r):
    print(json.dumps(r), flush=True)
    if os.environ.get("RESULTS"):
        with open(os.environ["RESULTS"], "a") as f: f.write(json.dumps(r) + "\n")


def seeds_of(opts):
    a, _, b = opts.pop("seeds", "1-5").partition("-")
    return range(int(a), int(b or a) + 1)


def main():
    kind, words = sys.argv[1], sys.argv[2:]
    args = dict(a.split("=", 1) for a in words if "=" in a)
    params = {k: v for k, v in args.items() if k[0].isupper()}
    opts = {k: v for k, v in args.items() if k not in params}
    top = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_mem"))
    rtl = Path(os.environ.get("RTL", ROOT / "rtl/soc"))
    if kind == "conv":
        import conv_table
        sys.exit(conv_table.main(top / "stand", rtl))
    if kind == "stand":
        prog = build_stand(top / "stand", rtl)
        if "faults" in words:
            missed = []
            for n in range(1, 24):
                found = None
                for m in opts.get("modes", "random,r23,flood,conv").split(","):
                    for seed in range(1, 4):
                        code, res, text = run(prog, {"mode": m, "seed": seed, "cycles": opts.get("cycles", 20000), "fault": n, "show": 1, "gi": 15 if seed == 2 else 8})
                        if code: found = (m, seed, res[0]["first"] if res else text[-200:]); break
                    if found: break
                print(f"fault {n:2d}: " + (f"seen in {found[0]}, seed {found[1]}: {found[2]}" if found else "MISSED"), flush=True)
                if not found: missed.append(n)
            sys.exit(bool(missed))
    else: sys.exit(__doc__)
    bad = 0
    for seed in seeds_of(opts):
        code, res, text = run(prog, {**opts, "seed": seed})
        bad |= code != 0
        if code: print(text[-3000:])
        for r in res: say({**r, **params, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())})
    print("FAILED" if bad else "all runs passed")
    sys.exit(bad)


if __name__ == "__main__":
    main()
