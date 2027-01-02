#!/usr/bin/env python3
"""Runs the bench of the shell. Exit code 0 only if every test passed.

  run.py            quick: the parts alone (tb_parts.sv), then 1,500 copies and a stop at every 3rd cycle (two builds, about a minute on an idle machine)
  run.py long       the parts with 20 start values, 10,000 copies, a stop at EVERY cycle, an error at every beat, and 60 copies with the true chunks of 2 MiB (three builds)
  run.py mutants    plants one mistake after the other in a copy of the circuits and demands that the quick test finds it (one build each)
  run.py mutants NAME ...   only these

Needs Verilator 5 and cocotb 2. BUILD_ROOT = where the builds go (default: build/ of the repository, which git ignores); JOBS = 2."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

import mutants

HERE = Path(__file__).resolve().parent
RTL = HERE.parents[1] / "rtl/shell"
BUILD = Path(os.environ.get("BUILD_ROOT", HERE.parents[3] / "build")) / "kv260_shell"


def build(name, rtl, params):
    b = BUILD / name
    shutil.rmtree(b, ignore_errors=True)
    b.mkdir(parents=True)
    vlt = b / "public.vlt"
    vlt.write_text('`verilator_config\npublic_flat_rw -module "tb_shell" -var "*"\n')
    r = get_runner("verilator")
    cmds = r._build_command
    jobs = os.environ.get("JOBS", "2")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if i and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in cmds()]
    r.build(sources=sorted(rtl.glob("*.sv")) + [rtl / "xs_copy_top.v", HERE / "tb_shell.sv"], hdl_toplevel="tb_shell", build_dir=b, always=True, parameters=params,
            build_args=["-Wall", "-Wno-fatal", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-MULTIDRIVEN", "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND",
                        "--timescale", "1ns/1ps", "-O3", "-j", jobs, "-CFLAGS", "-O2"], log_file=b / "build.log")
    return r, b


def test(r, b, only=None, **env):
    res = r.test(hdl_toplevel="tb_shell", hdl_toplevel_lang="verilog", test_module="test_shell", build_dir=b, test_dir=b, test_filter=only,
                 extra_env={"PYTHONPATH": str(HERE), "PYTHONDONTWRITEBYTECODE": "1"} | {k: str(v) for k, v in env.items()}, log_file=b / "run.log")
    n, bad = get_results(res)
    for line in (b / "run.log").read_text().splitlines():
        if "RESULT" in line: print("   ", line[line.index("RESULT"):])
    return n, bad


def parts(rtl, seeds, **params):
    """Masters, register bridge and CRC alone. Number of start values that failed."""
    b = BUILD / "parts"
    shutil.rmtree(b, ignore_errors=True)
    b.mkdir(parents=True)
    with open(b / "build.log", "w") as log:
        subprocess.run(["verilator", "--binary", "--timing", "-O3", "-j", os.environ.get("JOBS", "2"), "-CFLAGS", "-fcoroutines", "-CFLAGS", "-O2", "-Wno-fatal", "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND",
                        "--top", "tb_parts", "--Mdir", b / "obj", HERE / "tb_parts.sv", *(rtl / f for f in ("xs_rd.sv", "xs_wr.sv", "xs_axil.sv", "xs_crc32.sv"))], check=True, stdout=log, stderr=log)
    bad, first = 0, ""
    for s in range(1, seeds + 1):
        r = subprocess.run([b / "obj/Vtb_parts", *(f"+{k}={v}" for k, v in params.items()), f"+SEED={s}"], capture_output=True, text=True, timeout=1200)
        ok = r.returncode == 0 and "\nPASS parts" in r.stdout and r.stdout.count("RESULT") == 4
        for x in r.stdout.splitlines():
            if "RESULT" in x and (s == 1 or not ok) and rtl == RTL: print("   ", x)
        if not ok:
            bad += 1
            first = first or next((x for x in r.stdout.splitlines() if x.startswith("xs_")), f"exit code {r.returncode}")
            if rtl == RTL: print("   ", f"start value {s}:", *[x for x in r.stdout.splitlines() if x.startswith(("xs_", "FAIL"))], sep="\n    ")
    shutil.rmtree(b)
    return bad, first


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "quick"
    t0 = time.time()
    fails = total = 0
    if what in ("quick", "long"):
        jobs = [("small", dict(CHUNK_LG=13, SLOTS=16), None, dict(N=1500, STEP=3) if what == "quick" else dict(N=10000, STEP=1))]
        if what == "long": jobs.append(("true", dict(CHUNK_LG=21, SLOTS=8), r"\.(registers|copies|refused)$", dict(N=60)))
        bad, _ = parts(RTL, 1 if what == "quick" else 20, N=20000, NA=1000000)
        total, fails = 1, int(bad > 0)
        for name, par, only, env in jobs:
            r, b = build(name, RTL, par)
            n, bad = test(r, b, only, **env)
            total, fails = total + n, fails + bad
            if not bad and not os.environ.get("KEEP"): shutil.rmtree(b)
            elif bad: print(f"    log: {b / 'run.log'}")
        ok = fails == 0 and total == {"quick": 10, "long": 13}[what]       # a test that did not run is no pass
        print(f"{'PASS' if ok else 'FAIL'} shell {what}: {total - fails} of {total} tests, {time.time() - t0:.0f} s")
    elif what == "mutants":
        both = mutants.ALL | mutants.PARTS
        names = sys.argv[2:] or list(both)
        for m in names:
            src = BUILD / "mutant_rtl"
            shutil.rmtree(src, ignore_errors=True)
            shutil.copytree(RTL, src)
            file, old, new = both[m]
            text = (src / file).read_text()
            if text.count(old) != 1: sys.exit(f"{m}: the text to change stands {text.count(old)} times in {file}")
            (src / file).write_text(text.replace(old, new))
            if m in mutants.PARTS:
                bad, first = parts(src, 1, N=8000, NA=400000)
                print(f"{'found' if bad else 'MISSED'} {m}: parts: {first}", flush=True)
                total, fails = total + 1, fails + (bad == 0)
                shutil.rmtree(src)
                continue
            r, b = build("mutant", src, dict(CHUNK_LG=13, SLOTS=16))
            n, bad = test(r, b, None, N=300, STEP=7)
            log = (b / "run.log").read_text()
            hit = [t for t in ("registers", "copies", "crc_and_pattern", "stop_everywhere", "errors", "refused", "late_register", "stopped_and_error", "dead_register") if f"test_shell.{t} failed" in log]
            print(f"{'found' if bad else 'MISSED'} {m}: {', '.join(hit)}", flush=True)
            total, fails = total + 1, fails + (bad == 0)
            shutil.rmtree(b)
            shutil.rmtree(src)
        ok = fails == 0
        print(f"{'PASS' if ok else 'FAIL'} shell mutants: {total - fails} of {total} found, {time.time() - t0:.0f} s")
    else: sys.exit(__doc__)
    sys.exit(0 if ok else 1)


if __name__ == "__main__": main()
