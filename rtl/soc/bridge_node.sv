// bridge_node: the bridge as it stands at the east edge of the mesh, column X_BR: the four ends of the mesh (rows TURN_N, Y_MID, TURN_S of the memory plane,
// row Y_MID of the second one), the bridge and the two UCIe adapters with their retry memories. The PHYs stand outside: RDI [0] upper, [1] lower module.
//
//   mesh (y 5, 6, 7) -- mesh_end x 3 --+         +-- ucie_adapter (upper): words out, small packets in
//                                      +- bridge-+
//   mesh, second plane (y 6) -- mesh_end +       +-- ucie_adapter (lower): small packets out, words in
//
// One clock, that of the die. `rst_n` may come from anywhere. `m_rst_no` is the reset of the PHY of each module on this side; the bridge starts the modules itself
// and does so again after every LinkError. The bridge is reset only together with its die: the ports remember which of its places are in use.
`default_nettype none
module bridge_node import mesh_pkg::*, brg_pkg::*; #(
    parameter int X_BR      = 9,
    parameter int Y_MID     = Y_MID_DEF,
    parameter int TURN_N    = TURN_N_DEF,
    parameter int TURN_S    = TURN_S_DEF,
    parameter int FAR_N     = 0,
    parameter int FAR_S     = 12,
    parameter int DEPTH     = 12,               // links of the mesh, as at its nodes
    parameter int OQ        = 4,
    parameter int RING      = 6,
    parameter int RXW_LG    = 6,
    parameter int HOLD      = 256,
    parameter int GIVE_UP   = 1 << 24,
    parameter int SB_REPEAT = 1_000_000,        // times of the adapter: small in simulations
    parameter int SB_HOLD   = 4_000_000,
    parameter int SB_LIMIT  = 8_000_000
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 die,
    // links of the mesh: [0..2] memory plane, rows TURN_N, Y_MID, TURN_S; then the second plane
    output wire  [2:0]          mo_clk, mo_v, mo_cr,
    output wire  [2:0][MW-1:0]  mo_d,
    input  wire  [2:0]          mi_clk, mi_v, mi_cr,
    input  wire  [2:0][MW-1:0]  mi_d,
    output wire                 so_clk, so_v, so_cr,
    output wire  [SW-1:0]       so_d,
    input  wire                 si_clk, si_v, si_cr,
    input  wire  [SW-1:0]       si_d,
    input  wire  [2:0]          start,          // see gray_port
    output wire  [3:0][7:0]     stat,
    // RDI, [0] upper, [1] lower module
    output wire  [1:0]          m_rst_no,
    output wire  [1:0]          r_lp_valid, r_lp_irdy,
    output wire  [1:0][2047:0]  r_lp_data,
    input  wire  [1:0]          r_pl_trdy, r_pl_valid,
    input  wire  [1:0][2047:0]  r_pl_data,
    input  wire  [1:0]          r_pl_error,
    output wire  [1:0][3:0]     r_lp_state_req,
    input  wire  [1:0][3:0]     r_pl_state_sts,
    input  wire  [1:0]          r_pl_stallreq,
    output wire  [1:0]          r_lp_stallack,
    input  wire  [1:0]          r_pl_inband_pres, r_pl_clk_req,
    output wire  [1:0]          r_lp_clk_ack, r_lp_wake_req,
    input  wire  [1:0]          r_pl_wake_ack,
    output wire  [1:0]          r_lp_linkerror,
    input  wire  [1:0]          r_pl_trainerror,
    output wire  [1:0][31:0]    r_lp_cfg,
    output wire  [1:0]          r_lp_cfg_vld,
    input  wire  [1:0]          r_pl_cfg_crd,
    input  wire  [1:0][31:0]    r_pl_cfg,
    input  wire  [1:0]          r_pl_cfg_vld,
    output wire  [1:0]          r_lp_cfg_crd,
    // state
    output wire                 lost_valid,
    output wire  [HDR_MEM:0]    lost_d,
    output wire  [1:0]          link_up,
    output wire                 err
);
    wire  [2:0]           iv, ir, ov, r3;       // sockets of the memory plane; reset of each end in this clock
    wire  [2:0]           orr;
    wire  [2:0][MW-1:0]   id, od;
    wire                  siv, sir, sov, sor, rn;
    wire  [SW-1:0]        sid, sod;
    for (genvar r = 0; r < 3; r++) begin : g_row
        mesh_end #(.PLANE(PLANE_MEM), .W(MW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING)) u_end (
            .clk, .rst_ni(rst_n), .rst_no(r3[r]), .i_valid(iv[r]), .i_ready(ir[r]), .i_d(id[r]), .o_valid(ov[r]), .o_ready(orr[r]), .o_d(od[r]),
            .lo_clk(mo_clk[r]), .lo_v(mo_v[r]), .lo_cr(mo_cr[r]), .lo_d(mo_d[r]), .li_clk(mi_clk[r]), .li_v(mi_v[r]), .li_cr(mi_cr[r]), .li_d(mi_d[r]),
            .start, .stat(stat[r]));
    end
    mesh_end #(.PLANE(PLANE_SEC), .W(SW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING)) u_sec (
        .clk, .rst_ni(rst_n), .rst_no(rn), .i_valid(siv), .i_ready(sir), .i_d(sid), .o_valid(sov), .o_ready(sor), .o_d(sod),
        .lo_clk(so_clk), .lo_v(so_v), .lo_cr(so_cr), .lo_d(so_d), .li_clk(si_clk), .li_v(si_v), .li_cr(si_cr), .li_d(si_d), .start, .stat(stat[3]));

    // FDI, [0] upper, [1] lower module
    wire  [1:0]          f_lv, f_li, f_pt, f_pv, f_pc, f_sr, f_sa, f_ip, f_cq, f_ca, f_wq, f_wa, f_rr, f_rs, f_le;
    wire  [1:0][2047:0]  f_ld, f_pd;
    wire  [1:0][3:0]     f_ls, f_ps;
    bridge #(.X_BR(X_BR), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .FAR_N(FAR_N), .FAR_S(FAR_S), .RXW_LG(RXW_LG), .HOLD(HOLD), .GIVE_UP(GIVE_UP)) u_bridge (
        .clk, .rst_n(rn), .die, .mi_valid(iv), .mi_d(id), .mi_ready(ir), .mo_valid(ov), .mo_d(od), .mo_ready(orr),
        .si_valid(siv), .si_d(sid), .si_ready(sir), .so_valid(sov), .so_d(sod), .so_ready(sor),
        .u_rst_no(m_rst_no[0]), .u_lp_valid(f_lv[0]), .u_lp_irdy(f_li[0]), .u_lp_data(f_ld[0]), .u_pl_trdy(f_pt[0]), .u_pl_valid(f_pv[0]), .u_pl_data(f_pd[0]),
        .u_pl_flit_cancel(f_pc[0]), .u_lp_state_req(f_ls[0]), .u_pl_state_sts(f_ps[0]), .u_pl_stallreq(f_sr[0]), .u_lp_stallack(f_sa[0]), .u_pl_inband_pres(f_ip[0]),
        .u_pl_clk_req(f_cq[0]), .u_lp_clk_ack(f_ca[0]), .u_lp_wake_req(f_wq[0]), .u_pl_wake_ack(f_wa[0]), .u_pl_rx_active_req(f_rr[0]), .u_lp_rx_active_sts(f_rs[0]), .u_lp_linkerror(f_le[0]),
        .l_rst_no(m_rst_no[1]), .l_lp_valid(f_lv[1]), .l_lp_irdy(f_li[1]), .l_lp_data(f_ld[1]), .l_pl_trdy(f_pt[1]), .l_pl_valid(f_pv[1]), .l_pl_data(f_pd[1]),
        .l_pl_flit_cancel(f_pc[1]), .l_lp_state_req(f_ls[1]), .l_pl_state_sts(f_ps[1]), .l_pl_stallreq(f_sr[1]), .l_lp_stallack(f_sa[1]), .l_pl_inband_pres(f_ip[1]),
        .l_pl_clk_req(f_cq[1]), .l_lp_clk_ack(f_ca[1]), .l_lp_wake_req(f_wq[1]), .l_pl_wake_ack(f_wa[1]), .l_pl_rx_active_req(f_rr[1]), .l_lp_rx_active_sts(f_rs[1]), .l_lp_linkerror(f_le[1]),
        .lost_valid, .lost_d, .link_up, .err);
    for (genvar m = 0; m < 2; m++) begin : g_mod
        ucie_adapter_wrap #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_adp (
            .clk, .rst_n(m_rst_no[m]),
            .lp_valid(f_lv[m]), .lp_irdy(f_li[m]), .lp_data(f_ld[m]), .pl_trdy(f_pt[m]), .pl_valid(f_pv[m]), .pl_data(f_pd[m]), .pl_flit_cancel(f_pc[m]), .lp_state_req(f_ls[m]),
            .pl_state_sts(f_ps[m]), .pl_stallreq(f_sr[m]), .lp_stallack(f_sa[m]), .pl_inband_pres(f_ip[m]), .pl_clk_req(f_cq[m]), .lp_clk_ack(f_ca[m]), .lp_wake_req(f_wq[m]),
            .pl_wake_ack(f_wa[m]), .pl_rx_active_req(f_rr[m]), .lp_rx_active_sts(f_rs[m]), .lp_linkerror(f_le[m]),
            .r_lp_valid(r_lp_valid[m]), .r_lp_irdy(r_lp_irdy[m]), .r_lp_data(r_lp_data[m]), .r_pl_trdy(r_pl_trdy[m]), .r_pl_valid(r_pl_valid[m]), .r_pl_data(r_pl_data[m]),
            .r_pl_error(r_pl_error[m]), .r_lp_state_req(r_lp_state_req[m]), .r_pl_state_sts(r_pl_state_sts[m]), .r_pl_stallreq(r_pl_stallreq[m]), .r_lp_stallack(r_lp_stallack[m]),
            .r_pl_inband_pres(r_pl_inband_pres[m]), .r_pl_clk_req(r_pl_clk_req[m]), .r_lp_clk_ack(r_lp_clk_ack[m]), .r_lp_wake_req(r_lp_wake_req[m]), .r_pl_wake_ack(r_pl_wake_ack[m]),
            .r_lp_linkerror(r_lp_linkerror[m]), .r_pl_trainerror(r_pl_trainerror[m]), .r_lp_cfg(r_lp_cfg[m]), .r_lp_cfg_vld(r_lp_cfg_vld[m]), .r_pl_cfg_crd(r_pl_cfg_crd[m]),
            .r_pl_cfg(r_pl_cfg[m]), .r_pl_cfg_vld(r_pl_cfg_vld[m]), .r_lp_cfg_crd(r_lp_cfg_crd[m]),
            .err_cause(), .num_mode(), .n_tx_flits(), .n_rx_flits(), .n_replays(), .n_repeated(), .n_nops(), .n_crc_err(), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());
    end
endmodule
`default_nettype wire
