#!/usr/bin/env python3
"""proof.py <run> [memory in MB]: flow/lec_rtl.py (netlist of the synthesis = RTL) on a run whose synthesis is over, without waiting for its layout.
The copy of lec_rtl.py beside this file runs Yosys' pass "fsm" on the RTL, too: the synthesis writes the state of small state machines in another code
(pick, 3 bits, becomes 5 bits with one set), after that the registers are called the same on both sides."""
import json, re, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[3]; HERE = S / "lay/write/rtl_proof"; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
run = sys.argv[1]; mem = sys.argv[2] if len(sys.argv) > 2 else "1500"; b = re.sub(r"_asap7_.*", "", run); kv = json.loads((lay.JOBS / f"{run}.json").read_text())["kv"]; m = []; names = []
for x in kv.get("MACROS", "").split():
    q = Path(x) if Path(x).is_absolute() else lay.RUNS / x; n = re.sub(r"_asap7_.*", "", q.name); names.append(n)
    if not (q / "views").exists(): q = next(p.parent for p in sorted(lay.RUNS.glob(f"{n}_asap7_*/views")))                # an early model has no views; only the ports count here
    m += ["-v", f"{q}:/macros/{n}:ro"]
if kv.get("RAMS"): m += ["-v", f"{kv['RAMS']}:/rams:ro"]
r = f"/work/results/asap7/{b}/base"
subprocess.run(["docker", "run", "--rm", "--name", "write_proof2", "--memory", mem + "m", "--cpu-shares", "16384", "-v", f"{lay.RUNS / run}/results:/work/results:ro", "-v", f"{HERE}:/proof", *m, "-e", "NODE=asap7", "-e", f"BLOCK={b}",
                "-e", f"MACROS={' '.join(names)}", lay.IMAGE, "bash", "-c", f"python3 /proof/new/lec_rtl.py {r}/1_1_yosys_canonicalize.rtlil {r}/1_2_yosys.v {b} /proof/new/{run}.json"])
