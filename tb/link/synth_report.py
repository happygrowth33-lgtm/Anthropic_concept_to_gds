#!/usr/bin/env python3
"""Area and clock limit of the link after synthesis -> results/link_synth.json

  FLOW_ROOT=<folder with the runs> python tb/link/synth_report.py

Reads every finished run in FLOW_ROOT: the cell statistics, the netlist and sta.txt, which is the saved output of
flow/synth_sta.sh. The RAMs of the open core are replaced by rtl/link/synth/aou_tpsram_edge.sv for synthesis; the cells
of that stand-in are found in the netlist and subtracted. What the RAMs hold is calculated from their shape in the open core.
"""
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FLOW = Path(os.environ["FLOW_ROOT"])
OUT = Path(os.environ.get("RESULTS", ROOT / "results")) / "link_synth.json"
STAND_IN = ".u_tpsram."
BIT = 0.043                 # um2 per RAM bit, assumed: the figure of docs/npu_hbf_design.md, a lower bound and hardly reached by RAMs of 18 rows
STORES = (960, 48)          # granules per port: the data class that arrives, and the one that never does (hbf_link_host, hbf_link_dev)


def ram(granules, word=8, per_cycle=48):
    """Shape of a granule store: banks x rows x bits, as in AOU_RX_GRANULE_STORE.sv lines 66-79."""
    banks = (2 * (word - 1) + per_cycle) // word
    words = (granules + 2 * (word - 1)) // word
    return banks, -(-words // banks), word * 40


def cell_areas(stat):
    """Area of one cell of each kind, from the statistics table of yosys."""
    rows = re.findall(r"^\s+(\d+)\s+([\d.e+]+)\s+\d+\s+[\d.e+]+\s+(\w+_ASAP7_75t_\w+)$", stat, re.M)
    return {k: float(a) / int(n) for n, a, k in rows}, sum(float(a) for _, a, _ in rows), sum(int(n) for n, _, _ in rows)


def netlist(text):
    """[(kind, name, {pin: net})] of a flat netlist."""
    cells = []
    for kind, name, pins in re.findall(r"^  (\w+_ASAP7_75t_\w+) (\\\S+ |\w+) *\(\n(.*?)\n  \);", text, re.M | re.S):
        cells.append((kind, name.strip().lstrip("\\"), dict((p, n.strip()) for p, n in re.findall(r"\.(\w+)\((.*?)\)(?:,|$)", pins, re.M))))
    return cells


def stand_in(cells, area):
    """Cells of the RAM stand-ins: their flip-flops and all logic between those."""
    is_ff = [k.startswith("DFF") for k, _, _ in cells]
    outs = ("QN", "Q", "Y", "CON", "SN")
    driver = {p[o]: i for i, (_, _, p) in enumerate(cells) for o in outs if o in p}
    mine = {i for i, (_, n, _) in enumerate(cells) if is_ff[i] and STAND_IN in n}
    nets = [cells[i][2]["D"] for i in mine if ".QA[" in cells[i][1]]
    while nets:
        i = driver.get(nets.pop())
        if i is None or i in mine or is_ff[i]:
            continue
        mine.add(i)
        nets += [n for p, n in cells[i][2].items() if p not in outs]
    return sum(area[cells[i][0]] for i in mine), len(mine), sum(is_ff[i] for i in mine)


def run(folder):
    block = folder.name.split("_asap7_")[0]
    base = f"asap7/{block}/base"
    stat = (folder / "reports" / base / "synth_stat.txt").read_text()
    area, total, count = cell_areas(stat)
    cells = netlist((folder / "results" / base / "1_2_yosys.v").read_text())
    assert len(cells) == count, f"{folder.name}: {len(cells)} cells read, {count} reported"
    a, n, ff = stand_in(cells, area)
    parts = defaultdict(float)
    for kind, name, _ in cells:
        if kind.startswith("DFF") and STAND_IN not in name:
            parts[part(name)] += area[kind]
    sta = (folder / "sta.txt").read_text()
    period = float(re.search(r"period_min = ([\d.]+)", sta)[1])
    path = next(p for p in sta.split("Startpoint: ")[1:] if "Path Group: clk" in p)
    kinds = Counter(k.split("x")[0].split("_")[0] for k, _, _ in cells)
    return dict(module=block, parameters=folder.name.split("_1000_")[1] if "_1000_" in folder.name else "", node="asap7, typical corner, no wires",
                area_um2=round(total - a, 1), cells=count - n, flip_flops=sum(v for k, v in kinds.items() if k.startswith("DFF")) - ff,
                ram_stand_in_um2=round(a, 1), min_period_ps=period, clock_GHz=round(1000 / period, 3),
                worst_path=dict(start=path.split()[0], end=re.search(r"Endpoint: (\S+)", path)[1], cells=path.count("_ASAP7_75t_") - 1), flip_flop_area_by_part_um2={k: round(v, 1) for k, v in sorted(parts.items(), key=lambda x: -x[1])})


def part(name):
    """Which part of the link a register belongs to."""
    n = name.lower()
    if "u_aou." not in n:
        return "our slices and bring-up"
    for key, what in (("tpsram", "ram"), ("aou_tx_core", "TX packer and flit buffer"), ("granule_store", "RX granule stores, without RAM"),
                      ("aou_rx_core", "RX unpacker"), ("axi4mux", "AXI splitter and mux"), ("crd", "credits"), ("sfr", "registers"), ("fdi", "FDI")):
        if key in n:
            return what
    return "rest of the open core"


def four_ports(runs, module):
    """Paper estimate for four ports: what one more port cost, twice more than measured. The packer grows faster than that."""
    a = {r["parameters"]: r["area_um2"] for r in runs if r["module"] == module}
    return round(a["PORTS1"] + 3 * (a["PORTS2"] - a["PORTS1"])) if {"PORTS1", "PORTS2"} <= set(a) else None


def main():
    runs = [run(f) for f in sorted(FLOW.iterdir()) if (f / "sta.txt").exists()]
    shapes = [ram(g) for g in STORES]
    bits = 4 * sum(b * r * w for b, r, w in shapes)
    out = dict(runs=runs, four_ports=dict(
        logic_um2_calculated={m: four_ports(runs, m) for m in ("hbf_link_host", "hbf_link_dev")},
        ram_shapes_per_port=[f"{b} banks of {r} x {w} bits" for b, r, w in shapes], ram_bits_per_end_calculated=bits,
        ram_um2_per_bit_assumed=BIT, ram_um2_calculated=round(bits * BIT)))
    print(json.dumps(out, indent=1))
    OUT.write_text(json.dumps(out, indent=1) + "\n")


main()
