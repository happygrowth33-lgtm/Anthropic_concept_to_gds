"""Synthesis check of hbf_route, hbf_csr and hbf_log -> results/hbf_csr_synth.json.

  python tb/hbf_csr/synth.py [unit ...]       synthesise and report
  REPORT=1 python tb/hbf_csr/synth.py         report runs that are there
  FLOW_ROOT, CPUS                             as for flow/run_orfs.sh

ASAP7 typical, clock 1000 ps with 200 ps taken at each port, no wires. The memory of hbf_log is outside (ram_bits).
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from run import digest

ROOT = Path(__file__).resolve().parents[2]
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
NODE, PS = "asap7", 1000
BASE = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_rr", "hbf_fifo"]
UNITS = {"hbf_route": (["hbf_route_ord", "hbf_route_join", "hbf_route"], "", 0),        # sources, parameters, bits of memory
         "hbf_csr": (["hbf_csr_job", "hbf_csr_regs", "hbf_csr_tmr", "hbf_csr"], "PL_LG 7", 0),
         "hbf_log": (["hbf_log"], "PL_LG 7", 256 * 128)}


def run(top):
    src, params, ram = UNITS[top]
    files = " ".join(f"rtl/hbf/{f}.sv" for f in BASE + src)
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "FILES": files, "PARAMS": params}
    work = FLOW / (f"{top}_{NODE}_{PS}" + (f"_{params.replace(' ', '')}" if params else ""))
    sta = work / "sta.txt"
    if not os.environ.get("REPORT"):
        subprocess.run(["flow/run_orfs.sh", top, NODE, str(PS), "60", "synth"], cwd=ROOT, env=env, check=True)
        sta.write_text(subprocess.run(["flow/synth_sta.sh", top, NODE, str(PS)], cwd=ROOT, env=env, check=True,
                                      capture_output=True, text=True).stdout)
        (work / "sources").write_text(digest([ROOT / f for f in files.split()]))
    stat = (work / f"reports/{NODE}/{top}/base/synth_stat.txt").read_text()
    area, seq = (float(re.search(p, stat)[1]) for p in (r"Chip area for module .*?: ([\d.]+)", r"sequential elements: ([\d.]+)"))
    text = sta.read_text()
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)(.*?)Path Group: (\S+).*?([-\d.]+)\s+slack", text, re.S)
    worst = min((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    return {"parameters": params, "sources": (work / "sources").read_text(), "area_um2": round(area, 1), "flip_flop_area_um2": round(seq, 1), "ram_bits": ram,
            "min_period_ps": float(re.search(r"period_min = ([\d.]+)", text)[1]), "worst_path": f"{worst[0]} -> {worst[2]}",
            "from_port": "input port" in worst[1], "to_port": "output port" in worst[3],
            "command": f'{f"PARAMS={chr(34)}{params}{chr(34)} " if params else ""}FILES="{files}" flow/run_orfs.sh {top} {NODE} {PS} 60 synth'}


def main():
    out = ROOT / "results/hbf_csr_synth.json"
    res = json.loads(out.read_text()) if out.exists() else {"units": {}}
    for top in sys.argv[1:] or UNITS:
        res["units"][top] = run(top)
        print(top, res["units"][top], flush=True)
    res["note"] = f"{NODE} typical, clock {PS} ps, 200 ps taken at each port, after synthesis, without wires"
    out.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
