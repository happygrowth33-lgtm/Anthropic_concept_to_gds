#!/bin/bash
# One step of the strip by hand, before a run in the queue depends on it: hand.sh <run> <make target, e.g. do-3_3_place_gp>
# Works in chan/hand, a copy of the folder of that run (src, results, objects, logs, reports); the settings come from its job.
S=@ROOT@ L=$S/lay
python3 - "$1" "$2" <<'P' > $L/chan/hand/cmd
import json, re, sys, shlex
from pathlib import Path
L = Path("@ROOT@/lay"); j = json.loads((L / f"jobs/{sys.argv[1]}.json").read_text()); kv = j["kv"]; mac = kv["MACROS"].split()
env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=60, NUM_CORES=2, IO_LATENCY=kv.get("IO_LATENCY", 0), MACROS=" ".join(Path(m).name for m in mac))
env |= {k: v for k, v in kv.items() if k not in ("MACROS", "IO_LATENCY")}
c = ["docker", "run", "--rm", "--name", "chan_hand", "--memory", "2000m", "--cpu-shares", "16384", "-v", f"{L}/chan/hand/src:/proj:ro", "-v", f"{L}/chan/hand:/work"]
for m in mac: c += ["-v", f"{m}:/macros/{Path(m).name}:ro"]
for k, v in env.items(): c += ["-e", f"{k}={v}"]
print(shlex.join(c + ["openroad/orfs:latest", "bash", "-c", f"cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1; make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work {sys.argv[2]}"]))
P
bash $L/chan/hand/cmd > $L/chan/hand/hand.log 2>&1; echo "rc $?"
