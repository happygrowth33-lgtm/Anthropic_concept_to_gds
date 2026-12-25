#!/usr/bin/env python3
"""Synthesis check of hbf_blk_core (all logic of hbf_blk) and hbf_cmd -> results/hbf_blk_synth.json.

  python tb/hbf_blk/synth.py [unit ...]       synthesise and report
  REPORT=1 python tb/hbf_blk/synth.py         report runs that are there
  FLOW_ROOT, CPUS                             as for flow/run_orfs.sh

ASAP7 typical, clock 1000 ps with 200 ps taken at each port, no wires. The memories of hbf_blk are outside (ram_bits).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
NODE, PS, PL_LG, LB_W, PB_W = "asap7", 1000, 7, 6, 7
BASE = ["hbf_pkg", "hbf_mgt_pkg", "hbf_fifo"]
UNITS = {"hbf_blk_core": ["hbf_rr", "hbf_blk_rdc", "hbf_blk_look", "hbf_blk_eng", "hbf_blk_core"], "hbf_cmd": ["hbf_cmd"]}
# words x bits x how many, as in hbf_blk.sv: map, fl, mpl, physical blocks, planes, read counters
ENTRIES = 1 << LB_W + PL_LG - 1
RAMS = [(ENTRIES, 31, 2), (ENTRIES, 3, 2), (ENTRIES, 26, 2), (ENTRIES, 21, 2), (512, 21, 2), (1 << PL_LG, LB_W + 5 * PB_W + 10 + 3, 1),
        (ENTRIES, 20, 2), (512, 20, 2)]


def run(top):
    files = " ".join(f"rtl/hbf/{f}.sv" for f in BASE + UNITS[top])
    params = f"PL_LG {PL_LG}"
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "FILES": files, "PARAMS": params}
    work = FLOW / f"{top}_{NODE}_{PS}_{params.replace(' ', '')}"
    sta, stamp = work / "sta.txt", work / "sources"
    if not os.environ.get("REPORT"):
        work.mkdir(parents=True, exist_ok=True)
        stamp.write_text(hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in files.split())).hexdigest()[:8])
        subprocess.run(["flow/run_orfs.sh", top, NODE, str(PS), "60", "synth"], cwd=ROOT, env=env, check=True)
        sta.write_text(subprocess.run(["flow/synth_sta.sh", top, NODE, str(PS)], cwd=ROOT, env=env, check=True,
                                      capture_output=True, text=True).stdout)
    stat = (work / f"reports/{NODE}/{top}/base/synth_stat.txt").read_text()
    area, seq = (float(re.search(p, stat)[1]) for p in (r"Chip area for module .*?: ([\d.]+)", r"sequential elements: ([\d.]+)"))
    text = sta.read_text()
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)(.*?)Path Group: (\S+).*?([-\d.]+)\s+slack", text, re.S)
    worst = min((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    return {"parameters": params, "sources": stamp.read_text().strip(), "area_um2": round(area, 1), "flip_flop_area_um2": round(seq, 1),
            "ram_bits": sum(w * b * n for w, b, n in RAMS) if top == "hbf_blk_core" else 0,
            "min_period_ps": max(float(x) for x in re.findall(r"period_min = ([\d.]+)", text)), "worst_path": f"{worst[0]} -> {worst[2]}",
            "from_port": "input port" in worst[1], "to_port": "output port" in worst[3],
            "command": f'PARAMS="{params}" FILES="{files}" flow/run_orfs.sh {top} {NODE} {PS} 60 synth'}


def main():
    out = ROOT / "results/hbf_blk_synth.json"
    res = json.loads(out.read_text()) if out.exists() else {"units": {}}
    for top in sys.argv[1:] or UNITS:
        res["units"][top] = run(top)
        print(top, res["units"][top], flush=True)
    res["note"] = f"{NODE} typical, clock {PS} ps, 200 ps taken at each port, after synthesis, without wires"
    out.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
