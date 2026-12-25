#!/usr/bin/env python3
"""Area and clock limit of the function units after synthesis (ASAP7, typical corner, no wires).

  python tb/vec/synth.py                       all of them, one after another
  python tb/vec/synth.py swiglu_q4 ...         only these; the others keep their entry in the result file
  python tb/vec/synth.py --read [unit ...]     no new runs, read those that are there

Writes results/vec_synth.json. Runs lie in $FLOW_ROOT (flow/run_orfs.sh). Before a run is read, the RTL as it is now
is elaborated once more (seconds): if the design is not the one that the run has started from, the run is not read.
All units have their full size (the default parameters).
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("RESULTS", ROOT / "results")) / "vec_synth.json"
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
IMAGE = os.environ.get("ORFS_IMAGE", "openroad/orfs:latest")
PS = 1000
UNITS = {  # top: source files before the top itself
    "swiglu_q4": ["vec_tables", "vec_fix2f", "vec_sigmoid", "vec_silu", "fp4_quant", "vec_queue"],
    "norm_rope_q8": ["vec_tables", "vec_fix2f", "vec_rsqrt", "vec_e4m3", "fp4_quant", "vec_queue", "rope_angles"],
    "block_topk": ["vec_score16", "vec_queue"],
    "router_top4": ["vec_tables", "vec_fix2f", "vec_sigmoid", "vec_queue"],
    "expert_lists": ["vec_queue"],
}


def files(top):
    return [f"rtl/vec/{f}.sv" for f in [*UNITS[top], top]]


def folder(top):
    return FLOW / f"{top}_asap7_{PS}"


def environment(top):
    return {**os.environ, "FLOW_ROOT": str(FLOW), "CPUS": "1", "FILES": " ".join(files(top)), "PARAMS": ""}


def synth(top):
    subprocess.run(["nice", "-n", "10", str(ROOT / "flow/run_orfs.sh"), top, "asap7", str(PS), "60", "synth"], env=environment(top), check=True)


def timing(top):
    """Clock limit with the ports at 20 % of the cycle, and paths that pass through without a register."""
    r = subprocess.run([str(ROOT / "flow/synth_sta.sh"), top, "asap7", str(PS)], env=environment(top), check=True, capture_output=True, text=True).stdout
    r += subprocess.run(["docker", "run", "--rm", "--cpus", "1", "-v", f"{ROOT}:/proj:ro", "-v", f"{folder(top)}:/work:ro", "-e", f"BLOCK={top}",
                         "-e", "PLATFORM=/OpenROAD-flow-scripts/flow/platforms/asap7", IMAGE, "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad",
                         "-exit", "-no_init", "-no_splash", "/proj/tb/vec/ports.tcl"], check=True, capture_output=True, text=True).stdout
    (folder(top) / "sta.txt").write_text(r)


def fresh(top):
    """The run has started from the RTL as it is now, line numbers aside, and has come to its end."""
    base = f"results/asap7/{top}/base"
    design = f"{base}/1_1_yosys_canonicalize.rtlil"
    if not (folder(top) / base / "1_synth.odb").exists():
        return False
    (FLOW / "check" / folder(top).name / design).unlink(missing_ok=True)
    subprocess.run(["nice", "-n", "10", str(ROOT / "flow/run_orfs.sh"), top, "asap7", str(PS), "60", f"/work/{design}"],
                   env={**environment(top), "FLOW_ROOT": str(FLOW / "check")}, check=True)
    lines = [[t for t in open(f / design) if "attribute \\src" not in t] for f in (folder(top), FLOW / "check" / folder(top).name)]
    return lines[0] == lines[1]


def read(top):
    stat = (folder(top) / f"reports/asap7/{top}/base/synth_stat.txt").read_text()
    sta = (folder(top) / "sta.txt").read_text()
    setup = sta.split("Path Type: max")[-1]                     # the report ends with the worst path of the clock group
    ends = re.findall(r"^(?:Startpoint|Endpoint): (\S+)", sta, re.M)[-2:]
    ff = sum(int(a) for a in re.findall(r"^\s*(\d+)\s.*DFF\w*_ASAP7", stat.split("design hierarchy")[-1], re.M))
    return dict(area_um2=round(float(re.findall(r"Chip area for .*?: *([\d.]+)", stat)[-1]), 1),
                min_period_ps=float(re.search(r"period_min = ([\d.]+)", sta)[1]), worst_path=" -> ".join(re.sub(r"\$_\w+$", "", e) for e in ends),
                slack_ps=float(re.search(r"(-?[\d.]+)\s+slack", setup)[1]), flip_flops=ff, port_to_port_paths=int(re.search(r"ports_to_ports = (\d+)", sta)[1]),
                command=f"python tb/vec/synth.py {top}")


def main():
    args = [a for a in sys.argv[1:] if a != "--read"]
    only_read = "--read" in sys.argv
    d = json.loads(OUT.read_text()) if OUT.exists() else {}
    units = d.get("units", {})
    for top in args or [t for t in UNITS if not only_read or folder(t).exists()]:
        if not only_read:
            synth(top)
        if not fresh(top):
            units.pop(top, None)
            print(f"{top}: no run of the present RTL")
            continue
        timing(top)
        units[top] = read(top)
        print(top, units[top], flush=True)
    d = dict(conditions=f"ASAP7 typical corner, {PS} ps asked, ports 20 % of the cycle, no wires, area of standard cells without RAM, default parameters",
             units={t: units[t] for t in UNITS if t in units})
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(d, indent=1) + "\n")


main()
