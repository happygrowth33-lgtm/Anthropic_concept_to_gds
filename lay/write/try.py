#!/usr/bin/env python3
"""A script on a stage of a run that has no container of its own just now, in a small one that lives for a minute or two.

  try.py <run> cts <file with lines "name|arguments|x y of the clock pin|1: with hbf_wr_cores_pre_cts.tcl|1: without placement">    clock tree trials, see cts_try.tcl and cts_row.py
  try.py <run> tcl <script.tcl> [KEY=value ...]                               any script, with these variables; log in <run>/<name of the script>.log
  try.py <run> make <target and variables ...>                                one step of the flow, e.g. do-generate_abstract ABSTRACT_SOURCE=5_1_grt; log in <run>/try_make.log
"""
import json, re, shutil, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
run, what, arg = sys.argv[1:4]
j = json.loads((lay.JOBS / f"{run}.json").read_text()); work, kv = lay.RUNS / run, j["kv"]
env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=kv.get("UTIL", "60"), NUM_CORES="1", IO_LATENCY=kv.get("IO_LATENCY", "0"),
           MACROS=" ".join(re.sub(r"_asap7_.*", "", Path(r).name) for r in kv.get("MACROS", "").split()))
env |= {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
m = ["-v", f"{work}/src:/proj:ro", "-v", f"{work}:/work"]
for r in kv.get("MACROS", "").split(): m += ["-v", f"{lay.RUNS / r}:/macros/{re.sub(r'_asap7_.*', '', r)}:ro"]
if kv.get("RAMS"): m += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
make = lambda args, log, extra={}: subprocess.run(["docker", "run", "--rm", "--name", "write_try", "--memory", "2000m", "--memory-swap", "2000m", "--cpu-shares", "16384", *m,
    *sum((["-e", f"{k}={v}"] for k, v in (env | extra).items()), []), lay.IMAGE, "bash", "-c",
    f"cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work {args} > /work/{log}.log 2>&1"])
m += ["-v", f"{S}/lay/flow:/ports:ro"]
one = lambda script, log, extra={}: make(f"RUN_SCRIPT=/work/{script} RUN_LOG_NAME_STEM={log} run", log, extra)
if what == "cts":
    shutil.copy2(S / "lay/write/cts_try.tcl", work); shutil.copy2(S / "lay/flow/hbf_wr_cores_pre_cts.tcl", work)
    for l in Path(arg).read_text().splitlines():
        if not l.strip(): continue
        n, a, p, *s = l.split("|"); one("cts_try.tcl", f"cts_{n}", {"ARGS": a, "CLKPIN": p.strip(), "SPLIT": s[0] if s else "", "NODP": s[1] if len(s) > 1 else ""})
elif what == "make": make(" ".join(sys.argv[3:]), "try_make")
else:
    shutil.copy2(arg, work); one(Path(arg).name, Path(arg).stem, dict(x.split("=", 1) for x in sys.argv[4:]))
