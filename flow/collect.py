#!/usr/bin/env python3
"""Collect the finished layout runs into results/layout.json. What follows the clock in the name of a run
(cg: clock gates, L1000: a strip of 1,000 µm, TAG_W7: a parameter) becomes "variant". The rows of runs that
are not in the given folders stay as they are: take a row out by hand when a newer run replaces it.

  FLOW_ROOT=<runs>[:<more runs>] python flow/collect.py

A run of flow/lay.py keeps a copy of the circuits that it was made from. Its row says which files these were, with the digest of their code (as in
ontology/stored.py) and the line that made it: with them ontology/build.py sees whether it is a layout of the circuits of today.

No power for GT3: more than half of the internal energies of its buffers and
inverters are negative in the kit's Liberty files, so the totals mean nothing.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ontology"))
sys.dont_write_bytecode = True
from stored import Tree  # noqa: E402
RUNS = [Path(p) for p in os.environ.get("FLOW_ROOT", str(ROOT / "build/flow")).split(":")]
out = []
for run in sorted((r for p in RUNS for r in p.glob("*_*_*")), key=lambda r: r.name):
    m = re.fullmatch(r"(.+)_(asap7|gt3|gt2n)_(\d+)(?:_(.+))?", run.name)
    logs = run / f"logs/{m[2]}/{m[1]}/base" if m else None
    if not m or not (logs / "6_report.json").exists():
        continue
    f = json.loads((logs / "6_report.json").read_text())
    r = json.loads((logs / "5_2_route.json").read_text())
    d = dict(block=m[1], node=m[2], clock_ps=int(m[3]), **(dict(variant=m[4]) if m[4] else {}),
             cells=f["finish__design__instance__count__stdcell"],
             cell_um2=round(f["finish__design__instance__area__stdcell"], 1),
             core_um2=round(f["finish__design__core__area"], 1), die_um2=round(f["finish__design__die__area"], 1),
             route_drc=r["detailedroute__route__drc_errors"], wire_mm=round(r["detailedroute__route__wirelength"] / 1000, 1))
    drc = run / "drc.json"                       # flow/drc.sh
    if drc.exists():
        j = json.loads(drc.read_text())
        d["klayout_markers"], d["klayout_rules"], d["latchup"] = j["violations"], j["by_rule"], j["latchup"]
    for rpt in sorted(run.glob("signoff_*.txt")):
        mode = corner = None
        for line in rpt.read_text().splitlines():
            w = line.split()
            if w[:1] == ["SIGNOFF"]:
                corner, d[f"{w[4]}_{w[3]}"] = w[3], float(w[5])
            elif "fmax" in w:                      # one line per clock; a macro has a second one for its pins: the slower counts
                if w[-1] != "inf":                 # a clock without a path, as the pins of noc_wire have
                    d[f"fmax_mhz_{corner}"] = min(d.get(f"fmax_mhz_{corner}", 10**6), round(float(w[-1])))
            elif m[2] == "gt3" and w[:1] in (["POWER"], ["Total"], ["Clock"], ["Sequential"]):
                continue
            elif w[:1] == ["POWER"]:
                mode = w[1]
            elif w[:1] == ["Total"] and corner == "TT":
                d[f"power_{mode}_mw"] = round(float(w[4]) * 1000, 2)
            elif w[:1] in (["Clock"], ["Sequential"]) and corner == "TT" and mode and len(w) > 4:      # not the report of the clock tree
                d[f"power_{mode}_{w[0].lower()}_mw"] = round(float(w[4]) * 1000, 2)
    for mode in ("busy", "idle"):                  # "Total" leaves out what blocks inside this one need; the line of flow/signoff.tcl has it
        if f"power_{mode}_mw_TT" in d:
            d[f"power_{mode}_mw"] = round(d.pop(f"power_{mode}_mw_TT"), 2)
        if f"power_{mode}_in_macros_mw_TT" in d:
            d[f"power_{mode}_in_macros_mw"] = round(d.pop(f"power_{mode}_in_macros_mw_TT"), 2)
        for corner in ("SS", "FF"):
            for name in (f"power_{mode}_mw_{corner}", f"power_{mode}_in_macros_mw_{corner}"):
                d.pop(name, None)
    if (run / "sources.json").exists() and (run / "src").exists():
        sums = json.loads((run / "sources.json").read_text())
        if all((run / "src" / f).exists() and hashlib.sha256((run / "src" / f).read_bytes()).hexdigest() == h for f, h in sums.items()):
            d["files"], d["sources"] = sorted(sums), Tree(root=run / "src").sum(sums)
            job = next((json.loads(f.read_text()) for f in (run / "stamp.json", run.parent.parent / "jobs" / f"{run.name}.json") if f.exists()), None)
            if job:                                # without the names of the files, which stand in the row, and without places on one machine
                d["command"] = " ".join(["python flow/lay.py add", m[1], m[3]] + [f'{k}="{v}"' if " " in v else f"{k}={v}" for k, v in job["kv"].items() if k not in ("FILES", "CORES", "RAMS")])
                if job.get("eco_of") and job["kv"].get("ECO_LINK_CLOCK") == "1":
                    d["command"] = f'python flow/lay.py eco {job["eco_of"]} --link-clock'
        else:
            print(f"{run.name}: its copy of the sources was changed after the run, so its row has no digest")
    out.append(d)
name = lambda d: "_".join(str(d[k]) for k in ("block", "node", "clock_ps", "variant") if d.get(k))
table, here = ROOT / "results/layout.json", {name(d) for d in out} | {r.name for p in RUNS for r in p.glob("*_*_*")}
stay = [d for d in (json.loads(table.read_text()) if table.exists() else []) if name(d) not in here]
table.write_text(json.dumps(sorted(out + stay, key=lambda d: (d["block"], d["node"], d["clock_ps"], d.get("variant", ""))), indent=1))
for d in out:
    print(d)
