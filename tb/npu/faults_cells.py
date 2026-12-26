"""Faults for python tb/npu/run.py faults: every place is switched on by +fault=<number>, all of them stand in one build. Nothing under rtl/ is changed, run.py builds
from copies. The bench gets one more switch, +retry_host=<0 or 1>, because hbf_ch_real.sv ties this setting of the base die to 1.

Found by a second engineer on 26 December 2026, when the first test program of this bench had turned out to be one that cannot fail."""

DECLARE = """
    int  flt;                                   // PLANTED: +fault=<n>
    logic f_npu;                                // this copy stands on the compute die
    initial begin
        automatic string at = $sformatf("%m");
        flt = 0; f_npu = 1'b0;
        void'($value$plusargs("fault=%d", flt));
        for (int i = 0; i + 5 <= at.len(); i++) if (at.substr(i, i + 4) == "u_dut") f_npu = 1'b1;
    end
"""
# file: the text in front of which the switch is declared
FIRST = {"rtl/hbf_rd_lane_ctl.sv": "    localparam int NSLOT = 1 << SLOT_LG;\n",
         "rtl/link/npu_host_give.sv": "    localparam logic [2:0] CR = code(10'(RX_R)); ",
         "rtl/ucie/ucie_adapter_rx.sv": "    localparam int PEND_W = $clog2(ACK_FLITS + 1);\n",
         "rtl/ucie/ucie_adapter_tx.sv": "    localparam int CNT_W  = 8;\n",
         "rtl/link/hbf_link_tx.sv": "    localparam int         M        = 14; ",
         "rtl/hbf_ecc/bch_dec.sv": "    logic [K-1:0] rt;  ",
         "rtl/hbf/hbf_rd_sense.sv": "    localparam int ROW_W = PAGE_W - PL_LG;\n",
         "rtl/hbf/hbf_rd_fill.sv": "    localparam int ROW_W = PAGE_W - PL_LG;\n",
         "rtl/npu/npu_rd_core.sv": "    for (genvar p = 0; p < 4; p++) begin : lane\n",
         "tb/npu/tb_flash_end.sv": "    npu_flash_end #("}
# what is wrong, the tests that have to notice it, file, the good text, the text with the fault
FAULTS = [
    ("read lane of the compute die: a page that needs a second repeat is taken after the first", "moved_levels", "rtl/hbf_rd_lane_ctl.sv",
     "cp_retry <= any_retry && !any_fatal && !any_later;", "cp_retry <= any_retry && !any_fatal && !any_later && !(flt == 1 && retry_cnt[rs] == 3'd1);"),
    ("end of the link of the compute die: the place of one word in 500 is never given back", "full_speed", "rtl/link/npu_host_give.sv",
     "left_r[q] + (r_free[q] ? 10'd14 : 10'd0)", "left_r[q] + (r_free[q] && !(flt == 2 && f_n[q] == 499) ? 10'd14 : 10'd0)"),
    ("adapter of the compute die: the check sum of the upper half is not looked at", "damaged_packets", "rtl/ucie/ucie_adapter_rx.sv",
     "assign rem1   = crc_body(pl_data[HALF_W +: BODY_W]) ^ pl_data[HALF_W + BODY_W +: CRC_W];",
     "assign rem1   = flt == 3 && f_npu ? rem0 : crc_body(pl_data[HALF_W +: BODY_W]) ^ pl_data[HALF_W + BODY_W +: CRC_W];"),
    ("adapter of the base die: a repeat of more than three packets begins one packet too late", "damaged_packets", "rtl/ucie/ucie_adapter_tx.sv",
     "rd_ptr <= wr_ptr - RETRY_LG'(cnt);", "rd_ptr <= wr_ptr - RETRY_LG'(cnt) + RETRY_LG'(flt == 4 && !f_npu && cnt > 3);"),
    ("sender of the base die: the twelfth piece that runs over into the next packet is lost", "full_speed", "rtl/link/hbf_link_tx.sv",
     "else if (step) rest <= g[59:48];", "else if (step) rest <= flt == 5 ? {40'd0, g[58:48]} : g[59:48];"),
    ("decoder: of five wrong cells one is left as it is", "wrong_cells", "rtl/hbf_ecc/bch_dec.sv",
     "o_data <= d[8] && !er[8] ? data8 ^ rt : data8;", "o_data <= d[8] && !er[8] ? data8 ^ (flt == 6 && len == 4'd5 ? rt & (rt - 1'b1) : rt) : data8;"),
    ("senses: the third read level is never used, the second one comes twice", "moved_levels", "rtl/hbf/hbf_rd_sense.sv",
     "nc_lvl[c]   <= sn_lvl[sn_g];", "nc_lvl[c]   <= flt == 7 && sn_lvl[sn_g] == 3'd3 ? 3'd2 : sn_lvl[sn_g];"),
    ("senses: the top bit of the page address is not looked at", "upper_addresses", "rtl/hbf/hbf_rd_sense.sv",
     "nc_row[c]   <= sn_row[sn_g];", "nc_row[c]   <= flt == 8 ? {1'b0, sn_row[sn_g][ROW_W-2:0]} : sn_row[sn_g];"),
    ("read path: a request only in every second cycle, half the rate", "full_speed", "rtl/hbf/hbf_rd_fill.sv",
     "hole   <= &cp_age;", "hole   <= &cp_age || (flt == 9 && !hole);"),
    ("compute die: the answers of lanes 1 and 2 are exchanged", "full_speed", "rtl/npu/npu_rd_core.sv",
     ".r_valid(r_valid[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_user(r_user[p]),", ".r_valid(r_valid[f_p]), .r_id(r_id[f_p]), .r_data(r_data[f_p]), .r_user(r_user[f_p]),"),
    ("bench: one bit of one word is expected wrongly", "full_speed", "tb/npu/tb_flash_end.sv", None, None),
    ("bench: one bit of one word is changed on its way", "full_speed", "tb/npu/tb_flash_end.sv",
     "bad <= l_d[p] != pattern({pg, 2'(p)}, bt);",
     "bad <= (l_d[p] ^ (512'(flt == 12 && p == 1 && pg == 22'd500 && bt == 6'd63) << 511)) != (pattern({pg, 2'(p)}, bt) ^ (512'(flt == 11 && p == 2 && pg == 22'd77 && bt == 6'd9) << 300));"),
]
MORE = {"rtl/link/npu_host_give.sv": "    int f_n [4];\n    always_ff @(posedge clk) for (int q = 0; q < 4; q++) f_n[q] <= none ? 0 : r_free[q] ? (f_n[q] == 499 ? 0 : f_n[q] + 1) : f_n[q];\n"}
INSIDE = {"rtl/npu/npu_rd_core.sv": "        wire [1:0] f_p = flt == 10 && (p == 1 || p == 2) ? 2'(3 - p) : 2'(p);\n"}     # behind the anchor
MODE = {"tb/hbf/hbf_ch_real.sv": [
    ("    hbf_rd_core #(.PL_LG(BANK_LG), .SCR(0)) u_core (",
     "    logic rh;\n    initial begin rh = 1'b1; void'($value$plusargs(\"retry_host=%b\", rh)); end\n    hbf_rd_core #(.PL_LG(BANK_LG), .SCR(0)) u_core ("),
    (".cfg_retry_host(1'b1)", ".cfg_retry_host(rh)")]}


def copies(src, root, there, plant):
    """The list of sources with changed copies (in the folder `there`) in the place of the files that have a switch."""
    edits = {f: list(e) for f, e in MODE.items()}
    for file, at in FIRST.items() if plant else ():
        edits.setdefault(file, []).append((at, DECLARE + MORE.get(file, "") + at + INSIDE.get(file, "")))
    for _, _, file, good, bad in FAULTS if plant else ():
        if good: edits[file].append((good, bad))
    out = []
    for f in src:
        name = str(f.relative_to(root)) if f.is_relative_to(root) else ""
        if name in edits:
            text = f.read_text()
            for old, new in edits.pop(name):
                assert text.count(old) == 1, f"{name}: found {text.count(old)} times: {old}"
                text = text.replace(old, new)
            f = there / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        out.append(f)
    assert not edits, f"not among the sources: {list(edits)}"
    return out
