"""Synthesis check of the units of the read path -> results/hbf_read_synth.json.

  python tb/hbf/synth.py [unit ...]           synthesise (all units take about an hour) and report
  REPORT=1 python tb/hbf/synth.py             report runs that are there
  FLOW_ROOT, CPUS                             as for flow/run_orfs.sh

ASAP7 typical, clock 1000 ps with 200 ps taken at each port, no wires. hbf_rd_core is built with
registers in place of the memories and the decoders (tb/hbf/syn_stubs.sv), which are part of its area.
Its timing shows the paths between the units; the times of a real memory are added on paper (RAM).
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
NODE, PS = "asap7", 1000
BASE = ["hbf_pkg", "hbf_rr", "hbf_fifo"]
RAM = {"access": 218.0, "setup": 50.0}          # ps, placeholder memories of the kit, fakeram7_2048x39.lib
# unit: planes (log2), how many a channel has, sources besides BASE
UNITS = {"hbf_rd_port": (7, 4, ["hbf_rd_port"]),
         "hbf_rd_dir": (7, 4, ["hbf_rd_plane", "hbf_rd_dir"]),
         "hbf_rd_xbar": (7, 1, ["hbf_rd_xbar"]),
         "hbf_rd_sense": (7, 1, ["hbf_rd_sense"]),
         "hbf_rd_fill": (7, 2, ["hbf_rd_fill"]),
         "hbf_rd_core": (5, 0, ["hbf_rd_port", "hbf_rd_plane", "hbf_rd_dir", "hbf_rd_sense", "hbf_rd_fill", "hbf_rd_xbar",
                                "hbf_ecc_dec", "hbf_rd_core"])}


def core_paths(work):
    """Minimum period of the worst path between registers, out of a memory and into one."""
    text = subprocess.run(["docker", "run", "--rm", "--cpus", "1", "-v", f"{ROOT}:/proj:ro", "-v", f"{work}:/work:ro", "-e", f"NODE={NODE}",
                           "-e", "BLOCK=hbf_rd_core", os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"),
                           "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad", "-exit", "-no_init", "-no_splash",
                           "/proj/tb/hbf/sta_core.tcl"], check=True, capture_output=True, text=True).stdout
    part = {p.split(None, 1)[0]: p for p in text.split("\npath ")[1:]}
    period = {k: round(PS - float(re.search(r"([-\d.]+)\s+slack", p)[1]), 1) for k, p in part.items()}
    q = float(re.search(r"/CLK \(\S+\)\s+([\d.]+)", part["out"])[1])
    setup = -float(re.search(r"([-\d.]+)\s+[\d.]+\s+library setup time", part["in"])[1])
    return {"register_to_register_ps": period["registers"],
            "out_of_memory_ps": round(period["out"] - q + RAM["access"], 1), "into_memory_ps": round(period["in"] - setup + RAM["setup"], 1),
            "memory_ps": f"access {RAM['access']:.0f} and setup {RAM['setup']:.0f} of fakeram7_2048x39.lib put in for those of the flip-flops"}


def run(top):
    pl, _, src = UNITS[top]
    files = " ".join((["tb/hbf/syn_stubs.sv"] if top == "hbf_rd_core" else []) + [f"rtl/hbf/{f}.sv" for f in BASE + src])
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "PARAMS": f"PL_LG {pl}", "FILES": files}
    work = FLOW / f"{top}_{NODE}_{PS}_PL_LG{pl}"
    sta = work / "sta.txt"
    if not os.environ.get("REPORT"):
        subprocess.run(["flow/run_orfs.sh", top, NODE, str(PS), "60", "synth"], cwd=ROOT, env=env, check=True)
        sta.write_text(subprocess.run(["flow/synth_sta.sh", top, NODE, str(PS)], cwd=ROOT, env=env, check=True,
                                      capture_output=True, text=True).stdout)
    stat = (work / f"reports/{NODE}/{top}/base/synth_stat.txt").read_text()
    area, seq = (float(re.search(p, stat)[1]) for p in (r"Chip area for module .*?: ([\d.]+)", r"sequential elements: ([\d.]+)"))
    text = sta.read_text()
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)(.*?)Path Group: (\S+).*?([-\d.]+)\s+slack", text, re.S)
    worst = min((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    more = core_paths(work) if top == "hbf_rd_core" else {}
    return {"PL_LG": pl, "area_um2": round(area, 1), "flip_flop_area_um2": round(seq, 1),
            "min_period_ps": float(re.search(r"period_min = ([\d.]+)", text)[1]),
            "worst_path": f"{worst[0]} -> {worst[2]}", "from_port": "input port" in worst[1], "to_port": "output port" in worst[3], **more,
            "command": f'PARAMS="PL_LG {pl}" FILES="{files}" flow/run_orfs.sh {top} {NODE} {PS} 60 synth'}


def main():
    out = ROOT / "results/hbf_read_synth.json"
    res = json.loads(out.read_text()) if out.exists() else {"units": {}}
    for top in sys.argv[1:] or UNITS:
        res["units"][top] = run(top)
        print(top, res["units"][top], flush=True)
    res["note"] = f"{NODE} typical, clock {PS} ps, 200 ps taken at each port, after synthesis, without wires"
    if all(u in res["units"] for u in UNITS):
        res["channel_logic_um2"] = round(sum(res["units"][u]["area_um2"] * n for u, (_, n, _) in UNITS.items()), 0)
        res["channel_logic_note"] = "4 ports, 4 directories, switch, sense unit, 2 fill units at 128 planes; no memories, no decoders"
    out.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
