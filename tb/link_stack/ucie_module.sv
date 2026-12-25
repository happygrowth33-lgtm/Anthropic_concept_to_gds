// ucie_module: everything behind one UCIe module of an HBF stack. NPU side: four hbf_rd_lane and the host end of
// the link. Base die: the device end and the behavioural flash channel. The weights are checked beat by beat.
// tb_stack puts sixteen of them side by side. Same contents as tb/link/tb_link_lanes.sv, plus cfg_trdy_pm.
`default_nettype none
module ucie_module #(
    parameter int BANK_LG = 5,                  // banks per lane
    parameter int SLOT_LG = 6,
    parameter int RX_R    = 960,
    parameter int RD_MO   = 64,
    parameter bit WITH_LINK = 1
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_burst,
    input  wire  [15:0] cfg_tr, cfg_lat,
    input  wire  [9:0]  cfg_rate, cfg_retry_pm, cfg_cecc_pm, cfg_stall_pm, cfg_wstall_pm,
    input  wire  [23:0] cfg_bad_page,
    input  wire         cfg_shuffle,
    input  wire  [9:0]  cfg_trdy_pm,            // cycles per 1000 in which the PHY takes no flit: 0, 500, 750 for 32, 16, 8 GT/s
    input  wire  [7:0]  cfg_wire,               // latency of the die-to-die model
    input  wire  [31:0] cfg_err,
    input  wire         cmd_valid,
    output logic        cmd_ready,
    input  wire  [21:0] cmd_page,
    input  wire  [15:0] cmd_groups,
    output logic [31:0] beats, mismatches, fatals, refreshes, senses, cycles, cmds, replays,
    output logic [7:0]  viol,
    output logic        err_seen,
    output logic        link_up
); /*verilator hier_block*/
    logic [3:0]        arv, arr, rv, rr, rl, wv, wr, rdy, evf, evr, mis;
    logic [3:0][13:0]  ari, ri;
    logic [3:0][35:0]  ara;
    logic [3:0][7:0]   arn;
    logic [3:0][8:0]   aru, ru;
    logic [3:0][511:0] rd, wd;
    logic [3:0]        carv, carr, crv, crr, crl;
    logic [3:0][13:0]  cari, cri;
    logic [3:0][35:0]  cara;
    logic [3:0][7:0]   carn;
    logic [3:0][8:0]   caru, cru;
    logic [3:0][511:0] crd;
    logic [1:0]        lpv, lpi, lpsa, lpwk, lpca, lpra, lple, plv, plc, plt, plsr, plib, plcr, plwa, plra, up, bad;
    logic [1:0][3:0]   lpst, plst;
    logic [1:0][2047:0] lpd, pld;
    assign cmd_ready = &rdy && link_up;

    if (WITH_LINK) begin : with_link
        logic [31:0] nf [2], nr [2];
        assign link_up = &up;
        assign replays = nr[0] + nr[1];
        hbf_link_host #(.RX_R(RX_R)) u_host (
            .clk, .rst_n,
            .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arn), .ar_user(aru),
            .r_valid(rv), .r_ready(rr), .r_id(ri), .r_data(rd), .r_resp(), .r_last(rl), .r_user(ru),
            .aw_valid('0), .aw_ready(), .aw_id('0), .aw_addr('0), .aw_len('0), .aw_user('0),
            .w_valid('0), .w_ready(), .w_data('0), .w_last('0),
            .b_valid(), .b_ready('1), .b_id(), .b_resp(), .b_user(),
            .pl_valid(plv[0]), .pl_data(pld[0]), .pl_flit_cancel(plc[0]), .pl_trdy(plt[0]), .pl_stallreq(plsr[0]),
            .pl_state_sts(plst[0]), .pl_inband_pres(plib[0]), .pl_clk_req(plcr[0]), .pl_wake_ack(plwa[0]), .pl_rx_active_req(plra[0]),
            .lp_valid(lpv[0]), .lp_irdy(lpi[0]), .lp_data(lpd[0]), .lp_stallack(lpsa[0]), .lp_state_req(lpst[0]),
            .lp_wake_req(lpwk[0]), .lp_clk_ack(lpca[0]), .lp_rx_active_sts(lpra[0]), .lp_linkerror(lple[0]),
            .link_ready(up[0]), .link_down(), .link_error(bad[0]),
            .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
        hbf_link_dev #(.RD_MO(RD_MO)) u_dev (
            .clk, .rst_n,
            .ar_valid(carv), .ar_ready(carr), .ar_id(cari), .ar_addr(cara), .ar_len(carn), .ar_user(caru),
            .r_valid(crv), .r_ready(crr), .r_id(cri), .r_data(crd), .r_resp('0), .r_last(crl), .r_user(cru),
            .aw_valid(), .aw_ready('1), .aw_id(), .aw_addr(), .aw_len(), .aw_user(),
            .w_valid(), .w_ready('1), .w_data(), .w_last(),
            .b_valid('0), .b_ready(), .b_id('0), .b_resp('0), .b_user('0),
            .pl_valid(plv[1]), .pl_data(pld[1]), .pl_flit_cancel(plc[1]), .pl_trdy(plt[1]), .pl_stallreq(plsr[1]),
            .pl_state_sts(plst[1]), .pl_inband_pres(plib[1]), .pl_clk_req(plcr[1]), .pl_wake_ack(plwa[1]), .pl_rx_active_req(plra[1]),
            .lp_valid(lpv[1]), .lp_irdy(lpi[1]), .lp_data(lpd[1]), .lp_stallack(lpsa[1]), .lp_state_req(lpst[1]),
            .lp_wake_req(lpwk[1]), .lp_clk_ack(lpca[1]), .lp_rx_active_sts(lpra[1]), .lp_linkerror(lple[1]),
            .link_ready(up[1]), .link_down(), .link_error(bad[1]),
            .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
        d2d_model u_d2d (
            .clk, .rst_n, .cfg_lat(cfg_wire), .cfg_err, .cfg_trdy_pm, .cfg_trdy_even(1'b1), .cfg_skew('0), .do_retrain(1'b0), .do_linkerror(1'b0),
            .lp_valid(lpv), .lp_irdy(lpi), .lp_data(lpd), .lp_stallack(lpsa), .lp_state_req(lpst), .lp_wake_req(lpwk),
            .lp_clk_ack(lpca), .lp_rx_active_sts(lpra), .lp_linkerror(lple),
            .pl_valid(plv), .pl_data(pld), .pl_flit_cancel(plc), .pl_trdy(plt), .pl_stallreq(plsr), .pl_state_sts(plst),
            .pl_inband_pres(plib), .pl_clk_req(plcr), .pl_wake_ack(plwa), .pl_rx_active_req(plra),
            .n_flits(nf), .n_replays(nr), .active());
    end else begin : direct
        assign link_up = 1'b1;
        assign replays = '0;
        assign bad     = '0;
        assign {carv, cari, cara, carn, caru, crr} = {arv, ari, ara, arn, aru, rr};
        assign {arr, rv, ri, rd, ru, rl}           = {carr, crv, cri, crd, cru, crl};
    end

    // the channel model has no RLAST: the 64th beat of a page, or every single read
    for (genvar p = 0; p < 4; p++) begin : last_beat
        logic [5:0] cnt [256];                  // beats seen of the burst with ID {lane, slot, 6'b0}
        assign crl[p] = !cfg_burst || cnt[cri[p][13:6]] == 6'd63;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) for (int i = 0; i < 256; i++) cnt[i] <= '0;
            else if (crv[p] && crr[p]) cnt[cri[p][13:6]] <= cnt[cri[p][13:6]] + 1'b1;
    end

    hbf_ch_model #(.BANK_LG(BANK_LG+2)) u_hbf (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_lat, .cfg_rate, .cfg_shuffle, .cfg_retry_pm, .cfg_cecc_pm, .cfg_stall_pm,
        .cfg_bad_page, .cfg_use_mem(1'b0),
        .ar_valid(carv), .ar_ready(carr), .ar_id(cari), .ar_addr(cara), .ar_len(carn), .ar_user(caru),
        .r_valid(crv), .r_ready(crr), .r_id(cri), .r_data(crd), .r_user(cru), .viol, .senses, .opens(), .sense_ns());

    for (genvar p = 0; p < 4; p++) begin : lane
        logic bwe, bre;
        logic [SLOT_LG+5:0] bwa, bra;
        logic [511:0] bwd, brd;
        hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) u_rd (
            .clk, .rst_n, .lane_id(2'(p)), .cfg_burst, .cmd_valid(cmd_valid && cmd_ready), .cmd_ready(rdy[p]),
            .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
            .ar_valid(arv[p]), .ar_ready(arr[p]), .ar_id(ari[p]), .ar_addr(ara[p]), .ar_len(arn[p]), .ar_user(aru[p]),
            .r_valid(rv[p]), .r_ready(rr[p]), .r_id(ri[p]), .r_data(rd[p]), .r_user(ru[p]),
            .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
            .w_valid(wv[p]), .w_ready(wr[p]), .w_data(wd[p]),
            .ev_fatal(evf[p]), .ev_refresh(evr[p]), .ev_code(), .ev_page());
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (
            .clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));

        // expected stream: the pages of all commands in order, their beats in order
        logic [37:0] cq [$];
        logic [37:0] c;
        logic [21:0] pg;
        logic [15:0] n;
        logic [5:0]  bt;
        logic        act;
        function automatic logic [511:0] pattern(input logic [23:0] page, input logic [5:0] beat);
            for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, page, beat} ^ (32'(j) * 32'h9E37_79B9);
        endfunction
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                cq.delete(); act = 0; mis[p] <= 0; wr[p] <= 0; n = 0; bt = 0; pg = 0;
            end else begin
                mis[p] <= 1'b0;
                if (cmd_valid && cmd_ready) cq.push_back({cmd_page, cmd_groups});
                if (wv[p] && wr[p]) begin
                    if (!act) begin
                        c = cq.pop_front(); act = 1; {pg, n} = c; bt = 0;
                    end
                    if ({pg, 2'(p)} != cfg_bad_page) mis[p] <= wd[p] != pattern({pg, 2'(p)}, bt);
                    bt++;
                    if (bt == 0) begin
                        pg++; n--;
                        if (n == 0) act = 0;
                    end
                end
                wr[p] <= $urandom_range(999) >= 32'(cfg_wstall_pm);
            end
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            beats <= 0; mismatches <= 0; fatals <= 0; refreshes <= 0; cycles <= 0; cmds <= 0; err_seen <= 0;
        end else begin
            cycles     <= cycles + 1;
            cmds       <= cmds + 32'(cmd_valid && cmd_ready);
            beats      <= beats + $countones(wv & wr);
            mismatches <= mismatches + $countones(mis);
            fatals     <= fatals + $countones(evf);
            refreshes  <= refreshes + $countones(evr);
            err_seen   <= err_seen || (bad != '0);
        end
endmodule
`default_nettype wire
