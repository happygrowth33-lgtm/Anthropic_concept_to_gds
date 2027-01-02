#!/usr/bin/env python3
"""Bench of the memory node (mem_node, mem_end with hbm_ctrl and the HBM4 model): C++ around Verilator, no cocotb.

  python tb/soc/mem/run.py stand seeds=1-5 mode=random            the bench against a stand-in in C++, no RTL: seconds
  python tb/soc/mem/run.py stand faults                           every fault planted in the stand-in, one after another: the bench has to see each of them
  python tb/soc/mem/run.py conv                                   the conversion of ref.h against fractions
  python tb/soc/mem/run.py convrtl                                the circuit mem_conv alone: every scale, code and place in the word
  python tb/soc/mem/run.py far seeds=1-5 mode=random              mem_port in the far form (one clock) with hbm_ctrl and the device models; near: two clocks and REPS stations
  python tb/soc/mem/run.py near seeds=1-5 mode=r23 cycles=200000 rw=.75 share=0       beside the ring link; period_e=, drift=, jitter=: the second clock
  python tb/soc/mem/run.py far MD=256 mode=read rate=.5           short words and one pseudo-channel: quick to build, no conversion
  python tb/soc/mem/run.py half mode=att seeds=1-3                32 tiles, 16 ports, 48 nodes of the mesh on one clock (half.cpp): R9; mode=mat ring=.755 share=0: R10. halfnear: ports with the near link
  python tb/soc/mem/run.py near MD=256 EASY=1 mode=read hwr=.3    a simple memory in place of the controller and the stack: what node and link can do alone (R11)
  python tb/soc/mem/run.py link                                   the near link alone, nine pairs of clocks (tb_link.sv)
name=value is an option of the program (mem.cpp), NAME=value a parameter of the bench module.
  BUILD_ROOT folder for the builds (default build/soc_mem)   RTL folder with the RTL (default rtl/soc)   RESULTS file for the results, one line of JSON each
  another controller: RTL_BASE folder with hbm/, TB_HBM folder with its device models, VFLAGS=+define+HBM_PIECES if it reads single words (then whole=0)"""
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
HBM = Path(os.environ.get("TB_HBM", HERE.parents[1] / "hbm"))               # device models


def rec_h(d, rtl):
    """positions of the fields from the package that the circuits use"""
    text = re.sub(r"//[^\n]*", "", (rtl / "soc_rec_pkg.sv").read_text())
    names = re.findall(r"\b([A-Z]\w*)\s*=\s*('h[0-9A-Fa-f]+|\d+)", text)
    f = d / "rec.h"
    new = "#pragma once\n" + "".join(f"static constexpr int {n} = {'0x' + v[2:] if v[0] == chr(39) else v};\n" for n, v in names)
    if not f.exists() or f.read_text() != new: f.write_text(new)


WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]   # as in tb/run.py
PKG = ["hbm/hbm_pkg.sv", "tb:hbm4_pkg.sv", "tb:hbm4_cfg_pkg.sv", "soc/soc_rec_pkg.sv", "soc/mesh_pkg.sv", "soc/mem_pkg.sv"]


def sources(rtl, easy=False):
    """packages in order, then folders in which the other modules are found by their names; easy: the simple memory in place of the controller and the devices"""
    base = Path(os.environ.get("RTL_BASE", ROOT / "rtl"))
    pk = [(HBM / f[3:]) if f.startswith("tb:") else rtl / f[4:] if f.startswith("soc/") else base / f for f in PKG]
    pk = [f for f in pk if f.exists()]
    pk += [f for f in (*sorted(rtl.glob("mem_*.sv")), *(rtl / f"{n}.sv" for n in ("soc_sync", "link_hello", "link_word", "gray_port", "beat_pack"))) if f not in pk]
    pk += [HERE / "easy_hbm.sv"] if easy else []
    dirs = [base / "hbm", base, HBM]
    used = [*pk, *sorted((base / "hbm").glob("*.sv")), base / "ram_1r1w.sv", *sorted(HBM.glob("hbm4_p*.sv")), HERE / "tb_mem.sv", HERE / "mem.vlt"]
    return pk, dirs, used


def digest(files):
    texts = [re.sub(r"//[^\n]*|/\*.*?\*/|\s+", " ", f.read_text(), flags=re.S).split() for f in sorted(set(files), key=lambda f: f.name)]
    return hashlib.sha256(repr(texts).encode()).hexdigest()[:8]


def build(near, params, top, rtl, env=os.environ, lint=False):
    """-> program, digest of the RTL. Built again only if a source has changed"""
    params = {"MD": 2048, "GI_W": 8, **({"REPS": 28} if near else {}), **{k: int(v) for k, v in params.items()}, "NEAR": int(near)}
    tag = "_".join(["near" if near else "far"] + [f"{k}{v}" for k, v in sorted(params.items()) if k != "NEAR"] + ([env["TAG"]] if env.get("TAG") else []))
    d = top / tag
    d.mkdir(parents=True, exist_ok=True)
    rec_h(d, rtl)
    pk, dirs, used = sources(rtl, params.get("EASY"))
    dig = digest(used)
    base = [*WARN, "--assert", "--no-timing", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *env.get("VFLAGS", "").split(), "--top-module", "tb_mem", *[f"-G{k}={v}" for k, v in params.items()],
            *[a for p in dirs for a in ("-y", str(p))], str(HERE / "mem.vlt"), *map(str, pk), str(HERE / "tb_mem.sv")]
    if lint:
        out = subprocess.run(["verilator", "--lint-only", *base], capture_output=True, text=True)
        print((out.stdout + out.stderr)[-12000:])
        return out.returncode, dig
    stamp = dig + digest([HERE / "mem.cpp", HERE / "world.h", HERE / "ref.h", HERE / "rtl.h", HERE.parent / "mesh/bench.h"]) + env.get("VFLAGS", "")
    prog = d / "mem"
    with open(d / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if prog.exists() and (d / "stamp").exists() and (d / "stamp").read_text() == stamp: return prog, dig
        cmd = ["verilator", "--cc", "--exe", "--build", "-j", env.get("JOBS", "1"), "-O3", "--x-assign", "unique", "--x-initial", "unique", "--output-split", "20000", "--output-split-cfuncs", "5000", "--Mdir", str(d), "-o", "mem",
               "-MAKEFLAGS", f"OPT_FAST={env.get('SIM_OPT', '-O2')} OPT_SLOW=-O0 OPT_GLOBAL=-O1",
               "-CFLAGS", " ".join(["-std=c++20", "-DVL_USER_STOP", f"-DMD={params['MD']}", f"-I{HERE}", f"-I{d}", *(["-DNEAR_FORM"] if near else []), *env.get("CDEFS", "").split()]), *base, str(HERE / "mem.cpp")]
        out = subprocess.run(cmd, capture_output=True, text=True)
        (d / "build.log").write_text(" ".join(cmd) + "\n" + out.stdout + out.stderr)
        if out.returncode:
            print((out.stdout + out.stderr)[-6000:], file=sys.stderr)
            raise SystemExit(f"build of {tag} failed, see {d}/build.log")
        (d / "stamp").write_text(stamp)
    return prog, dig


def build_half(near, params, top, rtl, env=os.environ):
    """half.cpp: two models; the memory port comes from the build of `far MD=256` (`near MD=256`), the mesh node on one clock is a library of its own"""
    d = top / "_".join(["half", "near" if near else "far", *(f"{k}{v}" for k, v in sorted(params.items()))])
    d.mkdir(parents=True, exist_ok=True)
    rec_h(d, rtl)
    port, dig = build(near, {**params, "MD": 256}, top, rtl, env)
    port = port.parent
    mesh = [rtl / f"{n}.sv" for n in ("soc_rec_pkg", "mesh_pkg", "soc_sync", "link_hello", "link_word", "own_port", "mesh_router", "mesh_node")] + [HERE.parent / "mesh/one_clock.sv", HERE / "tb_sock.sv"]
    stamp = dig + digest([*mesh, HERE / "half.cpp", HERE / "ref.h", HERE.parent / "mesh/bench.h"])
    prog = d / "half"
    if prog.exists() and (d / "stamp").exists() and (d / "stamp").read_text() == stamp: return prog, dig
    warn = [*WARN, "-Wno-fatal", "--assert", "--no-timing", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM"]
    cmd = ["verilator", "--cc", "--build", "-j", env.get("JOBS", "1"), "-O3", "--x-assign", "unique", "--x-initial", "unique", "--Mdir", str(d / "tb_sock"), *warn, "--top-module", "tb_sock", "-GMD=256",
           "-MAKEFLAGS", f"OPT_FAST={env.get('SIM_OPT', '-O2')} OPT_SLOW=-O0 OPT_GLOBAL=-O1", "-CFLAGS", "-std=c++20 -DVL_USER_STOP", *map(str, mesh)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    (d / "tb_sock.log").write_text(" ".join(cmd) + "\n" + out.stdout + out.stderr)
    if out.returncode: raise SystemExit(f"build of tb_sock failed, see {d}/tb_sock.log\n" + (out.stdout + out.stderr)[-3000:])
    v = root_of_verilator()
    lib = lambda e, n: str(next(e.glob(f"V{n}__ALL.a"), None) or next(e.glob(f"libV{n}.a")))
    subprocess.run(["g++", "-std=c++20", env.get("SIM_OPT", "-O2"), "-Wall", "-DVL_USER_STOP", "-DMD=256", f"-I{d}", f"-I{port}", f"-I{d}/tb_sock", f"-I{HERE}", f"-isystem{v}/include", f"-isystem{v}/include/vltstd", str(HERE / "half.cpp"),
                    lib(port, "tb_mem"), lib(d / "tb_sock", "tb_sock"), str(next(port.glob("libverilated.a"))), "-pthread", "-latomic", "-o", str(prog)], check=True)
    (d / "stamp").write_text(stamp)
    return prog, dig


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
    if kind == "convrtl":                                               # the circuit mem_conv alone against the same table
        d = top / "conv_rtl"
        d.mkdir(parents=True, exist_ok=True)
        rec_h(d, rtl)
        subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "1", *WARN, "--top-module", "mem_conv", "--Mdir", str(d), "-o", "conv", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O0",
                        "-CFLAGS", f"-std=c++20 -DVL_USER_STOP -I{HERE} -I{d}", str(rtl / "mem_conv.sv"), str(HERE / "conv.cpp")], check=True, stdout=subprocess.DEVNULL)
        code = 0
        for opts in ({"seed": 1}, {"seed": 2}, {"plant": 1}):
            c, res, text = run(d / "conv", opts)
            print(text, end="")
            code |= (c == 0) if "plant" in opts else c != 0
        print("FAILED" if code else "all runs passed, the planted mistake was seen")
        sys.exit(code)
    if kind == "link":                                                  # the near link alone
        d = top / "link"
        d.mkdir(parents=True, exist_ok=True)
        src = [ROOT / "rtl/hbm/hbm_pkg.sv", *(rtl / f"{n}.sv" for n in ("soc_rec_pkg", "mesh_pkg", "mem_pkg")), ROOT / "rtl/ram_1r1w.sv",
               *(rtl / f"{n}.sv" for n in ("soc_sync", "link_hello", "link_word", "gray_port", "beat_pack", "mem_link")), HERE / "tb_link.sv"]
        subprocess.run(["verilator", "--binary", "--timing", "--assert", "-O3", "-j", os.environ.get("JOBS", "1"), "-CFLAGS", "-fcoroutines -std=c++20", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0", "-Wall", "-Wno-fatal", "-Wno-lint",
                        "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *map(str, src), "--top-module", "tb_link", "--Mdir", str(d)], check=True, capture_output=True)
        bad = 0
        for seed, (pn, pe) in enumerate(((1000, 1010), (1000, 1000), (1010, 1000), (1000, 1050), (1000, 700), (600, 1000), (1000, 2600), (2600, 1000), (1000, 950)), 1):
            p = subprocess.run([str(d / "Vtb_link"), f"+pn={pn}", f"+pe={pe}", f"+seed={seed}", f"+cycles={opts.get('cycles', 20000)}"], capture_output=True, text=True)
            line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT")), "no result")
            ok = p.returncode == 0 and ", faults 0," in line
            bad += not ok
            print(line if ok else (p.stdout + p.stderr)[-1500:], flush=True)
        print("FAILED" if bad else "all runs passed")
        sys.exit(bad != 0)
    if kind == "stand":
        prog = build_stand(top / "stand", rtl)
        if "faults" in words:
            missed = []
            for n in range(1, 28):
                found = None
                for m in opts.get("modes", "random,r23,quarters,flood,conv").split(","):
                    for seed in range(1, 4):
                        code, res, text = run(prog, {"mode": m, "seed": seed, "cycles": opts.get("cycles", 20000), "fault": n, "show": 1, "gi": 15 if seed == 2 else 8})
                        if code: found = (m, seed, res[0]["first"] if res else text[-200:]); break
                    if found: break
                print(f"fault {n:2d}: " + (f"seen in {found[0]}, seed {found[1]}: {found[2]}" if found else "MISSED"), flush=True)
                if not found: missed.append(n)
            sys.exit(bool(missed))
        dig = None
    elif kind in ("half", "halfnear"):
        prog, dig = build_half(kind == "halfnear", params, top, rtl)
    elif kind in ("far", "near"):
        prog, dig = build(kind == "near", params, top, rtl, lint="lint" in words)
        if "lint" in words: sys.exit(prog)
    else: sys.exit(__doc__)
    bad = 0
    for seed in seeds_of(opts):
        code, res, text = run(prog, {**opts, "seed": seed})
        bad |= code != 0
        if code: print(text[-3000:])
        for r in res: say({**r, **{k: v for k, v in opts.items() if k not in r}, **params, "rtl": dig, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())})
    print("FAILED" if bad else "all runs passed")
    sys.exit(bad)


if __name__ == "__main__":
    main()
