#!/usr/bin/env python3
"""Synthesis check of the parts of hbf_wr_core -> results/hbf_wr_synth.json.

  python tb/hbf_wr/synth.py [unit ...]        synthesise and report
  REPORT=1 python tb/hbf_wr/synth.py          report runs that are there
  FLOW_ROOT, CPUS                             as for flow/run_orfs.sh

ASAP7 typical, clock 1000 ps with 200 ps taken at each port, no wires. The memories are in hbf_wr_core, outside of these
units; ram_bits says what belongs to each of them.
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
NODE, PS = "asap7", 1000
PL_LG, BLK_LG, LB_W, PB_W, UN_LG, CM_LG, OID_W, ID_W = 7, 10, 6, 7, 6, 10, 12, 14
BASE = ["hbf/hbf_pkg", "hbf/hbf_mgt_pkg", "hbf/hbf_wr_pkg", "hbf/hbf_rr", "hbf/hbf_fifo"]
UNITS = {"hbf_wr_in": [], "hbf_wr_ans": [], "hbf_wr_dir": [], "hbf_wr_pln": [], "hbf_wr_fw": [],
         "hbf_wr_ld": ["hbf_ecc/bch_code_pkg", "hbf_ecc/bch_enc", "hbf/hbf_scr"], "hbf_scr": []}
NU, NC = 1 << UN_LG, 1 << CM_LG
RAMS = {  # words, bits, how many: all with one write and one read port; `there` has bit enables
    "hbf_wr_in": {"data": (NU * 32, 512, 2)},
    "hbf_wr_ans": {"who": (NC, ID_W + 2, 1), "st": (NC, 9, 1), "un": (NC, CM_LG, 1), "idn": (NC, CM_LG, 1), "free": (NC, CM_LG, 1),
                   "first": (NU, CM_LG, 1), "last": (1 << OID_W, CM_LG + 1, 4)},
    "hbf_wr_dir": {"claim": (NU, CM_LG + 64, 1), "time": (NU, 32, 1), "there": (NU, 64, 1)},
    "hbf_wr_pln": {"info": (2 << PL_LG, UN_LG + PB_W + LB_W + BLK_LG, 1)},
    "hbf_wr_fw": {"flist": (2 << PL_LG, UN_LG + PL_LG + 1, 1)},
}


def bits(top):
    return sum(w * b * n for w, b, n in RAMS.get(top, {}).values())


def run(top):
    files = " ".join(f"rtl/{f}.sv" for f in ([] if top == "hbf_scr" else BASE) + UNITS[top] + ["hbf/" + top])
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "FILES": files}
    env.pop("PARAMS", None)
    work = FLOW / f"{top}_{NODE}_{PS}"
    sta, stamp = work / "sta.txt", work / "sources"
    if not os.environ.get("REPORT"):
        work.mkdir(parents=True, exist_ok=True)
        stamp.write_text(hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in files.split())).hexdigest()[:8])
        subprocess.run(["flow/run_orfs.sh", top, NODE, str(PS), "60", "synth"], cwd=ROOT, env=env, check=True)
        sta.write_text(subprocess.run(["flow/synth_sta.sh", top, NODE, str(PS)], cwd=ROOT, env=env, check=True,
                                      capture_output=True, text=True).stdout)
    stat = (work / f"reports/{NODE}/{top}/base/synth_stat.txt").read_text()
    seq = re.search(r"sequential elements: ([\d.]+)", stat)
    text = sta.read_text()
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)(.*?)Path Group: (\S+).*?([-\d.]+)\s+slack", text, re.S)
    worst = min((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    now = hashlib.sha256(b"".join((ROOT / f).read_bytes() for f in files.split())).hexdigest()[:8]
    return {"parameters": f"PL_LG {PL_LG} BLK_LG {BLK_LG} LB_W {LB_W} UN_LG {UN_LG} CM_LG {CM_LG} OID_W {OID_W}",
            "sources": stamp.read_text().strip(), "sources_unchanged": stamp.read_text().strip() == now,
            "area_um2": round(float(re.search(r"Chip area for module .*?: ([\d.]+)", stat)[1]), 1),
            "flip_flop_area_um2": round(float(seq[1]), 1) if seq else 0.0, "ram_bits": bits(top),
            "min_period_ps": float(re.search(r"period_min = ([\d.]+)", text)[1]), "worst_path": f"{worst[0]} -> {worst[2]}",
            "from_port": "input port" in worst[1], "to_port": "output port" in worst[3],
            "command": f'FILES="{files}" flow/run_orfs.sh {top} {NODE} {PS} 60 synth'}


def main():
    out = ROOT / "results/hbf_wr_synth.json"
    for top in sys.argv[1:] or UNITS:
        row = run(top)
        print(top, row, flush=True)
        res = json.loads(out.read_text()) if out.exists() else {"units": {}}
        res["units"][top] = row
        res["rams"] = {name: {"words": w, "bits": b, "count": n} for of in RAMS.values() for name, (w, b, n) in of.items()}
        res["ram_bits"] = sum(bits(t) for t in RAMS)
        res["note"] = f"{NODE} typical, clock {PS} ps, 200 ps taken at each port, after synthesis, without wires; memories are outside of the units"
        out.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
