#!/usr/bin/env python3
"""Two proofs. mesh_router treats every word as soc.md 5.4 says: any header, any place in the mesh, any order of events, for all times (prove_router.sv).
Two ss_port back to back never have a queue that overflows and never lose or invent a credit, whatever the units do (prove_link.sv; phase at rest).

  python tb/soc/mesh/prove.py                 router in both planes, real mesh, queues of 12 words, then the link
  python tb/soc/mesh/prove.py mem Y_MID=1 TURN_N=1 TURN_S=1       one plane, another mesh
  python tb/soc/mesh/prove.py link            the link alone: induction from every state in which both sides are up; and 68 cycles from the reset, sides released at any time
  python tb/soc/mesh/prove.py link CYCLES=0   only the induction (seconds; the 68 cycles take minutes)
  python tb/soc/mesh/prove.py faults          the same with the faults that mutate.py plants in the router and in the link: each has to be found
For every plane of the router: induction over the cycles (every state in which the helpers h_* hold), the first cycles from the reset, and two situations that have to be reachable.
The round robin (a_turn) is only checked for the first cycles; for all times by router.cpp in simulation.
Tools as in formal/README.md: Yosys with slang (YOSYS), smtbmc (SMTBMC), Yices (folder in PATH or YICES). RTL and WORK_DIR as in run.py."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RTL = Path(os.environ.get("RTL", HERE.parents[2] / "rtl/soc"))
YOSYS, SMTBMC = os.environ.get("YOSYS", "yosys"), os.environ.get("SMTBMC", "yosys-smtbmc")
LABEL = {(f, i): m.group(1) for f in ("prove_router.sv", "prove_link.sv") for i, x in enumerate((HERE / f).read_text().splitlines(), 1)
         if (m := re.search(r"\b([arhc]_\w+): (?:assert|assume|cover)\b", x))}                  # file and line -> property
PLANES = {"mem": (0, 68), "second": (1, 58)}
# faults of mutate.py that the proof of the link cannot see: they are about data and clocks, and it has neither
BLIND = ("clock of the words not inverted", "output queue moves on although the word has not left")


def model(work, plane, params, rtl):
    if plane == "link": top, mine, names, params = "prove_link", "prove_link.sv", ["soc_sync.sv", "link_hello.sv", "link_word.sv", "ss_port.sv"], params
    else: top, mine, names, params = "mesh_router", "prove_router.sv", ["soc_rec_pkg.sv", "mesh_pkg.sv", "mesh_router.sv"], {"PLANE": PLANES[plane][0], "W": PLANES[plane][1] + 3, **params}
    turn = next(i for (f, i), n in LABEL.items() if n == "a_turn")
    s = ["plugin -i slang", f"read_slang --top {top} --std latest -DSYNTHESIS " + " ".join([f"-G {k}={v}" for k, v in params.items()] + [str(rtl / n) for n in names] + [str(HERE / mine)]),
         f"hierarchy -check -top {top}", "proc", "flatten", "setundef -undriven -anyseq", "opt_clean", "async2sync", "chformal -early", "delete -output o:*", "opt_clean -purge", "opt -full",
         "opt_clean -purge", "wreduce", "opt_clean -purge", "formalff -setundef -clk2ff -ff2anyinit", "opt_clean -purge", "setundef -undriven -anyseq", "opt -fast", "opt_clean -purge",
         "write_rtlil model.il", "opt_clean", "dffunmap", "write_smt2 -wires all.smt2", f"chformal -assert -remove a:src=*prove_router.sv:{turn}.*", "opt_clean -purge", "write_smt2 -wires ind.smt2"]
    (work / "model.ys").write_text("\n".join(s) + "\n")
    r = subprocess.run([YOSYS, "-Q", "-s", "model.ys"], cwd=work, capture_output=True, text=True)
    (work / "model.log").write_text(r.stdout + r.stderr)
    if r.returncode: sys.exit("Yosys failed\n" + "\n".join((r.stdout + r.stderr).splitlines()[-12:]))
    il = (work / "model.il").read_text()
    cells = re.findall(r"(prove_\w+\.sv):(\d+)\.[^\n]*\n(?:\s*attribute [^\n]*\n)*\s*cell \$(assert|assume|cover) ", il)
    have = {LABEL.get((f, int(line))) for f, line, _ in cells} | {"r_steady", "r_reset", "r_stays", "r_latest"}                    # only one of the two sets of rules is there
    return sum(k == "assert" for _, _, k in cells), sorted({n for (f, _), n in LABEL.items() if f == mine} - have)                 # some constructs make a property vanish without a word


def smtbmc(work, args, file, limit=1500):
    cmd = ([sys.executable] if SMTBMC.endswith(".py") else []) + [SMTBMC, "-s", "yices", "--unroll", "--noprogress", *args, file]
    env = dict(os.environ)
    if env.get("YICES"): env["PATH"] = str(Path(env["YICES"]).parent) + os.pathsep + env["PATH"]
    t = time.time()
    try: r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, env=env, timeout=limit)
    except subprocess.TimeoutExpired: return "time-out", [], time.time() - t
    log = r.stdout + r.stderr
    bad = sorted({LABEL.get((f, int(i)), i) for f, i in re.findall(r"(?:Assert failed in|Unreached cover statement) [^\n]*?(prove_\w+\.sv):(\d+)\.", log)})
    ok = re.search(r"Status: (PASSED|passed)", log)
    if not ok and not bad: bad = log.strip().splitlines()[-2:]
    return "pass" if ok else "fail", bad, time.time() - t


def prove(plane, params, rtl, depth=3, cover=True):
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as w:
        work = Path(w)
        n, lost = model(work, plane, params, rtl)
        out = {"asserts": n, "not_in_the_model": lost}
        out["first_cycles"], bad, t0 = smtbmc(work, ["-t", str(depth)], "all.smt2")
        out["induction"], bad1, t1 = smtbmc(work, ["-i", "-t", "1"], "ind.smt2") if not bad else ("not run", [], 0)
        t2 = 0
        if cover and not bad and not bad1: out["reachable"], bad, t2 = smtbmc(work, ["-c", "-t", "16"], "all.smt2")
        return {**out, "failed": bad + bad1, "seconds": round(t0 + t1 + t2, 1)}


def prove_link(params, rtl, cycles):
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as w:
        a, b = Path(w) / "steady", Path(w) / "start"
        a.mkdir(); b.mkdir()
        n, lost = model(a, "link", {"STEADY": 1, **params}, rtl)
        out = {"asserts": n, "not_in_the_model": lost}
        out["induction"], bad, t0 = smtbmc(a, ["-i", "-t", "1"], "all.smt2")
        t1 = 0
        if not bad and cycles:
            model(b, "link", {"STEADY": 0, **params}, rtl)
            out["cycles_from_reset"] = cycles
            out["first_cycles"], bad, t1 = smtbmc(b, ["-t", str(cycles)], "all.smt2")
        return {**out, "failed": bad, "seconds": round(t0 + t1, 1)}


def main():
    args = sys.argv[1:]
    params = dict(a.split("=", 1) for a in args if "=" in a)
    names = [a for a in args if "=" not in a]
    cycles = int(params.pop("CYCLES", 68))                              # of the link from its reset
    if "faults" in names:
        sys.path.insert(0, str(HERE))
        from mutate import FAULTS, plant
        missed = n = 0
        for b, f, what, old, new in FAULTS:
            if names != ["faults"] and ("link" if b == "link" else "router") not in names: continue
            if b not in ("router", "second", "link") or what in BLIND or "counter" in what or "round robin" in what: continue       # counters and the order of the round robin are not part of the proof
            with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as w:
                rtl = Path(w) / "rtl"
                shutil.copytree(RTL, rtl)
                (rtl / f).write_text(plant((rtl / f).read_text(), old, new.replace("$F", "1'b1"), what))
                r = prove_link(params, rtl, cycles) if b == "link" else prove("second" if b == "second" else "mem", params, rtl, depth=3, cover=False)
                n += 1; missed += not r["failed"]
                print(f"{'found    ' if r['failed'] else 'NOT FOUND'} {what}: {', '.join(r['failed'][:4])}", flush=True)
        print("RESULT " + json.dumps({"bench": "prove_faults", "planted": n, "found": n - missed, "faults": missed}))
        return int(missed != 0)
    bad = 0
    for plane in names or [*PLANES, "link"]:
        r = prove_link(params, RTL, cycles) if plane == "link" else prove(plane, params, RTL)
        ok = r["induction"] == r.get("first_cycles", "pass") == r.get("reachable", "pass") == "pass" and not r["not_in_the_model"]
        bad += not ok
        print("RESULT " + json.dumps({"bench": "prove", "plane": plane, **params, **r, "faults": int(not ok)}), flush=True)
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
