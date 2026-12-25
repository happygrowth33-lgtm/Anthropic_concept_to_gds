"""<log of synth.sh> and synth_stat.txt of the last synthesis -> results/ucie_adapter_synth.json"""
import json, os, re, sys
S = os.environ["S"]
sys.path.insert(0, f"{S}/ucie_repo/tb/ucie/adapter")
from run import version  # noqa: E402
log = open(sys.argv[1]).read()
stat = open(f"{S}/synth_ucie_a/ucie_adapter_asap7_1000/reports/asap7/ucie_adapter/base/synth_stat.txt").read()
period, fmax = map(float, re.search(r"period_min = ([\d.]+) fmax = ([\d.]+)", log).groups())
clk = log[log.index("Path Group: clk"):]
start, end = re.findall(r"Startpoint: (\S+)", log)[-1], re.findall(r"Endpoint: (\S+)", log)[-1]
arrive = float(re.search(r"([\d.]+)\s+data arrival time", clk)[1])
slack = float(re.search(r"([\d.]+)\s+slack", clk)[1])
area = float(re.search(r"Chip area for (?:top )?module '\\ucie_adapter': ([\d.]+)", stat)[1])
seq = re.search(r"of which used for sequential elements: ([\d.]+) \(([\d.]+)%\)", stat)
cells = [int(x) for x in re.findall(r"^\s+(\d+)\s.*\scells$", stat, re.M)]
kinds = {k: int(n) for n, k in re.findall(r"^\s+(\d+)\s.*\s(\w+_ASAP7_75t_\w+)$", stat, re.M)}
flops = sum(n for k, n in kinds.items() if k.startswith("DFF"))
xors = sum(n for k, n in kinds.items() if k.startswith(("XOR", "XNOR")))
ram = 130048 * 0.043
edge = 16 * 388.8
res = {
 "module": "ucie_adapter", "rtl": version()["rtl"], "parameters": {"RETRY_LG": 6}, "node": "ASAP7, typical corner, RVT", "clock_ps": 1000,
 "command": "FLOW_ROOT=<dir> CPUS=1 FILES=\"rtl/ucie/ucie_adapter_pkg.sv rtl/ucie/ucie_adapter_tx.sv rtl/ucie/ucie_adapter_rx.sv rtl/ucie/ucie_adapter_sb.sv rtl/ucie/ucie_adapter_lsm.sv rtl/ucie/ucie_adapter.sv\" flow/run_orfs.sh ucie_adapter asap7 1000 60 synth; FLOW_ROOT=<dir> flow/synth_sta.sh ucie_adapter asap7 1000",
 "wires": "none, no clock tree, no layout",
 "min_period_ps": period, "fmax_MHz": fmax, "area_um2": area, "sequential_area_um2": float(seq[1]), "sequential_percent": float(seq[2]),
 "cells": cells[-1] if cells else None, "flops": flops, "xor_and_xnor_cells": xors,
 "slowest_path": {"from": start, "to": end, "arrival_ps": arrive, "slack_ps": slack},
 "calculated": {
  "retry_ram_bits": 130048, "um2_per_ram_bit_assumed": 0.043, "retry_ram_um2": round(ram, 1),
  "sixteen_adapters_logic_mm2": round(16 * area / 1e6, 4), "sixteen_retry_rams_mm2": round(16 * ram / 1e6, 4),
  "edge_of_16_modules_um": edge, "strip_depth_logic_um": round(16 * area / edge, 1), "strip_depth_logic_and_ram_um": round(16 * (area + ram) / edge, 1),
  "bump_field_depth_um_from_figure_37": 1060, "share_of_bump_field": round((area + ram) / (388.8 * 1060), 4),
  "retry_buffer_of_flip_flops_um2": round(130048 * 0.2916)},
}
json.dump(res, open(f"{S}/ucie_repo/results/ucie_adapter_synth.json", "w"), indent=1)
open(f"{S}/ucie_repo/results/ucie_adapter_synth.json", "a").write("\n")
print(json.dumps(res, indent=1))
