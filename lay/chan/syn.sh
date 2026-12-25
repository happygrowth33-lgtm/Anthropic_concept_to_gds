#!/bin/bash
# The synthesis of a queued run of the strip at once (25 s, 0.4 GB), outside of its folder: syn.sh <run> -> chan/syn/<run>; netlist for lec/equiv.sh and t3
S=@ROOT@ L=$S/lay; w=$L/chan/syn/$1; mkdir -p $w
python3 - $1 $w <<'P' > $w/cmd
import json, re, sys, shlex
from pathlib import Path
L = Path("@ROOT@/lay"); j = json.loads((L / f"jobs/{sys.argv[1]}.json").read_text()); kv = j["kv"]; mac = kv["MACROS"].split()
env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=60, NUM_CORES=2, STEPS="synth", IO_LATENCY=kv.get("IO_LATENCY", 0), MACROS=" ".join(Path(m).name for m in mac))
env |= {k: v for k, v in kv.items() if k not in ("MACROS", "IO_LATENCY")}
c = ["docker", "run", "--rm", "--name", "chan_syn", "--memory", "900m", "--cpu-shares", "16384", "-v", f"{L}/runs/{j['run']}/src:/proj:ro", "-v", f"{sys.argv[2]}:/work"]
for m in mac: c += ["-v", f"{m}:/macros/{Path(m).name}:ro"]
for k, v in env.items(): c += ["-e", f"{k}={v}"]
print(shlex.join(c + ["openroad/orfs:latest", "bash", "/proj/flow/all.sh"]))
P
bash $w/cmd > $w/out 2>&1; tail -2 $w/steps; ls $w/results/asap7/hbf_base_die_ch/base; grep -c DFF $w/results/asap7/hbf_base_die_ch/base/1_2_yosys.v
