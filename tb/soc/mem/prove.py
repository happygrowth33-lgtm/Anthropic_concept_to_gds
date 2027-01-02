#!/usr/bin/env python3
"""Proofs for the memory port (prove_mem.sv and prove_count.sv say what): for every order of events and for all times.

  python prove.py                     node, end, fifo, count, link: the first cycles from the reset, induction, and situations that have to be reachable
  python prove.py node GI_W=3         one of them, with parameters
Tools as in formal/README.md: Yosys with slang (YOSYS), smtbmc (SMTBMC), Yices (YICES, or in PATH). RTL: folder rtl/ (default: the one of this copy), WORK_DIR: where the models go."""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RTL = Path(os.environ.get("RTL", HERE.parents[2] / "rtl"))
YOSYS, SMTBMC = os.environ.get("YOSYS", "yosys"), os.environ.get("SMTBMC", "yosys-smtbmc")
SOURCE = (HERE / "prove_mem.sv").read_text()                            # read once: the names of the assertions are found by their lines
LABEL = {i: m.group(1) for i, x in enumerate(SOURCE.splitlines(), 1) if (m := re.search(r"\b([arhc]_\w+):\s+(?:assert|assume|cover)\b", x))}
PKG = ["hbm/hbm_pkg.sv", "soc/soc_rec_pkg.sv", "soc/mesh_pkg.sv", "soc/mem_pkg.sv"]
WHAT = {"node": ("mem_node", ["soc/mem_conv.sv", "soc/mem_node.sv"], {"MD": 256, "GI_W": 3, "RQ_LG": 2}, "prove_node"),
        "end":  ("mem_end", ["soc/mem_end.sv"], {"MD": 256}, "prove_end"),
        "fifo": ("mem_fifo", [], {"W": 3, "LG": 3}, "prove_fifo"),
        "count": ("prove_count_top", ["soc/mem_link.sv", "soc/beat_pack.sv"], {"LG": 5}, "prove_count"),
        "link": ("prove_link_top", ["soc/soc_sync.sv", "soc/beat_pack.sv", "soc/mem_link.sv"], {"MD": 256}, "prove_link")}
PART = {}                                                               # line -> checker
now = ""
for i, x in enumerate(SOURCE.splitlines(), 1):
    if m := re.match(r"module (\w+)", x): now = m.group(1)
    PART[i] = now


def model_count(work, params):
    """mem_link_count with two free clocks: every step of the model is a moment in which any of them may rise, so its registers stay what they are ($ff after clk2fflogic)"""
    (work / "prove_count.sv").write_text((HERE / "prove_count.sv").read_text())
    s = ["plugin -i slang", "read_slang --top prove_count_top --std latest -DSYNTHESIS " + " ".join([f"-G {k}={v}" for k, v in params.items()] + [str(RTL / f) for f in PKG + WHAT["count"][1]] + ["prove_count.sv"]),
         "hierarchy -check -top prove_count_top", "proc", "flatten", "formalff -clk2ff t:$dff", "opt_clean", "clk2fflogic", "chformal -lower", "setundef -undriven -anyseq", "opt -fast", "opt_clean",
         "write_rtlil model.il", "write_smt2 -wires all.smt2"]
    (work / "model.ys").write_text("\n".join(s) + "\n")
    r = subprocess.run([YOSYS, "-Q", "-s", "model.ys"], cwd=work, capture_output=True, text=True)
    if r.returncode: sys.exit("Yosys failed\n" + "\n".join((r.stdout + r.stderr).splitlines()[-15:]))
    il = (work / "model.il").read_text()
    want = set(re.findall(r"\b([arhc]_\w+):\s+(?:assert|assume|cover)\b", (HERE / "prove_count.sv").read_text()))
    return len(re.findall(r"cell \$assert ", il)), sorted(n for n in want if not re.search(rf"cell \$(?:assert|assume|cover) \\{n}\b", il))


def model(work, name, params):
    if name == "count": return model_count(work, params)
    top, files, _, part = WHAT[name]
    keep = "\n".join(x if not x.startswith("bind ") or x.split()[2] == part else "" for x in SOURCE.splitlines())           # only the checker of this module is bound
    (work / "prove_mem.sv").write_text(keep + "\n")
    s = ["plugin -i slang", f"read_slang --top {top} --std latest -DSYNTHESIS " + " ".join([f"-G {k}={v}" for k, v in params.items()] + [str(RTL / f) for f in PKG + files] + ["prove_mem.sv"]),
         f"hierarchy -check -top {top}", "proc", "flatten", "memory_map", "setundef -undriven -anyseq", "opt_clean", "async2sync", "chformal -early", "delete -output o:*", "opt_clean -purge", "opt -full",
         "opt_clean -purge", "wreduce", "opt_clean -purge", "formalff -setundef -clk2ff -ff2anyinit", "opt_clean -purge", "setundef -undriven -anyseq", "opt -fast", "opt_clean -purge",
         "write_rtlil model.il", "opt_clean", "dffunmap", "stat", "write_smt2 -wires all.smt2"]
    (work / "model.ys").write_text("\n".join(s) + "\n")
    r = subprocess.run([YOSYS, "-Q", "-s", "model.ys"], cwd=work, capture_output=True, text=True)
    (work / "model.log").write_text(r.stdout + r.stderr)
    if r.returncode: sys.exit("Yosys failed\n" + "\n".join((r.stdout + r.stderr).splitlines()[-15:]))
    il = (work / "model.il").read_text()
    cells = re.findall(r"prove_mem\.sv:(\d+)\.[^\n]*\n(?:\s*attribute [^\n]*\n)*\s*cell \$(assert|assume|cover) ", il)
    have = {LABEL.get(int(line)) for line, _ in cells}
    return sum(k == "assert" for _, k in cells), sorted({n for i, n in LABEL.items() if PART[i] == part} - have)


def smtbmc(work, args, limit=1500):
    cmd = ([sys.executable] if SMTBMC.endswith(".py") else []) + [SMTBMC, "-s", "yices", "--unroll", "--noprogress", *args, "all.smt2"]
    env = dict(os.environ)
    if env.get("YICES"): env["PATH"] = str(Path(env["YICES"]).parent) + os.pathsep + env["PATH"]
    t = time.time()
    try: r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, env=env, timeout=limit)
    except subprocess.TimeoutExpired: return "time-out", [], time.time() - t
    log = r.stdout + r.stderr
    bad = sorted({LABEL.get(int(i), i) for i in re.findall(r"(?:Assert failed in|Unreached cover statement) [^\n]*?prove_mem\.sv:(\d+)\.", log)} | set(re.findall(r"(?:Assert failed in|Unreached cover statement at) prove_count_top: (\w+)", log)))
    ok = re.search(r"Status: (PASSED|passed)", log)
    if not ok and not bad: bad = log.strip().splitlines()[-2:]
    return "pass" if ok else "fail", bad, time.time() - t


def prove(name, params, depth=None, ind=None, reach=None):
    depth, ind, reach = (d if x is None else x for x, d in zip((depth, ind, reach), (30, 2, 70) if name == "count" else (3, 1, 8 + (1 << params["LG"])) if name == "fifo" else (3, 1, 32)))
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as w:
        work = Path(w)
        n, lost = model(work, name, params)
        out = {"asserts": n, "not_in_the_model": lost}
        out["first_cycles"], bad, t0 = smtbmc(work, ["-t", str(depth)])
        out["induction"], bad1, t1 = smtbmc(work, ["-i", "-t", str(ind)]) if not bad else ("not run", [], 0)
        out["reachable"], bad2, t2 = smtbmc(work, ["-c", "-t", str(reach)]) if not bad and not bad1 and reach else ("not run", [], 0)
        return {**out, "failed": bad + bad1 + bad2, "seconds": round(t0 + t1 + t2, 1)}


def main():
    args = sys.argv[1:]
    params = {k: int(v) for k, v in (a.split("=", 1) for a in args if "=" in a)}
    opts = {k: params.pop(k) for k in ("depth", "ind", "reach") if k in params}
    bad = 0
    for name in [a for a in args if "=" not in a] or list(WHAT):
        p = {**WHAT[name][2], **params}
        r = prove(name, p, **opts)
        ok = r["first_cycles"] == r["induction"] == "pass" and r["reachable"] in ("pass", "not run") and not r["failed"] and not r["not_in_the_model"]
        bad += not ok
        print("RESULT " + json.dumps({"bench": "prove_mem", "part": name, **p, **r, "faults": int(not ok)}), flush=True)
    return int(bad != 0)


if __name__ == "__main__":
    sys.exit(main())
