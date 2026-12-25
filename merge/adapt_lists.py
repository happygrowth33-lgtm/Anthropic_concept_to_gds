#!/usr/bin/env python3
"""Benches of other engineers that name the files of the NPU's reader or of the FP4 tile one by one: the layout has cut these circuits into macros,
so the lists need the new files. Also: only hbf_* of rtl/link belongs to the base die, npu_* is the compute die's end.
Takes each owner's file (store/<md5>) and writes merge/hand. After an owner's change: put the new md5 here and run it again."""
import hashlib, subprocess, sys
from pathlib import Path
M = Path(__file__).resolve().parent; done = []
LANE = '"hbf_rd_lane", "hbf_rd_lane_ctl", "hbf_rd_lane_dp", "npu_ramfifo"'
def keep(p):
    """Puts a file into the store, returns its name there."""
    b = p.read_bytes(); k = hashlib.md5(b).hexdigest()[:12]; (M / "store" / k).write_bytes(b); return k
def make(f, md5, pairs):
    t = (M / "store" / md5).read_text()
    for a, b in pairs:
        assert t.count(a) == 1, (f, t.count(a), a); t = t.replace(a, b)
    p = M / "hand" / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t); p.chmod(0o755 if t.startswith("#!") and f.endswith(".sh") else 0o644); done.append(f)
make("tb/hbf/run.py", "cd77cda6671b", [('return channel + [ROOT / "rtl/hbf_rd_lane.sv", ROOT / "tb/tb_channel.sv"]', f'return channel + [ROOT / f"rtl/{{f}}.sv" for f in ({LANE})] + [ROOT / "tb/tb_channel.sv"]')])
make("tb/link/run.py", "d3b5be9087c6", [
    ('sorted((ROOT / "rtl/link").glob("*.sv"))', 'sorted((ROOT / "rtl/link").glob("hbf_*.sv"))       # npu_* is the compute die\'s end, tested in tb/npu'),
    ('lanes = [ROOT / "rtl/hbf_rd_lane.sv", ROOT / "tb/hbf_ch_model.sv"] if', f'lanes = [ROOT / f"rtl/{{f}}.sv" for f in ({LANE})] + [ROOT / "tb/hbf_ch_model.sv"] if')])
make("tb/ucie/adapter/run.py", "1cc13cb08d2c", [
    ('for f in ("rtl/hbf_rd_lane.sv", "rtl/ram_1r1w.sv", "tb/hbf_ch_model.sv"):', 'for f in ("rtl/hbf_rd_lane.sv", "rtl/hbf_rd_lane_ctl.sv", "rtl/hbf_rd_lane_dp.sv", "rtl/npu_ramfifo.sv", "rtl/ram_1r1w.sv", "tb/hbf_ch_model.sv"):')])
make("tb/hbf_client/run.py", "61ee88897b9e", [
    ('(["pe_row_fp4", "mac_tile_fp4", "weight_stage", "m4_slice"] if slice_ else [])]', '(["pe_row_fp4", "pe_group_fp4", "mac_tile_fp4", "engine/eng_fifo", "weight_stage_ctl", "weight_stage", "m4_slice"] if slice_ else [])]'),
    ('npu += [ROOT / "rtl/hbf_rd_lane.sv"] +', f'npu += [ROOT / f"rtl/{{f}}.sv" for f in ({LANE})] +'),
    ('"hbf_scr", "hbf_rd_lane"]   # translated once each', '"hbf_scr", "hbf_rd_lane_ctl"]   # translated once each'),
    # the complete channel: the parts of the layout as in tb/hbf_top/run.py, and the small decoder of hbf_boot
    ('PART = ["hbf_fifo", "hbf_rr", "hbf_ram_bw", "hbf_scr",', 'PART = ["hbf_fifo", "hbf_rr", "hbf_way", "hbf_tap", "hbf_adm_rt", "hbf_mgt", "hbf_dat", "hbf_ram_bw", "hbf_scr",'),
    ('+ [ROOT / "rtl/hbf_ecc/bch_enc.sv"] +', '+ [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_dec_seq", "bch_enc")] +')])
make("tb/stage/lane.sh", "88bdbe097aa1", [
    ('# hbf_rd_lane alone.  tb/stage/lane.sh <hbf_rd_lane.sv> [+plusargs]        the cases stand in tb_lane.sv\n',
     '# hbf_rd_lane alone.  tb/stage/lane.sh <hbf_rd_lane.sv> [+plusargs]        the cases stand in tb_lane.sv\n#   Next to it stand its parts, hbf_rd_lane_*.sv and npu_ramfifo.sv, if it has been cut into macros.\n'),
    ('file=$1; shift\n', 'file=$1; shift\nparts=$(ls "${file%.sv}"_*.sv "$(dirname "$file")/npu_ramfifo.sv" 2>/dev/null)\n'),
    ('$(cat "$file" tb/stage/tb_lane.sv', '$(cat "$file" $parts tb/stage/tb_lane.sv'), ('$P "$file" rtl/ram_1r1w.sv', '$P "$file" $parts rtl/ram_1r1w.sv')])
make("tb/stage/run.sh", "60a2089e6002", [
    ('#   -f   another version of the circuit; SEEDS', '#   -f   another version of the circuit, with its parts weight_stage_*.sv, npu_ramfifo.sv and engine/eng_fifo.sv beside it if it has been cut into macros; SEEDS'),
    ('src="$file tb/stage/tb_stage.sv"\n', 'd=$(dirname "$file"); src="$(ls "$d/engine/eng_fifo.sv" "$d/npu_ramfifo.sv" "${file%.sv}"_*.sv 2>/dev/null | tr '"'\\n' ' '"') $file tb/stage/tb_stage.sv"\n')])
make("tb/link_stack/run.sh", "89d7fdc1b056", [('ls $root/rtl/link/*.sv; echo $root/rtl/hbf_rd_lane.sv $root/rtl/ram_1r1w.sv', 'ls $root/rtl/link/hbf_*.sv $root/rtl/hbf_rd_lane*.sv; echo $root/rtl/npu_ramfifo.sv $root/rtl/ram_1r1w.sv')])
make("tb/vec/run.py", "47c77bd42847", [('src += [ROOT / "rtl/mac_tile_fp4.sv", ROOT / "rtl/pe_row_fp4.sv"]', 'src += [ROOT / "rtl/pe_group_fp4.sv", ROOT / "rtl/mac_tile_fp4.sv", ROOT / "rtl/pe_row_fp4.sv"]')])
make("tb/npu/run.py", keep(M.parent / "lay/rtl_npu/tb/npu/run.py"), [('sorted((LINK / "rtl/link").glob("*.sv"))', 'sorted((LINK / "rtl/link").glob("hbf_*.sv"))')])
make("tb/hbm/run.py", keep(Path("tb/hbm/run.py")), [
        ('ROOT / "rtl/weight_stage.sv", ROOT / "tb/tb_stage.sv"]', 'ROOT / "rtl/engine/eng_fifo.sv", ROOT / "rtl/npu_ramfifo.sv", ROOT / "rtl/weight_stage_ctl.sv", ROOT / "rtl/weight_stage.sv", ROOT / "tb/tb_stage.sv"]'),
    ('if f.name != "ram_1r1w.sv"]\n', 'if f.name != "ram_1r1w.sv"] + [ROOT / "rtl/engine/eng_fifo.sv"]\n')])
# the bench of the whole client: the slice has new ports; results are named by a running number of the lot, no longer by the slot
make("tb/hbf_client/tb_client.sv", keep(Path("tb/hbf_client/tb_client.sv")), [
    ("    logic               hwv, hwr, hrv, hrr, hdv, tkv, nxv;\n", "    logic               hwv, hwr, hrv, hrr, hdv, tkv, tkr, nxv;\n"),
    ("    logic [XA_W-1:0]    tkx;\n", "    logic [XA_W-1:0]    tkx;\n    logic [PART_LG+1:0] tkg;                            // name of a lot of tokens, a running number; its results bring it back\n    logic [3:0]         x_v;                            // one word per bank of the slice and cycle; the bench writes one in all\n"),
    (".tk_valid(tkv), .tk_slot(tks), .tk_tok(cfg_tok)", ".tk_valid(tkv), .tk_ready(tkr), .tk_slot(tks), .tk_tag(tkg), .tk_tok(cfg_tok)"),
    ("        .x_we, .x_row, .x_addr, .x_data,\n", "        .x_we(x_v), .x_row({4{x_row}}), .x_addr({4{x_addr[XA_W-1:2]}}), .x_data({4{x_data}}),\n"),
    (".y_valid(yv), .y_tag(ytag), .y_grp(ygrp), .y_row(yrow), .y_data(yd), .ev_fatal(evf), .ev_refresh(evr), .ev_tile(evt));\n",
     ".y_room(2'b11), .yg_valid(), .yg_tok(),\n        .y_valid(yv), .y_tag(ytag), .y_grp(ygrp), .y_row(yrow), .y_data(yd), .ev_fatal(evf), .ev_refresh(evr), .ev_part(), .ev_tile(evt));\n"
     "    assign x_v = {3'd0, x_we} << x_addr[1:0];\n"
     "    /* verilator lint_off SYNCASYNCNET */\n    a_tokens: assert property (@(posedge clk) disable iff (!st_n) tkv |-> tkr);     // a slot takes the tokens of its part at once\n    /* verilator lint_on SYNCASYNCNET */\n"),
    ("    bit     slot_k [1 << PART_LG], slot_open [1 << PART_LG];\n", "    bit     slot_k [1 << PART_LG], slot_open [1 << PART_LG];\n    int     lot_l [4 << PART_LG], lot_e [4 << PART_LG], n_lot;      // layer and expert of a lot\n    bit     lot_k [4 << PART_LG];\n"),
    ("            t_now = 0; tkv <= 1'b0;", "            t_now = 0; n_lot = 0; tkv <= 1'b0;"),
    ("automatic int l = slot_l[ytag[t][PART_LG-1:0]], e = slot_e[ytag[t][PART_LG-1:0]];", "automatic int l = lot_l[ytag[t][PART_LG+1:0]], e = lot_e[ytag[t][PART_LG+1:0]];"),
    ("automatic bit k = slot_k[ytag[t][PART_LG-1:0]];", "automatic bit k = lot_k[ytag[t][PART_LG+1:0]];"),
    ("                tks <= PART_LG'(hit);\n", "                tks <= PART_LG'(hit);\n                tkg <= (PART_LG+2)'(n_lot);\n                lot_l[n_lot] = slot_l[hit]; lot_e[n_lot] = slot_e[hit]; lot_k[n_lot] = slot_k[hit];\n                n_lot = (n_lot + 1) % (4 << PART_LG);\n")])
make("tb/hbf_client/hbf_side.sv", keep(Path("tb/hbf_client/hbf_side.sv")), [      # ports of the read path as in tb/hbf/hbf_ch_real.sv
    (".lk_blank(1'b0), .ev_sense(), .ev_block(),\n", ".lk_blank(1'b0),\n"),
    (".ni_valid, .ni_plane, .ni_beat, .ni_data);\n\n    nand_full", ".ni_valid, .ni_plane, .ni_beat, .ni_data, .pins_clk(), .pins_rst_n());\n\n    nand_full"),
    ("        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data);\n    nand_model", "        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .bq_own(1'b0), .bq_sel('0), .bq_data());\n    nand_model")])
sys.exit(subprocess.run([sys.executable, str(M / "merge.py"), "hand", *done, "-w", "the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py)"]).returncode)
