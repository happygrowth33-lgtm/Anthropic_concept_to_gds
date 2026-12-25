#!/usr/bin/env python3
"""same_rtl.py <run> [memory in MB]: is the netlist of the synthesis of a run also the circuit of the RTL as it is today in lay/rtl_write? Reads today's text with the options of
the run (step 1_1 of the flow) and compares it with the netlist of the run (flow/lec_rtl.py). For a run whose files are older than a change that should mean nothing at its size."""
import json, re, shutil, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
run = sys.argv[1]; mem = sys.argv[2] if len(sys.argv) > 2 else "1800"; j = json.loads((lay.JOBS / f"{run}.json").read_text()); w, kv, b = lay.RUNS / run, j["kv"], j["block"]
t = S / "lay/write/tmp" / f"same_{b}"; shutil.rmtree(t, ignore_errors=True); shutil.copytree(w / "src", t / "src")
for f in kv["FILES"].split():
    a = (S / "lay/rtl_write" / f).read_bytes()
    if a != (t / "src" / f).read_bytes(): print("newer than the run:", f); (t / "src" / f).write_bytes(a)
m = []; names = []
for x in kv.get("MACROS", "").split():
    q = Path(x) if Path(x).is_absolute() else lay.RUNS / x; n = re.sub(r"_asap7_.*", "", q.name); names.append(n); m += ["-v", f"{q}:/macros/{n}:ro"]
if kv.get("RAMS"): m += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
env = dict(BLOCK=b, NODE="asap7", CLK_PS=j["ps"], UTIL="60", NUM_CORES="1", IO_LATENCY=kv.get("IO_LATENCY", "0"), MACROS=" ".join(names)) | {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
e = sum((["-e", f"{k}={v}"] for k, v in env.items()), []); r = f"results/asap7/{b}/base"
subprocess.run(["docker", "run", "--rm", "--name", "write_same", "--memory", mem + "m", "--cpu-shares", "16384", "-v", f"{t}/src:/proj:ro", "-v", f"{t}:/work", "-v", f"{w}/{r}:/gate:ro", *m, *e, lay.IMAGE, "bash", "-c",
    f"cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1; make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work do-yosys-canonicalize > /work/read.log 2>&1; "
    f"python3 /proj/flow/lec_rtl.py /work/{r}/1_1_yosys_canonicalize.rtlil /gate/1_2_yosys.v {b} /work/same.json 2>&1 | tail -4 | cut -c1-600"])
