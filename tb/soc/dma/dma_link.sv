// dma_link: both ends of the link between the dies, in the place of npu_rd_core and npu_host_wr: npu_flash_end as it stands in npu_channel, the model of the two
// PHYs, and of the base die its adapter, hbf_base_die_fdi and hbf_link_dev, put together as in tb/npu/tb_flash_end.sv. Behind them the same AXI ports.
`default_nettype none
module dma_link (
    input  wire               clk,
    input  wire               rst_n,            // of the strip at its flash end
    input  wire  [31:0]       cfg_err,          // chance per 2**32 of a damaged flit
    output logic              up,
    // the strip
    output logic [3:0]        l_v,
    output logic [3:0][511:0] l_d,
    output logic [135:0]      um,
    input  wire  [39:0]       lc,
    input  wire  [2:0]        cu_k,
    input  wire  [127:0]      cu_d,
    output logic [3:0]        lost_v,
    output logic [3:0][25:0]  lost_d,
    // the channel of the base die
    output logic [3:0]        ar_valid,
    input  wire  [3:0]        ar_ready,
    output logic [3:0][13:0]  ar_id,
    output logic [3:0][35:0]  ar_addr,
    output logic [3:0][7:0]   ar_len,
    output logic [3:0][8:0]   ar_user,
    input  wire  [3:0]        r_valid,
    output logic [3:0]        r_ready,
    input  wire  [3:0][13:0]  r_id,
    input  wire  [3:0][511:0] r_data,
    input  wire  [3:0][8:0]   r_user,
    output logic [3:0]        aw_valid,
    input  wire  [3:0]        aw_ready,
    output logic [3:0][66:0]  aw,
    output logic [3:0]        w_valid,
    input  wire  [3:0]        w_ready,
    output logic [3:0][511:0] w,
    input  wire  [3:0]        b_valid,          // nobody waits with an answer, so they queue here
    input  wire  [3:0][25:0]  b
);
    localparam int REP = 4_000, HOLD = 16_000, LIM = 32_000;            // sideband of the adapters, shortened as in all benches
    // resets of the base die in the order of hbf_rst
    logic          d_rst_n = 1'b0, d_on = 1'b0, d_up, h_up;
    initial begin
        repeat (20) @(posedge clk);
        @(negedge clk) d_rst_n = 1'b1;
        repeat (64) @(posedge clk);
        @(negedge clk) d_on = 1'b1;
    end
    // --- RDI, side 0 is the compute die
    logic [1:0]          lpv, lpi, plt, plv, ple, plsr, lpsa, plib, plcr, lpca, lpwr, plwa, lple, plte, sv, scr, tv, tcr;
    logic [1:0][2047:0]  lpd, pld;
    logic [1:0][3:0]     lpst, plst;
    logic [1:0][31:0]    sd, td;
    logic                phy_rst_n;
    npu_flash_end #(.SB_REPEAT(REP), .SB_HOLD(HOLD), .SB_LIMIT(LIM), .REG_LIMIT(60_000)) u_flash (.clk, .rst_n,
        .r_lp_valid(lpv[0]), .r_lp_irdy(lpi[0]), .r_lp_data(lpd[0]), .r_pl_trdy(plt[0]), .r_pl_valid(plv[0]), .r_pl_data(pld[0]), .r_pl_error(ple[0]),
        .r_lp_state_req(lpst[0]), .r_pl_state_sts(plst[0]), .r_pl_stallreq(plsr[0]), .r_lp_stallack(lpsa[0]), .r_pl_inband_pres(plib[0]), .r_pl_clk_req(plcr[0]),
        .r_lp_clk_ack(lpca[0]), .r_lp_wake_req(lpwr[0]), .r_pl_wake_ack(plwa[0]), .r_lp_linkerror(lple[0]), .r_pl_trainerror(plte[0]),
        .r_lp_cfg(sd[0]), .r_lp_cfg_vld(sv[0]), .r_pl_cfg_crd(tcr[0]), .r_pl_cfg(td[0]), .r_pl_cfg_vld(tv[0]), .r_lp_cfg_crd(scr[0]), .phy_rst_n,
        .cs_v_i(1'b0), .cs_i('0), .ca_v_o(), .ca_o(), .irq_o(), .cs_v_o(), .cs_o(), .ca_v_i(1'b0), .ca_i('0), .irq_i(1'b0), .l_v, .l_d, .um, .lc, .cu_k, .cu_d);
    assign h_up = u_flash.link_ready;
    assign up   = h_up && d_up;
    always_comb for (int p = 0; p < 4; p++) {lost_v[p], lost_d[p]} = {u_flash.ev_v[p] && u_flash.ev[p][26], u_flash.ev[p][25:0]};
    phy_model u_phy (.clk, .sb_rst_n({d_rst_n, rst_n}), .mb_rst_n({d_rst_n, phy_rst_n}),
        .cfg_lat(8'd11), .cfg_trdy_pm('0), .cfg_err, .cfg_sb_lat(16'd100), .cfg_sb_lose('0), .cfg_sb_err('0), .cfg_drop_irq(1'b0), .do_retrain(1'b0),
        .do_linkerror(1'b0), .inj_go(1'b0), .inj_d('0), .inj_n('0), .log_n(), .log_i('0), .log_q(), .n_sb(), .n_flits(), .active(), .state(),
        .lp_valid(lpv), .lp_irdy(lpi), .lp_data(lpd), .pl_trdy(plt), .pl_valid(plv), .pl_data(pld), .pl_error(ple), .lp_state_req(lpst), .pl_state_sts(plst),
        .pl_inband_pres(plib), .lp_linkerror(lple), .pl_trainerror(plte), .pl_stallreq(plsr), .lp_stallack(lpsa), .pl_clk_req(plcr), .lp_clk_ack(lpca),
        .lp_wake_req(lpwr), .pl_wake_ack(plwa), .lp_cfg(sd), .lp_cfg_vld(sv), .pl_cfg_crd(tcr), .pl_cfg(td), .pl_cfg_vld(tv), .lp_cfg_crd(scr));

    // ------------------------------------------------------------ the base die's end
    logic          a_v, a_i, a_sa, a_wr, a_ca, a_rs, a_le, b_v, b_c, b_t, b_s, b_ib, b_cr, b_wa, b_ra, k_v, k_c, k_t, k_s, k_ib, k_cr, k_wa, k_ra;
    logic [3:0]    a_st, b_st, k_st;
    logic [2047:0] a_d, b_d;
    ucie_adapter_wrap #(.CNT_W(32), .SB_REPEAT(REP), .SB_HOLD(HOLD), .SB_LIMIT(LIM)) u_adp (.clk, .rst_n(d_rst_n),
        .lp_valid(a_v), .lp_irdy(a_i), .lp_data(a_d), .pl_trdy(b_t), .pl_valid(b_v), .pl_data(b_d), .pl_flit_cancel(b_c), .lp_state_req(a_st), .pl_state_sts(b_st),
        .pl_stallreq(b_s), .lp_stallack(a_sa), .pl_inband_pres(b_ib), .pl_clk_req(b_cr), .lp_clk_ack(a_ca), .lp_wake_req(a_wr), .pl_wake_ack(b_wa),
        .pl_rx_active_req(b_ra), .lp_rx_active_sts(a_rs), .lp_linkerror(a_le),
        .r_lp_valid(lpv[1]), .r_lp_irdy(lpi[1]), .r_lp_data(lpd[1]), .r_pl_trdy(plt[1]), .r_pl_valid(plv[1]), .r_pl_data(pld[1]), .r_pl_error(ple[1]),
        .r_lp_state_req(lpst[1]), .r_pl_state_sts(plst[1]), .r_pl_stallreq(plsr[1]), .r_lp_stallack(lpsa[1]), .r_pl_inband_pres(plib[1]), .r_pl_clk_req(plcr[1]),
        .r_lp_clk_ack(lpca[1]), .r_lp_wake_req(lpwr[1]), .r_pl_wake_ack(plwa[1]), .r_lp_linkerror(lple[1]), .r_pl_trainerror(plte[1]),
        .r_lp_cfg(sd[1]), .r_lp_cfg_vld(sv[1]), .r_pl_cfg_crd(tcr[1]), .r_pl_cfg(td[1]), .r_pl_cfg_vld(tv[1]), .r_lp_cfg_crd(scr[1]),
        .err_cause(), .num_mode(), .n_tx_flits(), .n_rx_flits(), .n_replays(), .n_repeated(), .n_nops(), .n_crc_err(), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());
    hbf_base_die_fdi u_keep (.clk, .rst_n(d_rst_n), .adp_on(d_on),
        .a_pl_state_sts(b_st), .a_pl_inband_pres(b_ib), .a_pl_clk_req(b_cr), .a_pl_wake_ack(b_wa), .a_pl_rx_active_req(b_ra), .a_pl_stallreq(b_s), .a_pl_trdy(b_t),
        .a_pl_valid(b_v), .a_pl_flit_cancel(b_c), .pl_state_sts(k_st), .pl_inband_pres(k_ib), .pl_clk_req(k_cr), .pl_wake_ack(k_wa), .pl_rx_active_req(k_ra),
        .pl_stallreq(k_s), .pl_trdy(k_t), .pl_valid(k_v), .pl_flit_cancel(k_c), .lp_stallack(a_sa), .lp_wake_req(a_wr), .lp_clk_ack(a_ca), .lp_rx_active_sts(a_rs));
    logic [3:0]        r_last, bv, br;
    logic [3:0][13:0]  aw_id, b_id;
    logic [3:0][35:0]  aw_addr;
    logic [3:0][7:0]   aw_len;
    logic [3:0][8:0]   aw_user, b_user;
    logic [3:0][2:0]   b_resp;
    hbf_link_dev #(.RX_AR(44), .RX_AW(44), .RX_W(168), .RD_MO(64), .WR_MO(128)) u_dev (   // as in hbf_base_die_ch
        .clk, .rst_n(d_rst_n),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp('0), .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data(w), .w_last(), .b_valid(bv), .b_ready(br), .b_id, .b_resp, .b_user,
        .pl_valid(k_v), .pl_data(b_d), .pl_flit_cancel(k_c), .pl_trdy(k_t), .pl_stallreq(k_s), .pl_state_sts(k_st), .pl_inband_pres(k_ib), .pl_clk_req(k_cr), .pl_wake_ack(k_wa), .pl_rx_active_req(k_ra),
        .lp_valid(a_v), .lp_irdy(a_i), .lp_data(a_d), .lp_stallack(a_sa), .lp_state_req(a_st), .lp_wake_req(a_wr), .lp_clk_ack(a_ca), .lp_rx_active_sts(a_rs), .lp_linkerror(a_le),
        .link_ready(d_up), .link_down(), .link_error(), .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
    for (genvar p = 0; p < 4; p++) begin : port
        logic [5:0]  cnt [16384];                                       // beats of a read that have gone; pages always come as a whole
        logic [25:0] bq [$];
        assign aw[p]     = {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]};
        assign r_last[p] = cnt[r_id[p]] == 6'd63;
        initial begin
            for (int i = 0; i < 16384; i++) cnt[i] = '0;
            bv[p] = 1'b0; {b_id[p], b_resp[p], b_user[p]} = '0;
        end
        always @(posedge clk) begin
            if (r_valid[p] && r_ready[p]) cnt[r_id[p]] <= cnt[r_id[p]] + 1'b1;
            if (b_valid[p]) bq.push_back(b[p]);
            if (!bv[p] || br[p]) begin
                bv[p] <= bq.size() != 0;
                if (bq.size() != 0) {b_id[p], b_resp[p], b_user[p]} <= bq.pop_front();
            end
        end
    end
endmodule
`default_nettype wire
