// The bridge nodes of two dies and the way between them, for two.cpp. The tiles beside them are models of their own (tb_node.sv); the program is the wire between them.
// Links: the memory plane has [die * 3 + k], k = 0 to 2 for rows 5 to 7, the second plane has [die].
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_two import tb_brg_pkg::*, mesh_pkg::*; #(
    parameter int HOLD = 256, GIVE_UP = 20_000, SB_REPEAT = 4_000, SB_HOLD = 16_000, SB_LIMIT = 32_000,
    localparam int MW = 2116, localparam int SW = 634
) (
    input  wire  [1:0]                clk, rst_n,
    output wire                       m_lo_clk [6], m_lo_v [6], m_lo_cr [6],
    output wire  [MW-1:0]             m_lo_d [6],
    input  wire                       m_li_clk [6], m_li_v [6], m_li_cr [6],
    input  wire  [MW-1:0]             m_li_d [6],
    output wire                       s_lo_clk [2], s_lo_v [2], s_lo_cr [2],
    output wire  [SW-1:0]             s_lo_d [2],
    input  wire                       s_li_clk [2], s_li_v [2], s_li_cr [2],
    input  wire  [SW-1:0]             s_li_d [2],
    output wire  [1:0]                lost_valid, err,
    output wire  [1:0][1:0]           link_up,
    output wire  [1:0][3:0][7:0]      stat,
    input  wire  [7:0]                cfg_lat,
    input  wire  [9:0]                cfg_trdy_pm,
    input  wire  [31:0]               cfg_err, cfg_sb_lose, cfg_sb_err,
    input  wire  [1:0]                do_linkerror, do_retrain,
    output logic [1:0]                active,
    output logic [1:0][31:0]          slips
);
    timeunit 1ps;
    timeprecision 1ps;
    lp_t [1:0][1:0]  lp;                            // [die][0 upper, 1 lower]
    pl_t [1:0][1:0]  pl;
    wire [1:0][1:0]  m_rst_n;
    for (genvar d = 0; d < 2; d++) begin : side
        wire [2:0]         oc, ov, ocr, ic, iv, icr;
        wire [2:0][MW-1:0] od, id;
        for (genvar r = 0; r < 3; r++) begin : row
            assign {m_lo_clk[3*d+r], m_lo_v[3*d+r], m_lo_cr[3*d+r], m_lo_d[3*d+r]} = {oc[r], ov[r], ocr[r], od[r]};
            assign {ic[r], iv[r], icr[r], id[r]} = {m_li_clk[3*d+r], m_li_v[3*d+r], m_li_cr[3*d+r], m_li_d[3*d+r]};
        end
        wire [1:0]         a_v, a_i, a_le, a_sa, a_ca, a_wq, a_cv, a_cc;
        wire [1:0][2047:0] a_d;
        wire [1:0][3:0]    a_st;
        wire [1:0][31:0]   a_cfg;
        for (genvar m = 0; m < 2; m++) begin : mod
            assign lp[d][m] = '{valid: a_v[m], irdy: a_i[m], linkerror: a_le[m], stallack: a_sa[m], clk_ack: a_ca[m], wake_req: a_wq[m], cfg_vld: a_cv[m], cfg_crd: a_cc[m],
                                state_req: a_st[m], cfg: a_cfg[m], data: a_d[m]};
        end
        bridge_node #(.HOLD(HOLD), .GIVE_UP(GIVE_UP), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u (
            .clk(clk[d]), .rst_n(rst_n[d]), .die(1'(d)),
            .mo_clk(oc), .mo_v(ov), .mo_cr(ocr), .mo_d(od), .mi_clk(ic), .mi_v(iv), .mi_cr(icr), .mi_d(id),
            .so_clk(s_lo_clk[d]), .so_v(s_lo_v[d]), .so_cr(s_lo_cr[d]), .so_d(s_lo_d[d]), .si_clk(s_li_clk[d]), .si_v(s_li_v[d]), .si_cr(s_li_cr[d]), .si_d(s_li_d[d]),
            .start('0), .stat(stat[d]), .m_rst_no(m_rst_n[d]),
            .r_lp_valid(a_v), .r_lp_irdy(a_i), .r_lp_data(a_d), .r_lp_state_req(a_st), .r_lp_stallack(a_sa), .r_lp_clk_ack(a_ca), .r_lp_wake_req(a_wq), .r_lp_linkerror(a_le),
            .r_lp_cfg(a_cfg), .r_lp_cfg_vld(a_cv), .r_lp_cfg_crd(a_cc),
            .r_pl_trdy({pl[d][1].trdy, pl[d][0].trdy}), .r_pl_valid({pl[d][1].valid, pl[d][0].valid}), .r_pl_data({pl[d][1].data, pl[d][0].data}), .r_pl_error({pl[d][1].error, pl[d][0].error}),
            .r_pl_state_sts({pl[d][1].state, pl[d][0].state}), .r_pl_stallreq({pl[d][1].stallreq, pl[d][0].stallreq}), .r_pl_inband_pres({pl[d][1].inband, pl[d][0].inband}),
            .r_pl_clk_req({pl[d][1].clk_req, pl[d][0].clk_req}), .r_pl_wake_ack({pl[d][1].wake_ack, pl[d][0].wake_ack}), .r_pl_trainerror({pl[d][1].trainerror, pl[d][0].trainerror}),
            .r_pl_cfg_crd({pl[d][1].cfg_crd, pl[d][0].cfg_crd}), .r_pl_cfg({pl[d][1].cfg, pl[d][0].cfg}), .r_pl_cfg_vld({pl[d][1].cfg_vld, pl[d][0].cfg_vld}),
            .lost_valid(lost_valid[d]), .lost_d(), .link_up(link_up[d]), .err(err[d]));
    end
    brg_way u_way (.clk, .m_rst_n, .lp, .pl, .cfg_lat, .cfg_trdy_pm, .cfg_err, .cfg_sb_lose, .cfg_sb_err, .do_linkerror, .do_retrain, .active, .slips);
endmodule
`default_nettype wire
