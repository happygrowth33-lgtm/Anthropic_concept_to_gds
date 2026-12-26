#!/usr/bin/env python3
"""Plants faults in the memory port, one at a time, and looks whether the bench finds each of them.

  python tb/soc/mem/mutate.py                   all
  python tb/soc/mem/mutate.py near conv         only those of these builds
  python tb/soc/mem/mutate.py list              what there is

All faults of a build go into one copy of the RTL; a number that the program reads from the environment switches one of them on, so every build is made once, and the same
program has to pass without a fault. Environment as in run.py; WORK_DIR: folder for the copies. Exit code 1 if a fault was not found or if the RTL without a fault fails."""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import run as bench

HERE = Path(__file__).resolve().parent
# name: near form, parameters of the build, runs (options, number of seeds). A fault counts as found when one of these runs fails
BENCH = {
    "far":  (0, {"MD": 256}, [({"mode": "random", "cycles": 12000}, 3), ({"mode": "r23", "cycles": 12000}, 3), ({"mode": "flood", "cycles": 12000}, 3), ({"mode": "regs", "cycles": 6000}, 1)]),
    "near": (1, {"MD": 256, "REPS": 28}, [({"mode": "random", "cycles": 12000, "period_e": 1013}, 4), ({"mode": "flood", "cycles": 12000, "period_e": 1050}, 3), ({"mode": "read", "cycles": 12000, "period_e": 1000}, 2)]),
    "conv": (0, {"MD": 2048}, [({"mode": "conv", "cycles": 6000}, 2), ({"mode": "random", "cycles": 6000}, 2)]),
}
# build, file, what is wrong, text, text with the fault: `$F` is 1 when the fault is switched on
FAULTS = []
# Changes that do no harm in this design, with the reason. They run as well and must not be found: if one is, the reason is wrong
HARMLESS = {}
PKG = """// Only in the copy for the search for faults: which one is switched on
`default_nettype none
package fault_pkg;
    import "DPI-C" pure function int planted_fault();
endpackage
`default_nettype wire
"""


def plant(text, old, new, what):
    if text.count(old) != 1: raise SystemExit(f"mutate.py is out of date: `{old}` stands {text.count(old)} times in the RTL ({what})")
    return text.replace(old, new)


def tries(prog, runs, fault):
    """-> (found, by which run, first message)"""
    for opts, seeds in runs:
        for seed in range(1, seeds + 1):
            os.environ["FAULT"] = str(fault)
            code, res, text = bench.run(prog, {**opts, "seed": seed, "show": 1, "limit": 8000}, 900)
            if code:
                said = next((r["first"] for r in res if r.get("first")), "")
                rtl = next((x.split("Assertion failed", 1)[1].split(": ", 1)[-1] for x in text.splitlines() if "%Error" in x and "Assertion failed" in x), "")
                if rtl: said = "assertion: " + rtl + (" | " + said if said else "")
                return True, f"{' '.join(f'{k}={v}' for k, v in opts.items())} seed={seed}", said or (text.strip().splitlines() or [f"exit code {code}"])[-1]
    return False, "", ""


def main():
    want = sys.argv[1:]
    if want == ["list"]:
        for b, f, what, *_ in FAULTS: print(f"{b:6} {f:14} {what}")
        return 0
    only = {int(w) for w in want if w.isdigit()}
    want = [w for w in want if not w.isdigit()]
    rtl = Path(os.environ.get("RTL", HERE.parents[2] / "rtl/soc"))
    top = Path(os.environ.get("BUILD_ROOT", HERE.parents[2] / "build/soc_mem"))
    work = Path(os.environ.get("WORK_DIR", top)) / "faults"
    bad = n = 0
    for b, (near, params, runs) in BENCH.items():
        if want and b not in want: continue
        copy = work / b
        shutil.rmtree(copy, ignore_errors=True)
        copy.mkdir(parents=True)
        for f in rtl.glob("*.sv"): shutil.copy(f, copy)
        (copy / "fault_pkg.sv").write_text(PKG)
        for i, (bb, f, what, old, new) in enumerate(FAULTS, 1):
            if bb == b: (copy / f).write_text(plant((copy / f).read_text(), old, new.replace("$F", f"(fault_pkg::planted_fault() == {i})"), what))
        prog, _ = bench.build(near, params, top, copy, {**os.environ, "TAG": "faults", "VFLAGS": f"-Wno-fatal -Wno-lint -Wno-style {copy / 'fault_pkg.sv'}", "CDEFS": "-DFAULTS"})
        found, by, said = (False, "", "") if only else tries(prog, runs, 0)
        print(f"{b:5} without a fault: {'FAILS, ' + by + ': ' + said[:300] if found else 'passes'}", flush=True)
        bad += found
        for i, (bb, f, what, *_) in enumerate(FAULTS, 1):
            if bb != b or (only and i not in only): continue
            t = time.time()
            found, by, said = tries(prog, runs, i)
            why = HARMLESS.get(what)
            n += not why; bad += found if why else not found
            print(f"{b:5} {i:2} {'found    ' if found else 'no harm  ' if why else 'NOT FOUND'} {f}: {what}  [{by}: {said[:170]}]{'  ' + why if why else ''}", flush=True)
            if os.environ.get("RESULTS"):
                with open(os.environ["RESULTS"], "a") as h: h.write(json.dumps({"bench": "mem mutate", "what": what, "file": f, "build": b, "found": found, "run": by, "first": said[:200], "harmless": why, "seconds": round(time.time() - t, 1), "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}) + "\n")
    print(f"{n} faults planted, " + ("all found" if not bad else f"{bad} PROBLEMS"))
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
