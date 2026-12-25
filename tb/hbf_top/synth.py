"""Synthesis check of the channel itself -> results/hbf_top_synth.json.

  python tb/hbf_top/synth.py

hbf_channel at full size with its blocks as black boxes: what is left are its wires and the registers and gates between the
blocks. Everything has to have exactly one driver. The blocks are checked by their own scripts. hbf_pins is synthesised
for ASAP7 (typical, 1000 ps, no wires) with flow/run_orfs.sh; FLOW_ROOT, CPUS and ORFS_IMAGE as there.
"""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
OUT = ROOT / "results/hbf_top_synth.json"
YOSYS = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"
PACKAGES = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg", "hbf_wr_pkg"]
BOXES = ["hbf_rd_core", "hbf_wr_core", "hbf_blk", "hbf_cmd", "hbf_csr", "hbf_route", "hbf_log", "hbf_boot", "hbf_therm"]


def shell(text):
    """A module with its ports and nothing else, which the front end takes as a black box."""
    return text[:text.index("\n);\n") + 4] + "endmodule\n`default_nettype wire\n"


def channel():
    work = FLOW / "hbf_channel_shell"
    work.mkdir(parents=True, exist_ok=True)
    for b in BOXES:
        (work / f"{b}.sv").write_text(shell((ROOT / f"rtl/hbf/{b}.sv").read_text()))
    (work / "ram_1r1w.sv").write_text(shell((ROOT / "rtl/ram_1r1w.sv").read_text()))
    files = [f"/proj/rtl/hbf/{f}.sv" for f in PACKAGES if (ROOT / f"rtl/hbf/{f}.sv").exists()]
    files += [f"/work/{b}.sv" for b in BOXES + ["ram_1r1w"]] + [f"/proj/rtl/hbf/{f}.sv" for f in ("hbf_fifo", "hbf_pins", "hbf_channel")]
    script = (f"read_slang --empty-blackboxes --top hbf_channel --keep-hierarchy {' '.join(files)}; hierarchy -check -top hbf_channel; proc; flatten; "
              "opt -full; memory_map; opt -full; check -assert; techmap; opt -full; stat; select -assert-none t:$_DLATCH_* t:$dlatch")
    p = subprocess.run(["docker", "run", "--rm", "--cpus", os.environ.get("CPUS", "1"), "-v", f"{ROOT}:/proj:ro", "-v", f"{work}:/work:ro",
                        os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"), YOSYS, "-m", "slang", "-p", script], capture_output=True, text=True)
    assert p.returncode == 0, (p.stdout + p.stderr)[-3000:]
    stat = p.stdout[p.stdout.rindex("Printing statistics"):]
    cells = {m[2]: int(m[1]) for m in re.finditer(r"^\s+(\d+)\s+(?:\S+\s+)?(\S+)\s*$", stat, re.M) if m[2].startswith(("$_", "hbf_", "ram_", "$paramod"))}
    flops = sum(n for c, n in cells.items() if "DFF" in c)
    gates = sum(n for c, n in cells.items() if c.startswith("$_") and "DFF" not in c)
    return {"flip_flops": flops, "gates": gates, "latches": 0, "nets_without_or_with_two_drivers": 0,
            "note": "PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4, STAGES 4; blocks and the memory of the log not counted; all but one of the flip-flops are in hbf_pins"}


def pins():
    """Area and timing of the registers on the way to the core dies."""
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "FILES": "rtl/hbf/hbf_fifo.sv rtl/hbf/hbf_pins.sv"}
    subprocess.run(["flow/run_orfs.sh", "hbf_pins", "asap7", "1000", "60", "synth"], cwd=ROOT, env=env, check=True)
    sta = subprocess.run(["flow/synth_sta.sh", "hbf_pins", "asap7", "1000"], cwd=ROOT, env=env, check=True, capture_output=True, text=True).stdout
    stat = (FLOW / "hbf_pins_asap7_1000/reports/asap7/hbf_pins/base/synth_stat.txt").read_text()
    return {"area_um2": round(float(re.search(r"Chip area for module .*?: ([\d.]+)", stat)[1]), 1),
            "min_period_ps": float(re.search(r"period_min = ([\d.]+)", sta)[1]),
            "note": "ASAP7 typical, clock 1000 ps, 200 ps taken at each port, after synthesis, without wires; PL_LG 7, STAGES 4"}


if __name__ == "__main__":
    res = {"command": "python tb/hbf_top/synth.py", "hbf_channel": channel(), "hbf_pins": pins()}
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
