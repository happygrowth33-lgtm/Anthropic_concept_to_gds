#!/usr/bin/env python3
"""Finished netlist beside its RTL: gl_pair.py <block> <run> <folder>

Writes into <folder>: <block>.sv, a module with the name and the ports of the RTL that holds both, the RTL (<block>_rtl) and the netlist
(<block>_gl), on the same inputs. What leaves it is the netlist's; every output is compared with the RTL in every cycle, data only
when their valid is high (VALID). <block>_cells_gl.sv: the memories and clock gates that the netlist uses. A bench then takes this folder in place of rtl/hbf.
"""
import gzip, re, sys
from pathlib import Path

S = Path(__file__).resolve().parents[2]; RTL = S / "lay/rtl_write"
# output -> its valid; "" = compared always, None = never: not defined at that time. Names that end in _q or _ok are made by HELP
VALID = {
    "hbf_dat": {"fw_tag|fw_pair|fw_there|fw_data": "fw_valid", "ed_fail|ed_plane": "ed_valid", "mp_block|mp_page": "mp_valid[c]", "ev_block|ev_phys": "ev_valid[c]",
                "we_event": "we_valid", "nc_op|nc_lvl|nc_plane|nc_row": "nc_valid[c]", "nd_plane|nd_beat|nd_free": "nd_valid[c]",
                "ni_plane|ni_beat": "ni_valid[c]", "ni_data": "|ni_valid", "dc_fd": "dc_v[2]", "dc_rp": "dc_v[3]", "bu_d": "bu_v", "bu_idle|bu_data|bu_fail|bu_rdy": None,
                "bq_sel": None, "st_pages|st_erases": "", "ck_th_o": None},
    "hbf_wr_ctl": {"b_id|b_resp|b_user": "b_valid[c]", "inv_page|inv_block": "inv_valid", "wb_op|wb_block|wb_page": "wb_valid", "pw_hit|pw_part": "pw_q",
                   "cd_data|cd_bt": "cd_v[0]", "cd_fq": "cd_v[1]", "cd_go": "cd_v[2]", "cd_rel": "cd_v[3]"},
    "hbf_wr_dir": {"vd_port|vd_ref|vd_x|vd_len": "vd_valid", "ivo_page": "ivo_valid", "pw_hit|pw_part": "pw_q", "fq_unit|fq_tag": "fq_valid",
                   "al_port|al_id|al_ref|al_code|al_unit|al_first|al_prev": "al_valid", "wb_op|wb_block|wb_page": "wb_valid",
                   "go_unit|go_page|go_phys|go_erase": "go_valid", "rel_plane": "rel_valid", "cl_waddr|cl_wdata": "cl_we", "cl_raddr": "cl_re",
                   "tm_waddr|tm_wdata": "tm_we", "tm_raddr": "tm_re", "ar_waddr|ar_wmask|ar_wdata": "ar_we", "un_code": None},
    "hbf_blk": {"lk_retired|lk_over|lk_blank": "lk_q", "mr_phys": "mp_q[c]", "wa_status|wa_info|wa_phys|wa_erase|wa_next": "wa_valid", "er_plane|er_phys": "er_valid",
                "ib_block": "ib_valid", "ad_dop|ad_status": "ad_done", "ad_left": "ad_busy", "bm_data": "bm_ack", "bq_map|bq_phy": "bq_ack", "tb_rdata": "tb_rvalid",
                "lv_event": "lv_valid", "st_pec_sum|st_pec_max|st_avg|st_retired|st_bad|st_spare_min": "st_ok"},
}
HELP = {
    "hbf_wr_ctl": "    logic pw_q;\n    always_ff @(posedge clk) pw_q <= pw_valid;\n",
    "hbf_blk": """    logic lk_q, st_ok;
    logic [1:0] mp_1, mp_q;
    always_ff @(posedge clk) {lk_q, mp_1, mp_q} <= {lk_valid, mp_valid, mp_1};
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) st_ok <= 1'b0; else if (r_walk_done) st_ok <= 1'b1;
""",
}
HELP["hbf_wr_dir"] = HELP["hbf_wr_ctl"]
HELP["hbf_wr_ctl"] = "    logic [2:0] pw_p;\n    logic pw_q;\n    always_ff @(posedge clk) {pw_q, pw_p} <= {pw_p, pw_valid};     // answer after 4 cycles\n"


def main():
    block, run, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
    text = (RTL / f"rtl/hbf/{block}.sv").read_text()
    a = text.index(f"module {block}\n"); b = text.index("\n);\n", a) + 4
    head = text[a:b]
    ports = re.findall(r"^\s+(input|output)\s+(?:wire|logic)?\s*(.*?)\s*(\w+)\s*(?:=[^,/]*)?,?\s*(?://.*)?$", head, re.M)
    outs = [(p[1], p[2]) for p in ports if p[0] == "output"]
    params = re.findall(r"parameter \w+ (\w+)", head)
    rule = {k: v for ks, v in VALID[block].items() for k in ks.split("|")}
    lines, pre = [], lambda e: re.sub(r"\b([a-z]\w*)", lambda m: m[1] if m[1].endswith(("_q", "_ok")) else "r_" + m[1], e)
    for dims, n in outs:
        v = rule.get(n, "")
        if v is None: continue
        if v.endswith("[c]"):                    # one valid for each part of the array
            lines += [f"        if ({pre(v[:-3])}[{c}] && n_{n}[{c}] !== r_{n}[{c}]) bad(\"{n}[{c}]\");" for c in range(4 if n.startswith("b_") else 2)]
        else:
            lines.append(f"        if ({pre(v) or 1} && n_{n} !== r_{n}) bad(\"{n}\");")
    typ = lambda d: d if re.match(r"[a-z]\w*_t\b", d) else f"logic {d}"
    s = "// made by gl_pair.py: the RTL and the finished netlist side by side\n`default_nettype none\n" + head
    s += "".join(f"    {typ(d)} r_{n}, n_{n};\n    assign {n} = n_{n};\n" for d, n in outs)
    s += f"    {block}_rtl #({', '.join(f'.{p}({p})' for p in params)}) u_rtl (.*{''.join(f', .{n}(r_{n})' for _, n in outs)});\n"
    # registers behind a clock gate see a reset only as an edge: the first one of a simulation, low from the start, gets its edge here. It ends
    # half a cycle later than for the RTL, before the next rising edge of the clock
    s += "    /* verilator lint_off PROCASSINIT */\n    logic rst_g = 1'b1;\n    always_ff @(negedge clk) rst_g <= rst_n;\n"
    s += f"    {block}_gl u_gl (.*, .rst_n(rst_g){''.join(f', .{n}(n_{n})' for _, n in outs)});\n"
    s += HELP.get(block, "")
    s += """    int unsigned n_bad = 0, n_seen = 0;
    int unsigned of [string];
    function automatic void bad(input string what);
        n_bad++;
        of[what]++;
        if (of[what] <= 3) $display("NETLIST DIFFERS at %0t: %s", $time, what);
    endfunction
    logic up_q = 1'b0;
    always_ff @(negedge clk) begin
        up_q <= rst_n;
        if (rst_n && up_q) begin
            n_seen++;
""" + "\n".join("    " + l for l in lines) + """
        end
    end
    final begin
        foreach (of[w]) $display("NETLIST %s: %0d differences", w, of[w]);
        $display("NETLIST %0d cycles compared, %0d differences", n_seen, n_bad);
    end
endmodule
`default_nettype wire
"""
    body = re.sub(rf"\bmodule {block}\b", f"module {block}_rtl", text)
    (out / f"{block}.sv").write_text(body + "\n" + s)
    gl = gzip.open(S / f"lay/runs/{run}/gates/{block}_gl.v.gz", "rt").read()
    (out / f"{block}_gl.v").write_text("/* verilator lint_off WIDTH */\n/* verilator lint_off PINMISSING */\n" + gl)
    used = set(re.findall(r"\b(ram2p_\w+)\b", gl)); rams = (S / "lay/write/rams/rams.sv").read_text(); m = "// the memories of the netlist, contents undefined at the start\n"
    for r in sorted(used):
        h = re.search(rf"\(\* blackbox \*\) (module {r} \(.*?\);)\s*endmodule", rams, re.S)[1]
        words, bits = map(int, re.match(r"ram2p_(\d+)x(\d+)", r).groups()); aw = (words - 1).bit_length()
        core = "hbf_ram_bw" if "wmask" in h else "ram_1r1w"
        m += f"{h}\n    {core} #(.AW({aw}), .DW({bits})) u (.*);\nendmodule\n"
    for g in sorted(set(re.findall(r"\b(ICGx\w+)\b", gl))):
        m += f"module {g} (input wire CLK, input wire ENA, input wire SE, output wire GCLK);\n    logic q;\n    always_latch if (!CLK) q = ENA | SE;\n    assign GCLK = CLK & q;\nendmodule\n"
    (out / f"{block}_cells_gl.sv").write_text(m)
    print(block, len(outs), "outputs,", len(used), "kinds of memories:", *sorted(used))


main()
