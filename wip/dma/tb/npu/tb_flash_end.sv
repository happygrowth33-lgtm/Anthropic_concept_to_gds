// tb_flash_end: npu_flash_end between the PHY and a stand-in for the strip, against the real end of the base die (adapter, keeper, hbf_link_dev,
// sideband registers) and the model of an HBF channel. Every word of the lanes is compared with the page it was asked for.
`default_nettype none
module tb_flash_end (
    input  wire         clk,
    input  wire         rst_n,                  // of the compute die
    input  wire  [2:0]  d_rst_n,                // of the base die: link, adapter and PHY, sideband
    input  wire         d_on,
    input  wire  [15:0] cfg_tr, cfg_lat,
    input  wire  [9:0]  cfg_rate, cfg_retry_pm, cfg_stall_pm, cfg_wstall_pm, cfg_cecc_pm,
    input  wire  [23:0] cfg_bad_page,           // {page, lane}
    input  wire  [7:0]  cfg_wire,
    input  wire  [31:0] cfg_err,
    input  wire         cfg_shuffle,
    // orders for the four lanes
    input  wire         cmd_valid,
    output logic        cmd_ready,
    input  wire  [21:0] cmd_page,
    input  wire  [15:0] cmd_groups,
    output logic [31:0] beats, mismatches, cycles,
    output logic [7:0]  viol,
    // chain of the registers: this strip is number 0, one more would follow
    input  wire         cs_v,
    input  wire  [52:0] cs,
    output logic        ca_v,
    output logic [31:0] ca,
    output logic        irq,
    output logic        next_v,                  // a word for the next strip
    output logic [52:0] next_d,
    input  wire         next_a_v,
    input  wire  [31:0] next_a,
    input  wire         next_irq,
    input  wire         d_irq,
    output logic        d_up,
    output logic        phy_rst_n
);
`ifdef LAYOUT_NUMBERS                                                   // the values of the layout, for tests of its netlist
    localparam int REP = 1_000_000, HOLD = 4_000_000, LIM = 8_000_000, REG = 8_000_000;
`else
    localparam int REP = 4_000, HOLD = 16_000, LIM = 32_000, REG = 60_000;              // sideband of the adapters, shortened
`endif
    // --- RDI, side 0 is the compute die
    logic [1:0]          lpv, lpi, plt, plv, ple, plsr, lpsa, plib, plcr, lpca, lpwr, plwa, lple, plte, sv, scr, tv, tcr;
    logic [1:0][2047:0]  lpd, pld;
    logic [1:0][3:0]     lpst, plst;
    logic [1:0][31:0]    sd, td;
    logic [3:0]          l_v;
    logic [3:0][511:0]   l_d;
    logic [135:0]        um;
    logic [39:0]         lc;
    npu_flash_end #(.SB_REPEAT(REP), .SB_HOLD(HOLD), .SB_LIMIT(LIM), .REG_LIMIT(REG)) u_dut (.clk, .rst_n,
        .r_lp_valid(lpv[0]), .r_lp_irdy(lpi[0]), .r_lp_data(lpd[0]), .r_pl_trdy(plt[0]), .r_pl_valid(plv[0]), .r_pl_data(pld[0]), .r_pl_error(ple[0]),
        .r_lp_state_req(lpst[0]), .r_pl_state_sts(plst[0]), .r_pl_stallreq(plsr[0]), .r_lp_stallack(lpsa[0]), .r_pl_inband_pres(plib[0]), .r_pl_clk_req(plcr[0]),
        .r_lp_clk_ack(lpca[0]), .r_lp_wake_req(lpwr[0]), .r_pl_wake_ack(plwa[0]), .r_lp_linkerror(lple[0]), .r_pl_trainerror(plte[0]),
        .r_lp_cfg(sd[0]), .r_lp_cfg_vld(sv[0]), .r_pl_cfg_crd(tcr[0]), .r_pl_cfg(td[0]), .r_pl_cfg_vld(tv[0]), .r_lp_cfg_crd(scr[0]), .phy_rst_n,
        .cs_v_i(cs_v), .cs_i(cs), .ca_v_o(ca_v), .ca_o(ca), .irq_o(irq), .cs_v_o(next_v), .cs_o(next_d), .ca_v_i(next_a_v), .ca_i(next_a), .irq_i(next_irq),
        .l_v, .l_d, .um, .lc, .cu_k('0), .cu_d('0));       // no copies here, see tb/soc/dma
    // Registers start with random contents (+verilator+rand+reset+2), so the assertions of the circuits count from the first reset on
    initial $assertoff;
    always @(negedge rst_n) $asserton;
    phy_model u_phy (.clk, .sb_rst_n({d_rst_n[0], rst_n}), .mb_rst_n({d_rst_n[1], phy_rst_n}),
        .cfg_lat(cfg_wire), .cfg_trdy_pm('0), .cfg_err, .cfg_sb_lat(16'd100), .cfg_sb_lose('0), .cfg_sb_err('0), .cfg_drop_irq(1'b0), .do_retrain(1'b0),
        .do_linkerror(1'b0), .inj_go(1'b0), .inj_d('0), .inj_n('0), .log_n(), .log_i('0), .log_q(), .n_sb(), .n_flits(), .active(), .state(),
        .lp_valid(lpv), .lp_irdy(lpi), .lp_data(lpd), .pl_trdy(plt), .pl_valid(plv), .pl_data(pld), .pl_error(ple), .lp_state_req(lpst), .pl_state_sts(plst),
        .pl_inband_pres(plib), .lp_linkerror(lple), .pl_trainerror(plte), .pl_stallreq(plsr), .lp_stallack(lpsa), .pl_clk_req(plcr), .lp_clk_ack(lpca),
        .lp_wake_req(lpwr), .pl_wake_ack(plwa), .lp_cfg(sd), .lp_cfg_vld(sv), .pl_cfg_crd(tcr), .pl_cfg(td), .pl_cfg_vld(tv), .lp_cfg_crd(scr));

    // ------------------------------------------------------------ the base die
    logic          a_v, a_i, a_sa, a_wr, a_ca, a_rs, a_le, b_v, b_c, b_t, b_s, b_ib, b_cr, b_wa, b_ra, k_v, k_c, k_t, k_s, k_ib, k_cr, k_wa, k_ra;
    logic [3:0]    a_st, b_st, k_st;
    logic [2047:0] a_d, b_d;
    logic [31:0]   x_d, y_d;
    logic          x_v, x_c, y_v, y_c;
    ucie_adapter_wrap #(.CNT_W(32), .SB_REPEAT(REP), .SB_HOLD(HOLD), .SB_LIMIT(LIM)) u_adp (.clk, .rst_n(d_rst_n[1]),
        .lp_valid(a_v), .lp_irdy(a_i), .lp_data(a_d), .pl_trdy(b_t), .pl_valid(b_v), .pl_data(b_d), .pl_flit_cancel(b_c), .lp_state_req(a_st), .pl_state_sts(b_st),
        .pl_stallreq(b_s), .lp_stallack(a_sa), .pl_inband_pres(b_ib), .pl_clk_req(b_cr), .lp_clk_ack(a_ca), .lp_wake_req(a_wr), .pl_wake_ack(b_wa),
        .pl_rx_active_req(b_ra), .lp_rx_active_sts(a_rs), .lp_linkerror(a_le),
        .r_lp_valid(lpv[1]), .r_lp_irdy(lpi[1]), .r_lp_data(lpd[1]), .r_pl_trdy(plt[1]), .r_pl_valid(plv[1]), .r_pl_data(pld[1]), .r_pl_error(ple[1]),
        .r_lp_state_req(lpst[1]), .r_pl_state_sts(plst[1]), .r_pl_stallreq(plsr[1]), .r_lp_stallack(lpsa[1]), .r_pl_inband_pres(plib[1]), .r_pl_clk_req(plcr[1]),
        .r_lp_clk_ack(lpca[1]), .r_lp_wake_req(lpwr[1]), .r_pl_wake_ack(plwa[1]), .r_lp_linkerror(lple[1]), .r_pl_trainerror(plte[1]),
        .r_lp_cfg(x_d), .r_lp_cfg_vld(x_v), .r_pl_cfg_crd(x_c), .r_pl_cfg(y_d), .r_pl_cfg_vld(y_v), .r_lp_cfg_crd(y_c),
        .err_cause(), .num_mode(), .n_tx_flits(), .n_rx_flits(), .n_replays(), .n_repeated(), .n_nops(), .n_crc_err(), .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err());
    hbf_base_die_fdi u_keep (.clk, .rst_n(d_rst_n[2]), .adp_on(d_on),
        .a_pl_state_sts(b_st), .a_pl_inband_pres(b_ib), .a_pl_clk_req(b_cr), .a_pl_wake_ack(b_wa), .a_pl_rx_active_req(b_ra), .a_pl_stallreq(b_s), .a_pl_trdy(b_t),
        .a_pl_valid(b_v), .a_pl_flit_cancel(b_c), .pl_state_sts(k_st), .pl_inband_pres(k_ib), .pl_clk_req(k_cr), .pl_wake_ack(k_wa), .pl_rx_active_req(k_ra),
        .pl_stallreq(k_s), .pl_trdy(k_t), .pl_valid(k_v), .pl_flit_cancel(k_c), .lp_stallack(a_sa), .lp_wake_req(a_wr), .lp_clk_ack(a_ca), .lp_rx_active_sts(a_rs));
    logic [3:0]        arv, arr, rv, rr, rl;
    logic [3:0][13:0]  ari, ri;
    logic [3:0][35:0]  ara;
    logic [3:0][7:0]   arn;
    logic [3:0][8:0]   aru, ru;
    logic [3:0][511:0] rd;
    hbf_link_dev u_dev (.clk, .rst_n(d_rst_n[2]),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arn), .ar_user(aru), .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_resp('0), .r_last(rl), .r_user(ru),
        .aw_valid(), .aw_ready('1), .aw_id(), .aw_addr(), .aw_len(), .aw_user(), .w_valid(), .w_ready('1), .w_data(), .w_last(), .b_valid('0), .b_ready(), .b_id('0), .b_resp('0), .b_user('0),
        .pl_valid(k_v), .pl_data(b_d), .pl_flit_cancel(k_c), .pl_trdy(k_t), .pl_stallreq(k_s), .pl_state_sts(k_st), .pl_inband_pres(k_ib), .pl_clk_req(k_cr), .pl_wake_ack(k_wa), .pl_rx_active_req(k_ra),
        .lp_valid(a_v), .lp_irdy(a_i), .lp_data(a_d), .lp_stallack(a_sa), .lp_state_req(a_st), .lp_wake_req(a_wr), .lp_clk_ack(a_ca), .lp_rx_active_sts(a_rs), .lp_linkerror(a_le),
        .link_ready(d_up), .link_down(), .link_error(), .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
    for (genvar p = 0; p < 4; p++) begin : last_beat                    // the model of the channel has no RLAST
        logic [5:0] cnt [256];
        assign rl[p] = cnt[ri[p][13:6]] == 6'd63;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) for (int i = 0; i < 256; i++) cnt[i] <= '0;
            else if (rv[p] && rr[p]) cnt[ri[p][13:6]] <= cnt[ri[p][13:6]] + 1'b1;
    end
    hbf_ch_model #(.BANK_LG(7)) u_hbf (.clk, .rst_n, .cfg_tr, .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_lat, .cfg_rate, .cfg_shuffle, .cfg_retry_pm, .cfg_cecc_pm, .cfg_stall_pm,
        .cfg_bad_page, .cfg_use_mem(1'b0), .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arn), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_user(ru), .viol, .senses(), .opens(), .sense_ns());
    // registers of the base die: 256 words each, MMIO and always-on
    logic        m_v, m_a, m_we, q_v, q_a, q_we;
    logic [19:0] m_at;
    logic [11:0] q_at;
    logic [31:0] m_d, q_d, m_r, q_r, mmio [256], aon [256];
    hbf_sbreg #(.IRQ_REPEAT(4_000)) u_sb (.clk, .rst_n(d_rst_n[0]), .adp_on(d_on), .ch_on(1'b1), .a_lp_cfg(x_d), .a_lp_cfg_vld(x_v), .a_pl_cfg_crd(x_c), .a_pl_cfg(y_d), .a_pl_cfg_vld(y_v), .a_lp_cfg_crd(y_c),
        .r_lp_cfg(sd[1]), .r_lp_cfg_vld(sv[1]), .r_pl_cfg_crd(tcr[1]), .r_pl_cfg(td[1]), .r_pl_cfg_vld(tv[1]), .r_lp_cfg_crd(scr[1]),
        .sb_valid(m_v), .sb_ack(m_a), .sb_we(m_we), .sb_mmio(), .sb_addr(m_at), .sb_wdata(m_d), .sb_rdata(m_r), .sb_err(1'b0),
        .ao_valid(1'b0), .ao_ack(), .ao_we(1'b0), .ao_addr('0), .ao_wdata('0), .ao_rdata(), .aq_valid(q_v), .aq_ack(q_a), .aq_we(q_we), .aq_addr(q_at), .aq_wdata(q_d), .aq_rdata(q_r),
        .irq(d_irq), .lk_stat('0), .ev_bad());
    always_ff @(posedge clk) begin
        m_a <= m_v && !m_a;
        q_a <= q_v && !q_a;
        m_r <= mmio[m_at[9:2]];
        q_r <= aon[q_at[9:2]];
        if (m_v && !m_a && m_we) mmio[m_at[9:2]] <= m_d;
        if (q_v && !q_a && q_we) aon[q_at[9:2]]  <= q_d;
    end

    // ------------------------------------------------------------ the strip: orders with credits, a FIFO per lane from which all four are taken together
    logic [3:0][2:0] room;                      // places for orders
    logic [3:0][6:0] fill;
    logic            pop, go, stall;
    assign go        = cmd_valid && cmd_ready;
    assign cmd_ready = room[0] != 0 && room[1] != 0 && room[2] != 0 && room[3] != 0;
    assign pop       = fill[0] != 0 && fill[1] != 0 && fill[2] != 0 && fill[3] != 0 && !stall;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            lc <= '0; room <= {4{3'd4}}; fill <= '0; stall <= 1'b0; cycles <= '0;
        end else begin
            lc        <= {pop, go, cmd_page, cmd_groups};
            stall     <= $urandom_range(999) < 32'(cfg_wstall_pm);
            cycles    <= cycles + 1;
            for (int p = 0; p < 4; p++) begin
                room[p] <= room[p] + 3'(um[p]) - 3'(go);
                fill[p] <= fill[p] + 7'(l_v[p]) - 7'(pop);
            end
        end
    for (genvar p = 0; p < 4; p++) begin : lane
        a_room: assert property (@(posedge clk) disable iff (!rst_n) l_v[p] |-> fill[p] < 7'd64) else $error("more words than places");
        logic [37:0] cq [$];
        logic [21:0] pg;
        logic [15:0] n;
        logic [5:0]  bt;
        logic        act;
        function automatic logic [511:0] pattern(input logic [23:0] page, input logic [5:0] beat);
            for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, page, beat} ^ (32'(j) * 32'h9E37_79B9);
        endfunction
        logic        bad;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                cq.delete(); act = 0; n = 0; bt = 0; pg = 0; bad <= 1'b0;
            end else begin
                bad <= 1'b0;
                if (go) cq.push_back({cmd_page, cmd_groups});
                if (l_v[p]) begin
                    if (!act) begin
                        assert (cq.size() != 0) else $error("a word nobody asked for");
                        {pg, n} = cq.pop_front(); act = 1; bt = 0;
                    end
                    bad <= l_d[p] != pattern({pg, 2'(p)}, bt);
                    bt++;
                    if (bt == 0) begin pg++; n--; if (n == 0) act = 0; end
                end
            end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin beats <= '0; mismatches <= '0; end
        else begin
            beats      <= beats + $countones(l_v);
            mismatches <= mismatches + 32'(lane[0].bad) + 32'(lane[1].bad) + 32'(lane[2].bad) + 32'(lane[3].bad);
        end
endmodule
`default_nettype wire
