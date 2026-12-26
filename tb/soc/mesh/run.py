#!/usr/bin/env python3
"""Build and run the benches of the network: every tile has its own clock, phases in ps, no cocotb (a million cycles of twelve tiles take some minutes).

  python tb/soc/mesh/run.py link                        one link, any start phase, phase moves by up to 1,760 ps while words flow; seeds 1 to 5
  python tb/soc/mesh/run.py link mode=reset             resets and clocks start in any order, 300 times per seed
  python tb/soc/mesh/run.py link mode=limit             how far may the phase move? (AGE_PS=0: only what a simulation without delays sees)
  python tb/soc/mesh/run.py link mode=rate W=2116       words per cycle, latency; DEPTH=10 delay=700: a shorter queue, wires of 700 ps each way
  python tb/soc/mesh/run.py link mode=forced            a start value given to `start` repeats a run cycle by cycle, whatever the synchronisers saw
  python tb/soc/mesh/run.py link KIND=1 REPS=3 LGD=5    the same for gray_port with three stations on the way; period1=990: two clocks that are not the same
  python tb/soc/mesh/run.py pack                        words into 7/8 beats and back
  python tb/soc/mesh/run.py router PLANE=0              router alone against ref_route.h
  python tb/soc/mesh/run.py mesh Y_MID=3 TURN_N=3 TURN_S=3 nx=3 ny=4 wests=10      all tiles with their own phase, both planes; without names: the real mesh is nx=8 ny=13 wests=336
  python tb/soc/mesh/run.py mesh Y_MID=2 TURN_N=1 TURN_S=3 nx=3 ny=5 wests=14 dx=500 dy=300        the smallest one with the special rows of the real mesh, with wires
  python tb/soc/mesh/run.py mesh ONE_CLOCK=1 mode=load nx=8 ny=13                   the same mesh on one clock, as a measure for the rate
NAME=value is a parameter of the bench module, name=value an option of the program; seeds=1-5 or seeds=3.
  BUILD_ROOT   folder for the builds (default build/soc_mesh)      RTL   folder with the RTL (default rtl/soc)      VFLAGS   more switches for the build, for mutate.py
  SIM_OPT      -O1 for a short build, default -O2                    RESULTS      file to which every result is added as one line of JSON
Every line of the log that begins with RESULT is one run. Exit code 1 if one run had a fault."""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]   # as in tb/run.py
KINDS = {"link": ("tb_link", "link.cpp"), "pack": ("tb_pack", "pack.cpp"), "router": ("tb_router", "router.cpp"), "mesh": ("tb_node", "mesh.cpp")}
PROG = {"link": ("W", "HW", "KIND", "DEPTH", "OQ", "LGD", "REPS"), "pack": ("W", "SB"), "router": ("W", "PLANE", "HW", "DEPTH"), "mesh": ("MD", "SD", "Y_MID", "TURN_N", "TURN_S")}       # parameters that the program needs as well


def sources(rtl, one_clock=False):
    f = sorted(rtl.glob("*.sv"))
    f.sort(key=lambda p: (p.name != "soc_rec_pkg.sv", not p.name.endswith("_pkg.sv")))
    if one_clock:                                                       # the same mesh on one clock: ss_port is replaced by plain registers
        f = [p for p in f if p.name != "ss_port.sv"] + [HERE / "one_clock.sv"]
    return f


def digest(files):
    texts = [re.sub(r"//[^\n]*|/\*.*?\*/|\s+", " ", f.read_text(), flags=re.S).split() for f in sorted(files, key=lambda f: f.name)]
    return hashlib.sha256(repr(texts).encode()).hexdigest()[:8]


def build(kind, params, env=os.environ, log=None):
    """-> program. Built again only if a source has changed"""
    top, main = KINDS[kind]
    rtl = Path(env.get("RTL", ROOT / "rtl/soc"))
    params = dict(params)
    one = int(params.pop("ONE_CLOCK", 0))
    src = sources(rtl, one) + [HERE / f"{top}.sv"]                       # ONE_CLOCK=1: plain registers instead of ss_port, all tiles on one clock
    tag = "_".join([kind] + (["one"] if one else []) + [f"{k}{v}" for k, v in sorted(params.items())] + ([env["TAG"]] if env.get("TAG") else []))
    d = Path(env.get("BUILD_ROOT", ROOT / "build/soc_mesh")) / tag
    d.mkdir(parents=True, exist_ok=True)
    stamp = digest(src) + digest([HERE / main, *HERE.glob("*.h")])
    prog = d / f"V{top}"
    lock = open(d / "lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)                                    # two calls at the same time: the second one waits and finds the program ready
    if prog.exists() and (d / "stamp").exists() and (d / "stamp").read_text() == stamp:
        return prog, digest(src)
    defs = [f"-D{k}={v}" for k, v in params.items() if k in PROG[kind]] + (["-DONE_CLOCK=1"] if one else [])
    cmd = ["verilator", "--cc", "--exe", "--build", "-j", env.get("JOBS", "1"), "--assert", "--no-timing", "-O3", "--x-assign", "unique", "--x-initial", "unique",
           "--output-split", "0", "--output-split-cfuncs", "5000", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *WARN, "--top-module", top, "--Mdir", str(d), "-o", prog.name,
           "-MAKEFLAGS", f"OPT_FAST={env.get('SIM_OPT', '-O2')} OPT_SLOW=-O0 OPT_GLOBAL=-O1", "-CFLAGS", " ".join(["-std=c++20", "-DVL_USER_STOP", f"-I{HERE}", *defs]), *env.get("VFLAGS", "").split(), *[f"-G{k}={v}" for k, v in params.items()], *map(str, src), str(HERE / main)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    (d / "build.log").write_text(" ".join(cmd) + "\n" + out.stdout + out.stderr)
    if out.returncode:
        print((out.stdout + out.stderr)[-6000:], file=log or sys.stderr)
        raise RuntimeError(f"build of {tag} failed, see {d}/build.log")
    (d / "stamp").write_text(stamp)
    return prog, digest(src)


def run(prog, opts, limit=1200):
    """-> (exit code, results as dictionaries, whole text)"""
    try:
        p = subprocess.run([str(prog), *[f"{k}={v}" for k, v in opts.items()]], capture_output=True, text=True, timeout=limit)
        text, code = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        text, code = (e.stdout or b"").decode() + "\ntime is over", 124
    return code, [json.loads(x[7:]) for x in text.splitlines() if x.startswith("RESULT ")], text


def main():
    kind, args = sys.argv[1], dict(a.split("=", 1) for a in sys.argv[2:])
    params = {k: v for k, v in args.items() if k.isupper() or k[0].isupper()}
    opts = {k: v for k, v in args.items() if k not in params}
    a, _, b = opts.pop("seeds", "1-5").partition("-")
    prog, rtl = build(kind, params)
    bad = 0
    for seed in range(int(a), int(b or a) + 1):
        t = time.time()
        code, res, text = run(prog, {**opts, "seed": seed})
        bad |= code != 0
        if code: print(text[-3000:])
        for r in res:
            r = {**r, **{k: int(v) for k, v in params.items()}, **{k: v for k, v in opts.items() if k not in r}, "seconds": round(time.time() - t, 1), "rtl": rtl, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
            print(json.dumps(r), flush=True)
            if os.environ.get("RESULTS"):
                with open(os.environ["RESULTS"], "a") as f: f.write(json.dumps(r) + "\n")
    print("FAILED" if bad else "all runs passed")
    sys.exit(bad)


if __name__ == "__main__":
    main()
