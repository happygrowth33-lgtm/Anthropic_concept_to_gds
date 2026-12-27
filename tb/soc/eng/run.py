#!/usr/bin/env python3
"""Builds the bench of the engine adapter and runs scenarios of test_eng.py on it.

  python tb/soc/eng/run.py ref                                 the reference tests itself
  python tb/soc/eng/run.py beh [scenario ..] [seeds=1-5]        stand-in of the adapter + stand-in of the engine: is the bench right?
  python tb/soc/eng/run.py faults                              faults planted in the stand-in: the bench has to turn red
  python tb/soc/eng/run.py rtl [scenario ..] [seeds=1-5]        the circuit + stand-in of the engine: 2 to 16 channels, any order and rate
  python tb/soc/eng/run.py engine [scenario ..]                 the circuit + the real expert engine with models of flash and HBM
Environment: BUILD (folder for builds and runs), FAULT=n (planted fault of the stand-in), RTL (another folder with rtl/, for mutate.py), KEEP=1 (keep the files of good runs), REUSE=1
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(1, str(HERE.parent))
from package_sources import package_sources
RTL = Path(os.environ.get("RTL", ROOT))
BUILD = Path(os.environ.get("BUILD", ROOT / "build/soc_eng"))
WARN = ["-Wall", "-Wno-fatal", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND", "-Wno-VARHIDDEN", "-Wno-INITIALDLY", "-Wno-UNDRIVEN", "-Wno-TIMESCALEMOD", "-Wno-PROCASSINIT", "-Wno-SYNCASYNCNET"]
DIES = dict(demo=dict(LOW=2, HALF=0, VT=1, DIE=0, PORT_LG=1, COL_LG=1, YA0=0, YA1=0, YB0=0, YB1=0, CTL_X=0, CTL_Y=3, VEC_Y=3),
            chip=dict(LOW=2, HALF=1, VT=3, DIE=1, PORT_LG=4, COL_LG=3, YA0=5, YA1=0, YB0=7, YB1=12, CTL_X=0, CTL_Y=6, VEC_Y=6))


def engine_standin(build):
    """the port list of the real engine in front of the body of the stand-in"""
    s = package_sources([RTL / "rtl/engine/expert_engine.sv"], build, RTL)[0].read_text()
    a = s.index("module expert_engine")
    head = s[a:s.index("\n);", a) + 3]
    out = build / "eng_beh.sv"
    out.write_text("`default_nettype none\n" + head + "\n" + (HERE / "eng_beh.svh").read_text())
    return out


def libs(): return [x for d in ("engine", "npu", "soc", "") for x in ("-y", str(RTL / "rtl" / d))]


def sources(kind, build):
    r = RTL / "rtl"
    pkg = r / "engine/eng_pkg.sv"
    src = [pkg, r / "soc/soc_rec_pkg.sv"]
    if kind == "beh": src += [HERE / "adapter_beh.sv", engine_standin(build)]
    else:
        src += [r / "soc/eng_adapter_pkg.sv", r / "soc/soc_sync.sv"] + [f for f in sorted((r / "soc").glob("eng_adapter*.sv")) + sorted((r / "soc").glob("eng_act*.sv")) if not f.name.endswith("_pkg.sv")]
        if kind == "rtl": src += [engine_standin(build)] + [r / "ram_1r1w.sv"]
        else:
            src += [f for f in sorted((r / "engine").glob("*.sv")) if f != pkg] + sorted((r / "vec").glob("*.sv")) + sorted(r.glob("*.sv")) + sorted((r / "npu").glob("*.sv"))
            src += [ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/hbm_model.sv"]
    if kind == "engine":
        src = package_sources(src, build, RTL)
    return [f for f in src if f.exists()] + [HERE / "net_model.sv", HERE / "copy_beh.sv", HERE / "tb_eng.sv"]


def lint(kind, die, **par):
    """warnings of the files of the circuit only"""
    b = BUILD / "lint"
    b.mkdir(parents=True, exist_ok=True)
    cmd = ["verilator", "--lint-only", "--timing", "--assert", *WARN, "--top-module", "tb_eng", *[f"-G{k}={v}" for k, v in {**DIES[die], **par}.items()], *(["+define+ENGINE_REAL"] if kind == "engine" else []), *(libs() if kind == "rtl" else []), *map(str, sources(kind, b))]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def build(kind, die="demo", tag="", **par):
    """-> path of the program"""
    par = {**DIES[die], **par}
    name = "_".join([kind, die] + [f"{k}{v}" for k, v in par.items() if k not in DIES[die]] + ([tag] if tag else []))
    b = BUILD / name
    b.mkdir(parents=True, exist_ok=True)
    exe = b / "Vtb_eng"
    if os.environ.get("REUSE") and exe.exists(): return exe
    cmd = ["verilator", "--binary", "--timing", "--timescale", "1ns/1ps", "--assert", "-O3", *WARN, "--top-module", "tb_eng", "-Mdir", str(b), "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique",
           "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O1", *[f"-G{k}={v}" for k, v in par.items()]]
    if kind == "engine": cmd += ["+define+ENGINE_REAL"]
    if kind == "rtl": cmd += libs()
    cmd += [f"+define+{d}" for d in os.environ.get("DEFINES", "").split()] + [str(f) for f in sources(kind, b)]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "OBJCACHE": os.environ.get("OBJCACHE", "ccache")})
    (b / "build.log").write_text(p.stdout + p.stderr)
    if p.returncode: sys.exit("\n".join([x for x in (p.stdout + p.stderr).splitlines() if "%Error" in x or "error:" in x][:20]) + f"\nbuild failed, see {b / 'build.log'}")
    print(f"built {name} in {time.time() - t:.0f} s", flush=True)
    return exe


def simulate(exe, work, plus, timeout=600):
    """-> text of the run"""
    p = subprocess.run([str(exe), f"+work={work}", f"+verilator+seed+{plus.get('seed', 1)}", "+verilator+rand+reset+2", *[f"+{k}={v}" for k, v in plus.items()]], capture_output=True, text=True, timeout=timeout)
    text = p.stdout + p.stderr
    (Path(work) / "run.log").write_text(text)
    if p.returncode and "Assertion failed" not in text and "%Error" not in text: text += f"\n%Error: the program ended with {p.returncode}"
    return text


def main():
    sys.path[1:1] = [str(HERE), str(ROOT / "tb"), str(ROOT / "tb/vec"), str(ROOT / "tb/engine"), str(ROOT / "tools/soc")]
    if len(sys.argv) < 2: sys.exit(__doc__)
    kind, rest = sys.argv[1], sys.argv[2:]
    if kind == "ref":
        import ref_adapter
        return ref_adapter.self_test()
    import test_eng
    if kind == "faults":                                                # planted in the stand-in: do they turn the bench red?
        left = test_eng.planted()
        return sys.exit(f"not seen: {left}") if left else print(f"all {len(test_eng.BAD)} faults of the stand-in are seen")
    if kind == "lint":
        code, text = lint(rest[0] if rest else "rtl", rest[1] if len(rest) > 1 else "demo", NCH=int(rest[2]) if len(rest) > 2 else 2)
        print(text[-6000:]); return sys.exit(code)
    opt = dict(a.split("=") for a in rest if "=" in a)
    names = [a for a in rest if "=" not in a] or [n for n, s in test_eng.SCENARIOS.items() if kind in {**test_eng.FIXED, **s}["kinds"]]
    lo, _, hi = opt.pop("seeds", "1").partition("-")
    bad = 0
    for n in names:
        for seed in range(int(lo), int(hi or lo) + 1):
            ok = test_eng.play(kind, n, seed, {k: int(v) for k, v in opt.items()})
            bad += not ok
    if bad: sys.exit(f"{bad} runs failed")


if __name__ == "__main__":
    main()
