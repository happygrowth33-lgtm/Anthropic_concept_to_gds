#!/usr/bin/env python3
"""Area and clock limit of the engine's modules after synthesis (ASAP7, typical corner, no wires).

  python tb/engine/synth.py                       all of them, one after another
  python tb/engine/synth.py eng_out ...           only these; the others keep their entry in the result file
  python tb/engine/synth.py --read [module ...]   no new runs, read those that are there

Writes results/engine_synth.json. Runs lie in $FLOW_ROOT (flow/run_orfs.sh). Before a run is read, the RTL as it is now is
elaborated once more: if the design is not the one that the run has started from, the run is not read.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("RESULTS", ROOT / "results")) / "engine_synth.json"
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
IMAGE = os.environ.get("ORFS_IMAGE", "openroad/orfs:latest")
PS = 1000
PRODUCT = "sizes of the product"
UNITS = {  # module: source files in rtl/engine, in rtl/vec, others; parameters; how often in a stack; remark
    "eng_lists": ("eng_lists", "", "", "", 1, PRODUCT),
    "eng_dispatch": ("eng_fifo eng_announce eng_maker eng_lots eng_retire eng_root eng_dispatch", "vec_queue", "", "", 1, PRODUCT),
    "eng_xnet": ("eng_fifo eng_join eng_xnet", "", "", "", 16, PRODUCT),
    "eng_gather": ("eng_ramq eng_gather", "vec_tables vec_queue vec_fix2f vec_sigmoid vec_silu fp4_quant swiglu_q4", "", "", 16, PRODUCT + ", swiglu_q4 included"),
    "eng_out": ("eng_out", "vec_queue vec_fix2f", "", "", 16, PRODUCT),
    "eng_reduce": ("eng_fadd eng_ramq eng_reduce", "vec_queue", "", "BUF_LG 5", 16, PRODUCT),
    "weight_stage": ("", "", "rtl/weight_stage.sv", "PART_LG 7 TAG_W 4 XA_W 12 HA_W 20 HM_W 24 FIFO_LG 9", 16, PRODUCT + ", the owner's module with my changes"),
    "mac_tile_fp4_core": ("", "", "tb/engine/row_borders.sv rtl/mac_tile_fp4.sv", "ROWS 2 XA_W 12 TAG_W 5", 0,
                          "control of a tile, 2 of 32 rows, each only the registers at its borders: for the timing, the area says nothing"),
}


def files(top):
    eng, vec, other = (UNITS[top][i].split() for i in range(3))
    return (["rtl/engine/eng_pkg.sv"] if eng else []) + [f"rtl/vec/{f}.sv" for f in vec] + [f"rtl/engine/{f}.sv" for f in eng] + other


def folder(top):
    p = UNITS[top][3]
    return FLOW / (f"{top}_asap7_{PS}" + (f"_{p.replace(' ', '')}" if p else ""))


def environment(top, flow=FLOW):
    return {**os.environ, "FLOW_ROOT": str(flow), "CPUS": "1", "FILES": " ".join(files(top)), "PARAMS": UNITS[top][3]}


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
    again = FLOW / "check"
    (again / folder(top).name / design).unlink(missing_ok=True)
    subprocess.run(["nice", "-n", "10", str(ROOT / "flow/run_orfs.sh"), top, "asap7", str(PS), "60", f"/work/{design}"], env=environment(top, again), check=True)
    lines = [[t for t in open(f / design) if "attribute \\src" not in t] for f in (folder(top), again / folder(top).name)]
    return lines[0] == lines[1]


def read(top):
    stat = (folder(top) / f"reports/asap7/{top}/base/synth_stat.txt").read_text()
    sta = (folder(top) / "sta.txt").read_text()
    setup = sta.split("Path Type: max")[-1]                     # the report ends with the worst path of the clock group
    ends = re.findall(r"^(?:Startpoint|Endpoint): (\S+)", sta, re.M)[-2:]
    ff = sum(int(a) for a in re.findall(r"^\s*(\d+)\s.*DFF\w*_ASAP7", stat.split("design hierarchy")[-1], re.M))
    return dict(parameters=UNITS[top][3], per_stack=UNITS[top][4], area_um2=round(float(re.findall(r"Chip area for .*?: *([\d.]+)", stat)[-1]), 1),
                min_period_ps=float(re.search(r"period_min = ([\d.]+)", sta)[1]), worst_path=" -> ".join(re.sub(r"\$_\w+$", "", e) for e in ends),
                slack_ps=float(re.search(r"(-?[\d.]+)\s+slack", setup)[1]), flip_flops=ff, port_to_port_paths=int(re.search(r"ports_to_ports = (\d+)", sta)[1]),
                remark=UNITS[top][5], command=f"python tb/engine/synth.py {top}")


def main():
    args = [a for a in sys.argv[1:] if a != "--read"]
    only_read = "--read" in sys.argv
    units = json.loads(OUT.read_text())["units"] if OUT.exists() else {}
    for top in args or [t for t in UNITS if not only_read or folder(t).exists()]:
        if not only_read:
            synth(top)
        if not fresh(top):
            units.pop(top, None)
            print(f"{top}: no run of the present RTL", flush=True)
            continue
        timing(top)
        units[top] = read(top)
        print(top, units[top], flush=True)
    new = [t for t in ("eng_lists", "eng_dispatch", "eng_xnet", "eng_gather", "eng_out", "eng_reduce") if t in units]
    d = dict(conditions=f"ASAP7 typical corner, {PS} ps asked, ports 20 % of the cycle, no wires, area of standard cells without RAM",
             units={t: units[t] for t in UNITS if t in units}, new_modules_of_a_stack_mm2={t: round(units[t]["area_um2"] * units[t]["per_stack"] / 1e6, 4) for t in new})
    d["new_modules_of_a_stack_mm2"]["sum"] = round(sum(d["new_modules_of_a_stack_mm2"].values()), 4)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(d, indent=1) + "\n")


main()
