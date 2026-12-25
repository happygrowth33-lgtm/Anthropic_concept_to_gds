#!/usr/bin/env python3
"""What the queue waits for: memory that is free and promised, the running jobs with what they were announced with and what they use, the next ones in line."""
import glob, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lay/flow"))
import lay  # noqa: E402
free, used = lay.memory(); jobs = [json.load(open(p)) for p in glob.glob(str(lay.JOBS / "*.json"))]
going = [j for j in jobs if lay.state(j["run"]).startswith("run")]
need = lambda j: lay.quick(j) if lay.state(j["run"]) == "run:quick" else j["mem"]
promised = sum(max(0, need(j) - used.get("lay_" + j["run"], 0)) for j in going)
print(f"free {free}  promised {promised:.0f}  room {free - lay.RESERVE - promised:.0f} MB, {len(going)} jobs")
for j in going: print(f"  {j['run']:58} {need(j):5.0f} uses {used.get('lay_' + j['run'], 0):5.0f}  {lay.state(j['run'])}")
for j in sorted((j for j in jobs if lay.state(j["run"]) == "queued"), key=lambda j: (-j["prio"], j["added"]))[:int(sys.argv[1]) if len(sys.argv) > 1 else 9]:
    print(f"  {j['prio']} {j['run']:55} {j['mem']:5} {'waits for ' + ' '.join(a for a in j['after'] if lay.state(a) != 'done') if any(lay.state(a) != 'done' for a in j['after']) else ''} {'first phase over' if (lay.RUNS / j['run'] / 'quick.done').exists() else ''}")
