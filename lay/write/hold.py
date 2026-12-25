#!/usr/bin/env python3
"""hold.py <run> <corner> <limit in ps>: endpoints with less hold slack than that on the finished layout with its extracted wires (hold.tcl)"""
import json, re, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
run, corner, lim = sys.argv[1:4]; j = json.loads((lay.JOBS / f"{run}.json").read_text()); w, kv = lay.RUNS / run, j["kv"]; v = []; names = []
for r in kv.get("MACROS", "").split(): b = re.sub(r"_asap7_.*", "", Path(r).name); names.append(b); v += ["-v", f"{lay.RUNS / r}:/macros/{b}:ro"]
if kv.get("RAMS"): v += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
t = (w / f"signoff_{corner}.txt").read_text(); lat = sum(float(x) for x in re.findall(r"tree_(?:min|max)_ps ([\d.]+)", t)) / 2
subprocess.run(["docker", "run", "--rm", "--name", "write_hold", "--memory", "2000m", "--cpu-shares", "16384", *v, "-v", f"{w}/src:/proj:ro", "-v", f"{w}:/work:ro", "-v", f"{S}/lay/write/hold.tcl:/hold.tcl:ro",
    "-e", f"BLOCK={j['block']}", "-e", f"CORNER={corner}", "-e", f"LIM={lim}", "-e", f"LAT={lat}", "-e", f"MACROS={' '.join(names)}",
    *sum((["-e", f"{k}={x}"] for k, x in kv.items() if k not in ("MACROS", "RAMS")), []), lay.IMAGE,
    "bash", "-c", "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /hold.tcl 2>&1 | grep 'RESULT\\|ERROR'"])
