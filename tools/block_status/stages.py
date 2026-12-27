"""Stage and violations of the layout of every block, read from the files of the layout queue: python stages.py [folder of the queue] -> stages.json, layout_state.md.

Stages: placed, clock tree, global routing, routing (still running), routed, accepted (every check passed). Violations are counted by OpenROAD against the clock that the run aims at."""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAY = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LAY_HOME", HERE.parent.parent / "lay"))
R = LAY / "runs"
# (key, module, run, group, what it does)
A, B, C, D, E, F = "Base die, one channel (16 of them)", "Base die, inside the read core and the data path", "Base die, level of the die", "NPU, one flash channel (64 of them)", "NPU, FP4 tile and helpers", "NPU, attention tile"
BLOCKS = [
    ("ucie_adapter_wrap", "ucie_adapter_wrap", "ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard", A, "UCIe adapter: CRC, repeat, start of the link"),
    ("hbf_link_dev", "hbf_link_dev", "hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1", A, "AXI over UCIe, side of the flash"),
    ("hbf_route", "hbf_route", "hbf_route_asap7_900_cg_hard", A, "sends what arrives to the read path, the write path or the registers"),
    ("hbf_rd_core_c3", "hbf_rd_core", "hbf_rd_core_asap7_1000_cg_c3", A, "read path: ports, directories, decoders and 44 memories for the pages"),
    ("hbf_wr_ctl", "hbf_wr_ctl", "hbf_wr_ctl_asap7_1000_cg_v2_e1", A, "write path, the host's half: commands, waiting pages, answers"),
    ("hbf_dat", "hbf_dat", "hbf_dat_asap7_1000_cg_v4", A, "write data, encoders and the arbiter at the flash dies"),
    ("hbf_blk", "hbf_blk", "hbf_blk_asap7_1000_cg_v3", A, "tables of blocks: spares, wear, counters"),
    ("hbf_mgt", "hbf_mgt", "hbf_mgt_asap7_900_cg_hard", A, "registers, ADMIN commands, log, heat control"),
    ("hbf_boot", "hbf_boot", "hbf_boot_asap7_900_cg_hard", A, "start-up, saved tables, orderly stop"),
    ("hbf_cmd", "hbf_cmd", "hbf_cmd_asap7_900_cg", A, "the only one that talks to the flash dies"),
    ("hbf_sbreg", "hbf_sbreg", "hbf_sbreg_asap7_900_cg", A, "registers of a channel through the sideband of the link"),
    ("hbf_base_die_ch", "hbf_base_die_ch", "hbf_base_die_ch_asap7_1000_STAGES0_t5", A, "whole strip of one channel, blocks as macros (trial t5)"),
    ("hbf_rd_port", "hbf_rd_port", "hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3", B, "one of four AXI read ports"),
    ("hbf_rd_dir", "hbf_rd_dir", "hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3", B, "directory of a quarter of the planes"),
    ("hbf_ecc_dec", "hbf_ecc_dec", "hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2", B, "decoder, repairs 6 wrong cells in 576"),
    ("hbf_wr_dir", "hbf_wr_dir", "hbf_wr_dir_asap7_900_cg_hard_v4", B, "pages that wait for their program"),
    ("hbf_sync_all", "hbf_sync_all", "hbf_sync_all_asap7_900", B, "every kind of clock crossing once: a test piece, not a part of the die"),
    ("hbf_die_band0", "hbf_die_band", "hbf_die_band_asap7_1000_ODD0_hard_v2", C, "wires between PHY and strips, even channels"),
    ("hbf_die_band1", "hbf_die_band", "hbf_die_band_asap7_1000_ODD1_hard_e1", C, "wires between PHY and strips, odd channels"),
    ("hbf_die_pins", "hbf_die_pins", "hbf_die_pins_asap7_1000_cg_hard_e1", C, "one step of the registers on the way to the vertical connections"),
    ("hbf_die_aon", "hbf_die_aon", "hbf_die_aon_asap7_5000_cg_hard_e1", C, "all that runs with the reference clock: resets, always-on registers"),
    ("hbf_base_die_fdi", "hbf_base_die_fdi", "hbf_base_die_fdi_asap7_900_cg", C, "keeps the link alive while the adapter is reset"),
    ("npu_link_host", "npu_link_host", "npu_link_host_asap7_1000_cg", D, "AXI over UCIe, side of the NPU"),
    ("hbf_sbreg_host", "hbf_sbreg_host", "hbf_sbreg_host_asap7_900_cg", D, "registers over the sideband, side of the NPU"),
    ("npu_rd_lane", "npu_rd_lane", "npu_rd_lane_asap7_1000_cg", D, "one of four read lanes with its page buffer of 256 KiB"),
    ("npu_flash_end", "npu_flash_end", "npu_flash_end_asap7_1000_cg", D, "flash end: adapter, link, registers, read lanes"),
    ("npu_hbm_end", "npu_hbm_end", "npu_hbm_end_asap7_1000_cg", D, "end of the wires at the HBM port"),
    ("weight_stage_ctl", "weight_stage_ctl", "weight_stage_ctl_asap7_900_cg_hard", D, "control of the ring in HBM"),
    ("npu_mid_core", "npu_mid_core", "npu_mid_core_asap7_1000_cg", D, "middle of the strip, between its two FP4 tiles"),
    ("npu_disp", "npu_disp", "npu_disp_asap7_1000_cg", D, "dispatcher and the lists of the layers, one per stack"),
    ("npu_edge_a", "npu_edge_a", "npu_edge_a_asap7_1000_cg", D, "memories and wires at the weight edge of tile A"),
    ("npu_edge_b", "npu_edge_b", "npu_edge_b_asap7_1000_cg", D, "memories and wires at the weight edge of tile B"),
    ("npu_act_seg", "npu_act_seg", "npu_act_seg_asap7_1000_cg", D, "activations of eight rows, and a step of the wires along the strip"),
    ("npu_spine", "npu_spine", "npu_spine_asap7_1000_cg", D, "clock and reset from the middle of the strip to every block"),
    ("npu_strip", "npu_strip", "npu_strip_asap7_1000_cg", D, "whole strip of one flash channel, blocks as macros"),
    ("npu_channel", "npu_channel", "npu_channel_asap7_1000_cg", D, "one complete flash channel: npu_strip and npu_flash_end"),
    ("pe_row_fp4", "pe_row_fp4", "pe_row_fp4_asap7_800_cg_hard_v2", E, "one row: a weight times 32 tokens"),
    ("pe_group_fp4", "pe_group_fp4", "pe_group_fp4_asap7_1000_v2", E, "32 rows with their wires"),
    ("mac_tile_fp4_core", "mac_tile_fp4_core", "mac_tile_fp4_core_asap7_1000_ROWS32XA_W12", E, "tile: four lanes of 32 rows"),
    ("swiglu_lane", "swiglu_lane", "swiglu_lane_asap7_900_cg_hard", E, "SwiGLU and conversion, one lane"),
    ("eng_reduce", "eng_reduce", "eng_reduce_asap7_900_cg_hard", E, "sum over the experts of a token"),
    ("router_top4", "router_top4", "router_top4_asap7_900_cg_hard", E, "which four experts a token goes to, with what weight"),
    ("block_topk", "block_topk", "block_topk_asap7_900_cg_hard", E, "best blocks of a query token for the attention"),
    ("norm_rope_unit", "norm_rope_unit", "norm_rope_unit_asap7_1000_cg", E, "norm and position code with its memories"),
    ("hbm_ctrl_ram", "hbm_ctrl_ram", "hbm_ctrl_ram_asap7_1000_cg", E, "HBM4 channel controller with its 96 RAM macros"),
    ("router_unit", "router_unit", "router_unit_asap7_1000_cg_e1", E, "router_top4 and expert_lists with five RAM macros"),
    ("fp8_row_core", "fp8_row_core", "fp8_row_core_asap7_900_cg_hard", F, "one FP8 row"),
    ("attn_group", "attn_group", "attn_group_asap7_1000_cg", F, "eight FP8 rows with their memories"),
    ("attn_head", "attn_head", "attn_head_asap7_1000_cg", F, "sequencer, key/value buffer, dividers of the tile"),
    ("attn_turn", "attn_turn", "attn_turn_asap7_1000_cg_e1", F, "turns the buses from one column to the next"),
    ("attn_trunk", "attn_trunk", "attn_trunk_asap7_1000_cg_v2", F, "clock, reset and results along the upper edge"),
    ("attn_spine", "attn_spine", "attn_spine_asap7_1000_cg", F, "clock and reset for two groups"),
    ("attn_tile", "attn_tile", "attn_tile_asap7_1000_cg", F, "whole FP8 attention tile (128 rows), blocks as macros"),
]
load = lambda p: json.loads(p.read_text()) if p.exists() else {}


def drc_of(log):
    """Violations after each pass of the detailed routing, as far as it got."""
    if not log.exists(): return []
    t = log.read_text(errors="ignore")
    return [int(x) for x in re.findall(r"Completing 100% with (\d+) violations", t)]


def one(key, module, run, group, what):
    o = dict(key=key, module=module, run=run, group=group, what=what, stage="none"); w = R / run
    if not run or not w.exists(): return o
    b = f"asap7/{module}/base"; res, logs = w / "results" / b, w / "logs" / b; j = load(LAY / f"jobs/{run}.json"); c = load(logs / "4_1_cts.json"); p = load(logs / "3_5_place_dp.json"); g = load(logs / "5_1_grt.json"); r = load(logs / "5_2_route.json"); f = load(logs / "6_report.json")
    has = lambda n: (res / n).exists()
    if p or has("3_place.odb") or has("4_1_cts-failed.odb"): o["stage"] = "placed"
    if has("4_cts.odb") or c: o["stage"] = "clock tree"
    if has("4_1_cts-failed.odb") and not has("4_cts.odb"): o["stage"] = "placed"; o["stopped"] = "clock step stopped"
    if has("5_1_grt.odb") or g: o["stage"] = "global routing"
    d = drc_of(logs / "5_2_route.log") or drc_of(logs / "5_2_route.tmp.log")
    if d and not r: o["stage"] = "routing"
    o["passes"] = d
    if r: o["stage"] = "routed"; o["drc"] = r.get("detailedroute__route__drc_errors")
    if f and (w / "signoff_TT.txt").exists(): o["signed"] = True
    n = w / "reports" / b / "congestion.rpt"                                                             # places where the global routing found no room for its wires
    if o["stage"] not in ("routed", "routing") and n.exists():
        x = [[float(v) for v in m] for m in re.findall(r"bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\)", n.read_text())]
        if x: o["crowd"] = x
    s, pre = (g, "globalroute") if g.get("globalroute__timing__setup__ws") is not None else (c, "cts")
    if s.get(f"{pre}__timing__setup__ws") is None: s = {}
    q = lambda n: s.get(f"{pre}__{n}")
    if s:
        o.update(cells=q("design__instance__count__stdcell"), macros=q("design__instance__count__macros"), die_um2=q("design__die__area"), util=q("design__instance__utilization"), setup_ps=q("timing__setup__ws"), setup_n=q("timing__drv__setup_violation_count"),
                 hold_ps=q("timing__hold__ws"), hold_n=q("timing__drv__hold_violation_count"), slew_n=q("timing__drv__max_slew"), cap_n=q("timing__drv__max_cap"), fan_n=q("timing__drv__max_fanout"), mhz=(q("timing__fmax") or 0) / 1e6, after=pre)
    elif p:
        x = lambda n: p.get(f"detailedplace__{n}", p.get(f"detailedplacement__{n}")); o.update(cells=x("design__instance__count__stdcell"), macros=x("design__instance__count__macros"), die_um2=x("design__die__area"), util=x("design__instance__utilization"), setup_ps=x("timing__setup__ws"), slew_n=x("timing__drv__max_slew"), cap_n=x("timing__drv__max_cap"),
                                                                 setup_n=x("timing__drv__setup_violation_count"), mhz=(x("timing__fmax") or 0) / 1e6, after="placement")
    if f: o.update(cells=f.get("finish__design__instance__count__stdcell"), macros=f.get("finish__design__instance__count__macros"), die_um2=f.get("finish__design__die__area"), util=f.get("finish__design__instance__utilization"), mhz=o.get("mhz"))
    for corner in ("TT", "SS", "FF"):
        t = w / f"signoff_{corner}.txt"
        if t.exists():
            for l in t.read_text().splitlines():
                k = l.split()
                if k[:1] == ["SIGNOFF"]: o.setdefault("sign", {})[f"{k[4]}_{corner}"] = float(k[5])
    m = re.search(r"_asap7_(\d+)", run); o["aim_ps"] = int(m[1])
    lef = LAY.parent / "none"; box = load(logs / "2_1_floorplan.json"); o["box"] = j.get("die") or ""
    return o


if __name__ == "__main__":
    judged = {}
    for l in (LAY / "plan/judged.md").read_text().splitlines():
        x = [k.strip() for k in l.split(" | ")]
        if len(x) > 3: judged[x[1]] = x[2]
    quick = {x["run"]: x for x in (lambda b: b if isinstance(b, list) else list(b.values()))(load(LAY / "plan/quick.json").get("blocks", []))}
    late = {}                                                                 # flow/edges.tcl: outputs over 320 ps, where the block's own .sdc sets the load of its neighbour
    for l in (p.read_text().splitlines() if (p := LAY.parent / "results/layout_edges.txt").exists() else []):
        k = [x.strip() for x in l.split("|")]
        if len(k) > 6 and k[2] == "yes" and int(k[5]): late[k[0]] = [int(k[5]), int(k[3])]
    out = []
    for b in BLOCKS:
        o = one(*b)
        if o["run"] in late: o["late_outputs"] = late[o["run"]]
        if judged.get(o["run"]) == "accepted": o["stage"] = "accepted"
        m = re.search(r"set-up (-[\d.]+) ps at TT", judged.get(o["run"], ""))
        if m: o["sign_pins_ps"] = float(m[1])                                  # with 200 ps left for the neighbour at every pin
        m = re.search(r"voltage drop ([\d.]+) mV on both", judged.get(o["run"], ""))
        if m: o["drop_mv"] = float(m[1])
        if o["run"] in quick: o["quick_mhz"], o["mw"] = quick[o["run"]]["mhz"], quick[o["run"]]["mw"]
        out.append(o)
    (HERE / "stages.json").write_text(json.dumps(out, indent=1))
    for o in out:
        s = o.get("sign", {}); n = lambda v, k=0: "-" if v is None else f"{v:,.{k}f}"
        print(f"{o['key']:18s} {o['stage']:14s} {n(o.get('cells')):>8s} mac {n(o.get('macros')):>3s} {n((o.get('die_um2') or 0)/1000,1):>8s} util {n((o.get('util') or 0)*100):>3s} aim {o.get('aim_ps','-')} mhz {n(o.get('mhz')):>6s}/{n(o.get('quick_mhz')):>6s} setup {n(o.get('setup_ps')):>6s} n {n(o.get('setup_n'))} hold {n(o.get('hold_ps'),1):>6s} n {n(o.get('hold_n'))} slew {n(o.get('slew_n'))} cap {n(o.get('cap_n'))} drc {o.get('drc')} {o.get('passes')} {o.get('stopped','')} {'S' if s else ''}")
