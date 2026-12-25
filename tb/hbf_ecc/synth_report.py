#!/usr/bin/env python3
"""Synthesis numbers of bch_enc and bch_dec (asap7, 1000 ps, without wires) -> results/ecc_synth.json.

  python tb/hbf_ecc/synth_report.py        after both runs of flow/run_orfs.sh ... synth

Reads the cell statistics of each run and calls flow/synth_sta.sh for the minimum period and
the worst path. FLOW_ROOT as for the runs. Areas of a channel (4 decoders, 2 encoders) and of
a stack (16 channels) are sums of cell areas: no wires, no placement density.
"""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NODE, PS = "asap7", 1000
PER_CHANNEL = {"bch_dec": 4, "bch_enc": 2}
CHANNELS = 16


def stat(block, run):
    t = (run / f"reports/{NODE}/{block}/base/synth_stat.txt").read_text()
    rows = re.finditer(r"^\s+(\d+)\s+([\d.E+-]+)\s+\d+\s+[\d.E+-]+\s+(\w+_ASAP7_75t_R)$", t, re.M)
    cells = {m[3]: (int(m[1]), float(m[2])) for m in rows}         # cell type: (count, area)
    area = float(re.search(r"Chip area for module .*?: ([\d.]+)", t)[1])
    seq = float(re.search(r"used for sequential elements: ([\d.]+)", t)[1])
    total = int(re.search(r"^\s+(\d+)\s+\S+\s+\d+\s+\S+ cells$", t, re.M)[1])

    def count(prefix):
        return sum(n for k, (n, _) in cells.items() if k.startswith(prefix))
    return {"cells": total, "area_um2": area, "sequential_area_um2": seq, "flip_flops": count("DFF"),
            "clock_gates": count("ICG"), "xor_xnor": count("XOR") + count("XNOR"), "full_adders": count("FA"),
            "half_adders": count("HA"),
            "xor_xnor_area_um2": round(sum(a for k, (_, a) in cells.items() if k.startswith(("XOR", "XNOR"))), 3)}


def sta(block, flow_root):
    out = subprocess.run([str(ROOT / "flow/synth_sta.sh"), block, NODE, str(PS)], capture_output=True, text=True,
                         env={**os.environ, "FLOW_ROOT": str(flow_root)}, timeout=3000).stdout
    m = re.search(r"period_min = ([\d.]+) fmax = ([\d.]+)", out)
    paths = re.findall(r"Startpoint: (\S+).*?\nEndpoint: (\S+).*?Path Group: (\S+).*?([-\d.]+)\s+slack", out, re.S)
    worst = min((p for p in paths if p[2] != "asynchronous"), key=lambda p: float(p[3]), default=None)
    return {"min_period_ps": float(m[1]), "fmax_mhz": float(m[2]),
            "worst_path": {"from": worst[0], "to": worst[1], "slack_ps_at_1000": float(worst[3])} if worst else None}


def main():
    flow_root = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
    res = {"node": NODE, "clock_ps": PS, "flow": "flow/run_orfs.sh <top> asap7 1000 60 synth; flow/synth_sta.sh",
           "modules": {}}
    for block in PER_CHANNEL:
        run = flow_root / f"{block}_{NODE}_{PS}"
        res["modules"][block] = {**stat(block, run), **sta(block, flow_root)}
    ch = sum(n * res["modules"][b]["area_um2"] for b, n in PER_CHANNEL.items())
    res["calculated"] = {"channel_4dec_2enc_um2": round(ch, 1), "stack_64dec_32enc_mm2": round(ch * CHANNELS / 1e6, 4),
                         "note": "sums of cell areas after synthesis; wires, placement density and clock tree not included"}
    (ROOT / "results/ecc_synth.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
