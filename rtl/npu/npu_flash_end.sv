// npu_flash_end: the flash end of a channel strip on the compute die: the adapter of the die-to-die link (the same block as on the base die), the
// end of the link, the registers beside it, and the read lanes with the band below them. The PHY stands at its top edge, npu_strip below.
`default_nettype none
module npu_flash_end #(
    parameter int SB_REPEAT = 1_000_000,        // of the adapter; shorter only in tests
    parameter int SB_HOLD   = 4_000_000,
    parameter int SB_LIMIT  = 8_000_000,
    parameter int REG_LIMIT = 8_000_000         // of hbf_sbreg_host
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // PHY (RDI)
    output logic                r_lp_valid, r_lp_irdy,
    output logic [2047:0]       r_lp_data,
    input  wire                 r_pl_trdy, r_pl_valid,
    input  wire  [2047:0]       r_pl_data,
    input  wire                 r_pl_error,
    output logic [3:0]          r_lp_state_req,
    input  wire  [3:0]          r_pl_state_sts,
    input  wire                 r_pl_stallreq,
    output logic                r_lp_stallack,
    input  wire                 r_pl_inband_pres, r_pl_clk_req,
    output logic                r_lp_clk_ack, r_lp_wake_req,
    input  wire                 r_pl_wake_ack,
    output logic                r_lp_linkerror,
    input  wire                 r_pl_trainerror,
    output logic [31:0]         r_lp_cfg,
    output logic                r_lp_cfg_vld,
    input  wire                 r_pl_cfg_crd,
    input  wire  [31:0]         r_pl_cfg,
    input  wire                 r_pl_cfg_vld,
    output logic                r_lp_cfg_crd,
    output logic                phy_rst_n,          // of its main band; the sideband has rst_n
    // chain of the registers, see npu_link_host
    input  wire                 cs_v_i,
    input  wire  [52:0]         cs_i,
    output logic                ca_v_o,
    output logic [31:0]         ca_o,
    output logic                irq_o,
    output logic                cs_v_o,
    output logic [52:0]         cs_o,
    input  wire                 ca_v_i,
    input  wire  [31:0]         ca_i,
    input  wire                 irq_i,
    // npu_strip, joint [0]
    output logic [3:0]          l_v,
    output logic [3:0][511:0]   l_d,
    output logic [135:0]        um,             // {answers for copies 8, places for orders given back 4}; the rest is free
    input  wire  [39:0]         lc,             // {word taken, order valid, first page, pages of a lane}
    input  wire  [2:0]          cu_k,           // copies: what goes to the flash, see npu_rd_core
    input  wire  [127:0]        cu_d
);
    // FDI
    logic          lp_valid, lp_irdy, lp_stallack, lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_linkerror;
    logic          pl_valid, pl_flit_cancel, pl_trdy, pl_stallreq, pl_inband_pres, pl_clk_req, pl_wake_ack, pl_rx_active_req;
    logic [3:0]    lp_state_req, pl_state_sts;
    logic [2047:0] lp_data, pl_data;
    logic          adp_rst_n, link_rst_n, adp_on, xs_v, xa_v, x_irq, link_ready, link_down, link_error;
    logic [47:0]   xs;
    logic [31:0]   xa, a_lp_cfg, a_pl_cfg;
    logic          a_lp_cfg_vld, a_pl_cfg_crd, a_pl_cfg_vld, a_lp_cfg_crd, num_mode;
    logic [2:0]    err_cause;
    logic [9:0][31:0] n;
`ifdef HARD_MACROS
    ucie_adapter_wrap u_adapter (
`else
    ucie_adapter_wrap #(.CNT_W(32), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_adapter (
`endif
        .clk, .rst_n(adp_rst_n), .lp_valid, .lp_irdy, .lp_data, .pl_trdy, .pl_valid, .pl_data, .pl_flit_cancel, .lp_state_req, .pl_state_sts, .pl_stallreq,
        .lp_stallack, .pl_inband_pres, .pl_clk_req, .lp_clk_ack, .lp_wake_req, .pl_wake_ack, .pl_rx_active_req, .lp_rx_active_sts, .lp_linkerror,
        .r_lp_valid, .r_lp_irdy, .r_lp_data, .r_pl_trdy, .r_pl_valid, .r_pl_data, .r_pl_error, .r_lp_state_req, .r_pl_state_sts, .r_pl_stallreq, .r_lp_stallack,
        .r_pl_inband_pres, .r_pl_clk_req, .r_lp_clk_ack, .r_lp_wake_req, .r_pl_wake_ack, .r_lp_linkerror, .r_pl_trainerror,
        .r_lp_cfg(a_lp_cfg), .r_lp_cfg_vld(a_lp_cfg_vld), .r_pl_cfg_crd(a_pl_cfg_crd), .r_pl_cfg(a_pl_cfg), .r_pl_cfg_vld(a_pl_cfg_vld), .r_lp_cfg_crd(a_lp_cfg_crd),
        .err_cause, .num_mode, .n_tx_flits(n[0]), .n_rx_flits(n[1]), .n_replays(n[2]), .n_repeated(n[3]), .n_nops(n[4]),
        .n_crc_err(n[5]), .n_seq_err(n[6]), .n_idle(n[7]), .n_retrains(n[8]), .n_sb_err(n[9]));
    npu_link_csr #(.LIMIT(REG_LIMIT)) u_csr (.*);

    logic [3:0]        ar_valid, ar_ready, r_valid, b_valid, wr_v;
    logic [3:0][13:0]  ar_id, r_id, b_id;
    logic [3:0][35:0]  ar_addr;
    logic [3:0][7:0]   ar_len;
    logic [3:0][8:0]   ar_user, r_user, b_user;
    logic [3:0][511:0] r_data;
    logic [3:0][2:0]   b_resp;
    logic [3:0][128:0] wr;
    logic [3:0]        wr_a, wr_free_a, wr_free_w;
    logic [3:0][127:0] wr_d;
    logic [3:0][25:0]  wb;
    logic [3:0][1:0]   wr_free;
    logic [3:0]        ev_v;
    logic [3:0][26:0]  ev;
    logic [3:0]        lb;
    logic [7:0]        cs;
    assign um = 136'({cs, lb});
    always_comb
        for (int p = 0; p < 4; p++) begin
            {wr_a[p], wr_d[p]} = wr[p];
            wb[p]              = {b_id[p], b_resp[p], b_user[p]};
            wr_free[p]         = {wr_free_w[p], wr_free_a[p]};
        end
    npu_link_host u_link (.r_resp(), .r_last(), .*);
    npu_rd_core   u_rd   (.wb_v(b_valid), .*);
endmodule
`default_nettype wire
