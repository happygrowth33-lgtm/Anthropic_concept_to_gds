#!/usr/bin/env python3
"""Area and clock limit of every module of the FP8 tile after synthesis (ASAP7, typical corner, no wires),
and from these the area of the whole tile.

  python tb/attn/synth.py                 all modules, one after another
  python tb/attn/synth.py attn_exp ...    only these; the others keep their entry in the result file
  python tb/attn/synth.py --read          no new runs, read what is there
  LAYOUT=<folder of a finished fp8_row, after flow/signoff.sh> python tb/attn/synth.py --read
                                          the row after place and route, too

Writes results/attn_synth.json. Runs lie in $FLOW_ROOT (flow/run_orfs.sh).
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/attn_synth.json"
FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
ROWS, NM, PS = 128, 64, 1000
# module: further source files, how many in a tile of 128 rows. Parameters are the defaults of the RTL: the product.
MODS = {"fp8_row": (["fp8_dot16"], ROWS), "attn_exp": ([], ROWS // 4), "attn_gather": ([], ROWS // 8), "attn_yport": (["attn_fifo"], ROWS // 64),
        "attn_norm": (["attn_fifo"], 1), "attn_seq": ([], 1), "attn_load": ([], 1), "attn_kvbuf": ([], 1)}
# RAM bits of a tile: name -> (words, bits, how many)
RAMS = {"operands (BANK_LG=7)": (128, 512, 2 * ROWS), "KV buffer": (128, 32, 64), "result FIFOs": (128, 52, ROWS // 64), "quotient FIFO": (32, 64, 1)}
BIT = 0.043                                         # um2 per bit, assumed: ASAP7 dummy macros, a lower bound (docs/npu_hbf_design.md, section 12)
PE_ROW_FP4 = 4138.39                                # um2, 128 FP4 x FP4 MACs with block scales (rtl/pe_row_fp4.sv), same kit, same way of measuring


def folder(top):
    return FLOW / f"{top}_asap7_{PS}"


def synth(top):
    env = {**os.environ, "FLOW_ROOT": str(FLOW), "CPUS": "1",
           "FILES": " ".join(f"rtl/attn/{f}.sv" for f in ["attn_pkg", *MODS[top][0], top])}
    subprocess.run(["nice", "-n", "10", str(ROOT / "flow/run_orfs.sh"), top, "asap7", str(PS), "60", "synth"], env=env, check=True)
    r = subprocess.run([str(ROOT / "flow/synth_sta.sh"), top, "asap7", str(PS)], env=env, check=True, capture_output=True, text=True)
    (folder(top) / "sta.txt").write_text(r.stdout)


def read(top):
    stat = (folder(top) / f"reports/asap7/{top}/base/synth_stat.txt").read_text()
    sta = (folder(top) / "sta.txt").read_text()
    area = float(re.findall(r"Chip area for .*?: *([\d.]+)", stat)[-1])
    ff = sum(int(a) for a in re.findall(r"^\s*(\d+)\s.*DFF\w*_ASAP7", stat.split("design hierarchy")[-1], re.M))
    return dict(area_um2=round(area, 1), min_period_ps=float(re.search(r"period_min = ([\d.]+)", sta)[1]), flip_flops=ff, per_tile=MODS[top][1])


def layout(run):
    """The row with its wires: flow/run_orfs.sh ... finish, then flow/signoff.sh."""
    logs = run / "logs/asap7/fp8_row/base"
    end, route = (json.loads((logs / f"{f}.json").read_text()) for f in ("6_report", "5_2_route"))
    part = "finish__design__instance__count__class:sequential_cell"
    corner = {c: (run / f"signoff_{c}.txt").read_text() for c in ("TT", "SS", "FF")}
    tt = [float(x) * 1e3 for x in re.findall(r"^Total +\S+ +\S+ +\S+ +(\S+)", corner["TT"], re.M)]
    return dict(asked_ps=int(re.search(r"asap7_(\d+)", run.name)[1]), flip_flops=end[part],
                min_period_ps={c: float(re.search(r"period_min = ([\d.]+)", t)[1]) for c, t in corner.items()},
                hold_slack_ps={c: float(re.search(r"hold_wns_ps (\S+)", t)[1]) for c, t in corner.items()},
                hold_slack_between_registers_ps={c: float(re.search(r"hold_reg_wns_ps (\S+)", t)[1]) for c, t in corner.items()},
                cells_um2=round(end["finish__design__instance__area__stdcell"], 1), core_um2=round(end["finish__design__core__area"], 1),
                utilisation=round(end["finish__design__instance__utilization"], 4), design_rule_errors=route["detailedroute__route__drc_errors"],
                power_mw_at_the_period_asked=dict(random_data_every_cycle=round(tt[0], 2), only_the_clock=round(tt[1], 2)))


def main():
    args = sys.argv[1:]
    d = json.loads(OUT.read_text()) if OUT.exists() else {"modules": {}}
    for top in [] if "--read" in args else args or MODS:
        synth(top)
        d["modules"][top] = read(top)
        print(top, d["modules"][top], flush=True)
    if "--read" in args:
        d["modules"] = {t: read(t) for t in MODS if (folder(t) / "sta.txt").exists()}
    d["command"] = "python tb/attn/synth.py"
    d["conditions"] = f"ASAP7 typical corner, {PS} ps asked, ports 20 % of the cycle, no wires, area of standard cells"
    if d["modules"].keys() >= MODS.keys():
        m = d["modules"]
        logic = sum(v["area_um2"] * v["per_tile"] for v in m.values())
        ram = {k: w * b * n for k, (w, b, n) in RAMS.items()}
        half = {**ram, "operands (BANK_LG=7)": ram["operands (BANK_LG=7)"] // 2}
        flop = 2 * NM * ROWS                        # a MAC counts as two operations
        d["tile_of_128_rows"] = dict(
            slowest_module_ps=max(v["min_period_ps"] for v in m.values()), logic_um2=round(logic), logic_um2_per_row=round(logic / ROWS, 1),
            share_of_rows=round(m["fp8_row"]["area_um2"] * ROWS / logic, 3), ram_bits=ram,
            ram_um2_assumed_density=round(sum(ram.values()) * BIT), ram_um2_with_half_the_operand_ram=round(sum(half.values()) * BIT),
            tflops_at_1ghz=flop / 1000, tflops_per_mm2_logic=round(flop / 1000 / (logic / 1e6), 1),
            tflops_per_mm2_with_ram=round(flop / 1000 / ((logic + sum(ram.values()) * BIT) / 1e6), 1),
            tflops_per_mm2_with_half_the_operand_ram=round(flop / 1000 / ((logic + sum(half.values()) * BIT) / 1e6), 1))
        d["row_against_pe_row_fp4"] = dict(
            fp8_row_um2_per_mac=round(m["fp8_row"]["area_um2"] / NM, 1), pe_row_fp4_um2_per_mac=round(PE_ROW_FP4 / 128, 1),
            fp8_row_tflops_per_mm2=round(2 * NM / 1000 / (m["fp8_row"]["area_um2"] / 1e6), 1), pe_row_fp4_tflops_per_mm2=round(256 / 1000 / (PE_ROW_FP4 / 1e6), 1))
        d["assumed"] = {"ram_um2_per_bit": BIT, "clock_ghz": 1.0}
        if "LAYOUT" in os.environ:
            d["row_after_layout"] = r = layout(Path(os.environ["LAYOUT"]))
            assert r["flip_flops"] == m["fp8_row"]["flip_flops"], "the layout belongs to another version of the row"
        if "row_after_layout" in d:                 # all modules as densely packed as the row
            r = d["row_after_layout"]
            r["tile_logic_um2_at_this_utilisation"] = round(logic / r["utilisation"])
            r["tile_tflops_per_mm2_logic_at_this_utilisation"] = round(flop / 1000 / (logic / r["utilisation"] / 1e6), 1)
            r["pj_per_mac_without_ram"] = round(r["power_mw_at_the_period_asked"]["random_data_every_cycle"] * r["asked_ps"] / 1000 / NM, 3)
    OUT.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")


main()
