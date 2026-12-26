#!/usr/bin/env python3
"""The table of placed and routed blocks in the design document, from results/layout.json.

  python tools/laytab.py          prints it; tools/filldoc.py puts it into the document
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# NPU: block and what follows the clock in the name of its run -> name in the table. Other runs of these blocks are left out.
NAME = {("hbf_rd_lane", ""): "Read lane", ("pe_row", ""): "INT4/INT8 row", ("pe_row_fp4", ""): "FP4 row, first version",
        ("pe_row_fp4", "cg_hard"): "FP4 row, macro with clock gates, version before", ("pe_row_fp4", "cg_hard_v2"): "FP4 row, macro with clock gates", ("pe_group_fp4", ""): "Group of 32 FP4 rows, built from the macro",
        ("fp8_row", "cg"): "FP8 row with clock gates"}
# Everything else is a part of the base die or of the link and needs no entry here; its best run counts, whatever it is called.
MORE = {"weight_stage_ctl": "Weight staging circuit, control", "hbf_rd_lane_ctl": "Read lane, control", "swiglu_lane": "SwiGLU, one lane", "fp8_row_core": "FP8 row of today's circuits",
        "attn_trunk": "Attention tile: clock, reset and results along its edge; refused, its results are inverted", "attn_spine": "Attention tile: clock and reset for two groups",
        "attn_turn": "Attention tile: takes the buses from one column to the next", "attn_head": "Attention tile: its sequencer, the buffer for keys and values, the dividers",
        "norm_rope_unit": "Vector unit: norm and position code, with its memories", "hbf_sync_all": "Every kind of clock crossing once, a test piece",
        "mac_tile_fp4_core": "FP4 tile, without its rows", "eng_reduce": "Expert engine: sum over the experts of a token", "npu_disp": "Compute die: dispatcher and the lists of the layers",
        "router_top4": "Expert engine: which four experts a token goes to, with what weight", "block_topk": "Attention: best blocks of a query token",
        "ucie_adapter_wrap": "UCIe adapter with its buffer for repeats", "hbf_base_die_fdi": "Link: keeps the protocol layer alive while the adapter is reset",
        "hbf_sbreg_host": "NPU end of the registers over the sideband",
        "hbf_rd_dir": "Base die, read path: state of a quarter of the planes", "hbf_rd_port": "Base die, read path: one AXI port",
        "bch_enc": "Base die, error correction: one encoder with clock gates", "hbf_ecc_dec": "Base die, error correction: one decoder",
        "hbf_wr_in": "Base die, write path: intake of commands and data", "hbf_wr_dir": "Base die, write path: list of the waiting pages",
        "hbf_wr_ld": "Base die, write path: scrambler and encoders", "hbf_wr_pln": "Base die, write path: control of the planes",
        "hbf_wr_ans": "Base die, write path: answers", "hbf_wr_ctl": "Base die, write path: control, with 13 memories", "hbf_wr_fw": "Base die, write path: reads of waiting pages",
        "hbf_blk": "Base die: block management", "hbf_blk_core": "Base die: block management", "hbf_cmd": "Base die: command bus to the NAND dies",
        "hbf_csr": "Base die: registers", "hbf_log": "Base die: logs", "hbf_route": "Base die: split of data and administration commands",
        "hbf_sbreg": "Base die: registers over the sideband", "hbf_therm": "Base die: control of the heat", "hbf_mgt": "Base die: registers, log, control of the heat", "hbf_die_aon": "Base die: part that is always on",
        "hbf_boot": "Base die: start-up and saved tables", "hbf_die_pins": "Base die: one step of the registers on the way to the vertical connections"}
SKIP = {"noc_wire"}                                         # strips of wire for the wire energy
NODE = {"asap7": "7 nm", "gt3": "3 nm", "gt2n": "2 nm"}


def table(rows):
    npu, best = {b for b, _ in NAME}, {}
    for r in rows:
        b, v, n = r["block"], r.get("variant", ""), r["node"]
        k = (b, v, n) if b in npu else (b, "", n)
        if b in SKIP or b in npu and (b, v) not in NAME:
            continue
        rank = lambda r: (r["route_drc"] == 0, "fmax_mhz_TT" in r, -r["clock_ps"], -r["die_um2"])
        if k not in best or rank(r) > rank(best[k]):        # of several runs a clean one, then the one with the faster clock, then the smaller one
            best[k] = r
    order = [b for b, _ in NAME] + list(MORE)
    place = lambda k: (list(NAME).index(k[:2]) if k[:2] in NAME else len(NAME) + (order.index(k[0]) if k[0] in order else len(order)), k[0], list(NODE).index(k[2]))
    out = ["| Block | Process | Clock asked for | Maximum clock, typical | Slow corner | Area | Power at 1 GHz, busy / idle | Violations reported by the router |", "|---|---|---|---|---|---|---|---|"]
    for k in sorted(best, key=place):
        (b, v, n), r = k, best[k]
        name = NAME.get((b, v)) or (f"{MORE[b]} (`{b}`)" if b in MORE else f"`{b}`")
        way = "fmax_pins_mhz" if b == "hbf_die_pins" else "fmax_mhz"          # in that one every way begins or ends at a pin, so its budgets there make the clock
        mhz = lambda c: f"{round(r[f'{way}_{c}']):,} MHz" if r.get(f"{way}_{c}") else "–"
        ghz = 1e3 / r.get("check_ps_TT", r["clock_ps"])     # the newer sign-off runs all blocks at one clock, whatever was asked for in the layout
        mw = f"{r['power_busy_mw'] / ghz:.1f} / {r['power_idle_mw'] / ghz:.1f} mW" if r.get("power_busy_mw") and r["clock_ps"] < 1100 else "–"     # slow blocks never see 1 GHz
        out.append(f"| {name} | {NODE[n]} | {r['clock_ps']:,} ps | {mhz('TT')} | {mhz('SS')} | {r['die_um2']:,.0f} µm² | {mw} | {r['route_drc']} |")
    return "\n".join(out)


if __name__ == "__main__":
    print(table(json.loads((ROOT / "results/layout.json").read_text())))
