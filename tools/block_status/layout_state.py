"""python layout_state.py <repository>: docs/layout_state.md from stages.json, with the pictures of docs/img/layouts/ that exist."""
import json, sys
from pathlib import Path
H = Path(__file__).resolve().parent; REPO = Path(sys.argv[1]) if __name__ == "__main__" else H; IMG = REPO / "docs/img/layouts"
S = json.loads((H / "stages.json").read_text()); TIME = (H / "blocks.py").read_text().split('TIME = "')[1].split('"')[0]
ORDER = ["floorplan", "placed", "clock tree", "global routing", "routing", "drawn", "routed", "accepted"]
WORDS = {"none": "trial only", "floorplan": "floorplan", "placed": "placed", "clock tree": "clock tree", "global routing": "global routing", "routing": "in detailed routing", "drawn": "wires drawn", "routed": "routed", "accepted": "**accepted**"}
FROM = {"npu_channel": "8df81cc", "attn_tile": "8df81cc", "hbm_ctrl_ram": "a8b6a1c", "mac_tile_fp4_core": "0c6bf9b", "npu_rd_lane": "0c6bf9b",
        "npu_hbm_end": "0c6bf9b", "npu_edge_a": "0c6bf9b", "hbf_mgt": "adeb909", "eng_reduce": "5c7ac70", "npu_disp": "6f5e069", "router_top4": "ebc5aec", "hbf_boot": "fc1516a", "hbf_die_pins": "fc1516a", "block_topk": "53ec802",
        "attn_head": "b243d4a", "norm_rope_unit": "29a75d0", "attn_spine": "9781855", "attn_turn": "8c156e3", "pe_row_fp4": "95974aa", "hbf_route": "36d2d62"}      # brought to their stage by another agent on 26 December, with the commit
OTHER = tuple(FROM); COMMITS = list(dict.fromkeys(FROM.values()))
MENDED = {"hbf_mgt": "54 straps of its supply grid made longer since", "npu_disp": "2 straps of its supply grid made longer since", "attn_turn": "23,569 pieces of its supply grid turned since"}      # repairs in the finished layout (flow/strap_ends.tcl)
WRONG = {}      # what the numbers do not show
TOLD = ("hbm_ctrl_ram",)      # of these the runs are not in the repository
JOINTS = ("attn_tile", "npu_channel")      # of these their GDS files and reports are in the repository. The report on the clock saw a single path, that of the reset (6_finish.rpt)
NUMBER = "none one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty twenty-one twenty-two twenty-three twenty-four twenty-five twenty-six twenty-seven twenty-eight twenty-nine thirty".split()
SAID = {"npu_channel": "timing not evaluated; every connection and all 11,828 pins checked, no fault",
        "attn_tile": "both supplies in four pieces, joined only by the level above; timing not evaluated"}
LATE = "{:,} of {:,} output pins too slow with the wire of the neighbour"      # flow/edges.tcl, results/layout_edges.txt: only where the .sdc of the block itself sets that load
f = lambda v, k=0: "" if v is None else f"{v:,.{k}f}"


BANDS = ("hbf_die_band0", "hbf_die_band1")


def faults(o):
    """What is wrong in the state it has reached, in words."""
    x = []; s = o.get("sign", {})
    if o["stage"] == "accepted" or (o["stage"] == "routed" and s):
        h = [s.get(f"hold_reg_wns_ps_{c}") for c in ("TT", "SS", "FF")]; low = min((v for v in h if v is not None), default=0)
        if low < 0: x.append(f"hold {low:.1f} ps in the worst corner")
        if o["stage"] == "routed":                                                                  # accepted ones have passed these
            late = min(o.get("sign_pins_ps", 0), s.get("setup_wns_ps_TT", 0)); early = min(s.get(f"hold_wns_ps_{c}", 0) for c in ("TT", "SS", "FF"))
            if late < 0: x.append(f"set-up {late:.0f} ps at the pins")
            if early < 0 <= low: x.append(f"hold {early:.0f} ps at the pins")
            if o.get("drop_mv"): x.append(f"voltage drop {o['drop_mv']:.0f} mV on both supplies, 35 allowed")
        if o["key"] in BANDS and o["stage"] == "accepted":
            x.append(f"pin-to-pin setup {s['setup_wns_ps_TT']:+.1f} / {s['setup_wns_ps_SS']:+.1f} ps at TT / SS")
            x.append(f"slowest edge {s['out_edge_worst_ps_TT']:.0f} ps at 30 fF (TT)")
            if s["out_edges_over_100_ps_TT"]:
                x.append(f"{int(s['out_edges_over_100_ps_TT'])} outputs over 100 ps to check at integration")
        if o["key"] in WRONG: x.insert(0, WRONG[o["key"]])
        if o.get("grid"): x.append(f"{o['grid']} vias of the supply grid without metal around them")          # rule V5.M5.EN.1 of the kit; every other finished block has none
        if o.get("late_outputs"): x.append(LATE.format(*o["late_outputs"]))
        if s.get("slew_violations_TT"): x.append(f"{s['slew_violations_TT']:.0f} slow edge" + ("s" if s["slew_violations_TT"] > 1 else ""))
        return "; ".join(["0 routing violations", *x])
    if o["key"] in SAID: return SAID[o["key"]]
    if o.get("stopped"): return o["stopped"]
    if o["stage"] == "routing" and o.get("passes"): x.append(f"{o['passes'][-1]:,} routing violations after pass {len(o['passes'])}, router still at work")
    if o["stage"] == "routed": x.append(f"{o['drc']} routing violations")
    if o.get("crowd"): x.append(f"global routing: {len(o['crowd'])} places without room for all wires")
    if o.get("setup_n"): x.append(f"set-up {o['setup_ps']:.0f} ps in {o['setup_n']:,} paths")
    if (o.get("hold_ps") or 0) < 0: x.append(f"hold {o['hold_ps']:.1f} ps in {o['hold_n']:,} paths")
    if o.get("slew_n"): x.append(f"{o['slew_n']:,} slow edge" + "s" * (o["slew_n"] > 1))
    if o.get("cap_n"): x.append(f"{o['cap_n']} load" + "s" * (o["cap_n"] > 1) + " too large")
    if o.get("late_outputs"): x.append(LATE.format(*o["late_outputs"]))
    return "; ".join(x) or ("no result after its clock tree stored" if o.get("cells") is None else "none")


def mhz(o):
    if o["key"] in (*BANDS, "npu_spine", "attn_spine", "attn_trunk", "attn_turn", "attn_tile", "npu_channel"): return ""          # wires, repeaters, or macro joins: no clock of its own
    s = o.get("sign", {}); k = "fmax_pins_mhz" if o["key"] == "hbf_die_pins" else "fmax_mhz"          # in that one every way begins or ends at a pin, so its budgets there make the clock
    if s.get(k + "_TT"): return f"{s[k + '_TT']:,.0f} / {s.get(k + '_SS', 0):,.0f}"
    v = o.get("quick_mhz") or o.get("mhz"); return f"≈ {v:,.0f}" if v else ""


def main():
    n = {}
    for o in S: n[o["stage"]] = n.get(o["stage"], 0) + 1
    pending = f" Routing is complete on {n['routed']} more, pending acceptance." if n.get("routed") else ""
    out = [f"""# Layout of every block: stage reached and violations

State of {TIME}. 7 nm (ASAP7, a predictive kit that nobody can manufacture). Made by `tools/block_status/stages.py` and `layout_state.py` from the files of the layout queue.

**{n.get('accepted', 0)} accepted layouts** include {n.get('accepted', 0) - 1} blocks and one test piece (`hbf_sync_all`).{pending} See [the sign-off record](../flow/plan/judged.md) for timing margins, warnings and proofs. The exception for `hbf_ecc_dec` covers 426 of 26,709 functions without a completed RTL proof ([HANDOVER.md](../HANDOVER.md), section 6).
**Not begun:** both dies as finished layouts. The UCIe PHY is put aside, HBM4 and flash dies are models.

- Stages, in this order: placed, clock tree, global routing, detailed routing, routed, accepted. "Wires drawn": a script has drawn the wires between finished outlines instead of the router; "floorplan": macros, power grid and pins have their places.
- **{NUMBER[len(OTHER)].capitalize()} blocks were brought to their stage by another agent** on 26 December 2026, 02:32 to 13:25 UTC (commits {', '.join(COMMITS[:-1])} and {COMMITS[-1]}): {", ".join(f"`{x}`" for x in OTHER)}. Files and reports of {" and ".join(f"`{x}`" for x in JOINTS)} are in `gds/` and `results/layout_runs/`. The files were read once more here: the same shapes as in the reports, no signal touches a supply. The reports on their clock saw the reset wire alone, so the times between their blocks are not known. {" and ".join(f"`{x}`" for x in TOLD)} uses the reported estimate. Its picture shows only the memory locations. The other {NUMBER[len(OTHER) - len(JOINTS) - len(TOLD)]} have their reports in `results/layout_runs/` and their databases in the branch `layout-databases`.
- **`hbf_mgt` and `npu_disp` were repaired after their routing**: 54 and 2 straps of their supply grids ended too early (rule V5.M5.EN.1 of the kit). They were made 12 nm longer in the finished layouts, no cell and no signal has moved, and every check was run again. Eight layouts that wait for their routing have the same fault in 1,211 places; [HANDOVER.md](../HANDOVER.md), section 4, step 3, names them and the command that cures it.
- **`attn_turn` was repaired after its routing**, too: 23,569 pieces of its supply grid on M4 stood across their direction (rule V3.M4.AUX.2 of the kit), because its grid file did not name the step that turns them. No cell and no signal has moved, and every check was run again.
- **`hbf_die_pins` was repaired after its routing**, too: 118 more pieces of supply strap at its upper edge, where the supplies lost 72 mV (28 now, 35 are allowed). No cell and no signal has moved, and every check was run again.
- **Violations** are those of the stage that is named, counted by OpenROAD in the typical corner against the clock that the run aims at (900 to 1,000 ps in most cases), paths to the pins with their share for the neighbour included. Before the routing they are normal; the later steps repair most of them. "Output pins too slow with the wire of the neighbour": with 30 fF behind the pin the edge takes more than the 320 ps at which the library ends. This is named where blocks touch and nothing fits in between; [results/layout_edges.txt](../results/layout_edges.txt) has it for all others, too.
- **Clock**: finished blocks: from the extracted wires, typical / slow corner. Others: estimate from the stage reached (≈, typical corner, register to register).
"""]
    big = sorted(p.name for p in IMG.glob("0*.png")) if IMG.exists() else []
    title = {"01_channel.png": "One channel of the base die, every block in its place", "02_npu_strip.png": "One flash channel of the NPU, every block in its place", "03_die.png": "Base die, drawn on 26 December at 00:10 UTC; the tables below have the present stages", "04_npu_die.png": "Compute die (NPU)"}
    for p in big: out.append(f"**{title.get(p, p)}**\n\n![{title.get(p, p)}](img/layouts/{p})\n")
    for g in dict.fromkeys(o["group"] for o in S):
        out.append(f"\n## {g}\n\n| Block | What it does | Stage | Cells | Macros | Clock, MHz | Violations at this stage | Run |\n|---|---|---|---|---|---|---|---|")
        for o in (o for o in S if o["group"] == g):
            name = o["key"].replace("band0", "band (even)").replace("band1", "band (odd)").replace("_c3", "").replace("_core_c3", "_core"); pic = IMG / f"{o['key']}.png"
            out.append(f"| {f'[`{name}`](img/layouts/{pic.name})' if pic.exists() else f'`{name}`'} | {o['what']} | {WORDS[o['stage']]} | {f(o.get('cells'))} | {f(o.get('macros')) if o.get('macros') else ''} | {mhz(o)} | {faults(o)} | {'`' + o['run'] + '`' if o['run'] else 'trials outside the queue, [npu](handover/npu.md)'} |")
    (REPO / "docs/layout_state.md").write_text("\n".join(out) + "\n"); print("docs/layout_state.md", n)


if __name__ == "__main__": main()
