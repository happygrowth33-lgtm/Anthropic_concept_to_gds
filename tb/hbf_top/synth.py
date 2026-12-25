"""Synthesis check of the channel itself -> results/hbf_top_synth.json.

  python tb/hbf_top/synth.py

hbf_channel at full size with its blocks as black boxes: what is left are its wires, the registers on the long ways between
the blocks (hbf_way, hbf_wr_way) and the way to the core dies (hbf_pins). Everything has to have exactly one driver, no latch
may appear. Once with four registers each way in hbf_pins and once with none, as in the layout of the strip. The blocks are
checked by their own scripts. FLOW_ROOT, CPUS and ORFS_IMAGE as in flow/run_orfs.sh.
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
READ = "-D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions"          # as the layout flow reads its sources
BOXES = ["hbf_rd_core", "hbf_wr_ctl", "hbf_dat", "hbf_blk", "hbf_mgt", "hbf_route", "hbf_boot"]
WHOLE = ["hbf_fifo", "hbf_way", "hbf_wr_way", "hbf_pins", "hbf_channel"]


def shell(text):
    """A module with its ports and nothing else, which the front end takes as a black box."""
    return text[:text.index("\n);\n") + 4] + "endmodule\n`default_nettype wire\n"


def channel(stages):
    work = FLOW / "hbf_channel_shell"
    work.mkdir(parents=True, exist_ok=True)
    for b in BOXES:
        (work / f"{b}.sv").write_text(shell((ROOT / f"rtl/hbf/{b}.sv").read_text()))
    files = [f"/proj/rtl/hbf/{f}.sv" for f in PACKAGES] + [f"/work/{b}.sv" for b in BOXES] + [f"/proj/rtl/hbf/{f}.sv" for f in WHOLE]
    script = (f"read_slang {READ} --empty-blackboxes --top hbf_channel -G STAGES={stages} {' '.join(files)}; "
              "hierarchy -check -top hbf_channel; proc; flatten; opt -full; memory_map; opt -full; check -assert; techmap; opt -full; "
              "stat; select -assert-none t:$_DLATCH_* t:$dlatch")
    p = subprocess.run(["docker", "run", "--rm", "--cpus", os.environ.get("CPUS", "1"), "-v", f"{ROOT}:/proj:ro", "-v", f"{work}:/work:ro",
                        os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"), YOSYS, "-m", "slang", "-p", script], capture_output=True, text=True)
    (work / f"stages_{stages}.log").write_text(p.stdout + p.stderr)
    assert p.returncode == 0, (p.stdout + p.stderr)[-3000:]
    stat = p.stdout[p.stdout.rindex("Printing statistics"):]
    cells = {m[2]: int(m[1]) for m in re.finditer(r"^\s+(\d+)\s+(?:\S+\s+)?(\S+)\s*$", stat, re.M)}
    gates = {c: n for c, n in cells.items() if c.startswith("$_")}
    boxes = sorted(b for b in BOXES if any(re.search(rf"\b{b}\b", c) for c in cells))
    assert boxes == sorted(BOXES), f"black boxes found: {boxes}"
    return {"stages": stages, "flip_flops": sum(n for c, n in gates.items() if "DFF" in c),
            "gates": sum(n for c, n in gates.items() if "DFF" not in c), "latches": 0, "nets_without_or_with_two_drivers": 0,
            "warnings": len(re.findall(r"^Warning", p.stdout + p.stderr, re.M))}


if __name__ == "__main__":
    res = {"command": "python tb/hbf_top/synth.py", "size": "PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4", "black_boxes": BOXES,
           "hbf_channel": [channel(4), channel(0)]}
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
