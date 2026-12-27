// tb_ucie_adapter: two adapters, a protocol layer model on each, the behavioural PHY between them.
//
// adapter_score compares the flits at the FDIs. With `log` high all flits at FDI and RDI and all sideband
// words go to files, which test_ucie_adapter.py checks against its own reference.
`default_nettype none
module tb_ucie_adapter #(
    parameter int RETRY_LG      = 6,
    parameter int ACK_FLITS     = 8,
    parameter int ACK_CYCLES    = 16,
    parameter int REPLAY_TMO    = 375,
    parameter int REPLAY_TRIES  = 4,
    parameter int RETRAIN_TRIES = 1,
    parameter int SB_REPEAT     = 2000,         // the times of the sideband, shortened so that tests reach them
    parameter int SB_HOLD       = 8000,
    parameter int SB_LIMIT      = 16000,
    parameter int NUM0          = 1,            // side understands and sends numbered flits
    parameter int NUM1          = 1,
    parameter int TX_LG         = 0             // nonzero: source payloads from files for the package test
) (
    input  wire                clk,
    input  wire                rst_n,
    input  wire  [7:0]         cfg_lat,
    input  wire  [15:0]        cfg_sb_lat,
    input  wire  [9:0]         cfg_trdy_pm,
    input  wire  [7:0]         cfg_skew,
    input  wire                cfg_cut,
    input  wire  [1:0][31:0]   cfg_err,
    input  wire  [1:0][31:0]   cfg_lose,
    input  wire  [1:0][31:0]   cfg_twice,
    input  wire  [1:0][31:0]   cfg_frame,
    input  wire  [6:0]         cfg_kinds,
    input  wire  [1:0]         cfg_stuck,
    input  wire  [5:0]         cfg_stuck_lane,
    input  wire  [31:0]        cfg_sb_lose,
    input  wire  [31:0]        cfg_sb_err,
    input  wire                do_retrain,
    input  wire                do_stall,
    input  wire                do_linkerror,
    input  wire                plan_on,
    input  wire  [1:0]         start,
    input  wire  [7:0]         cfg_slow,
    input  wire  [1:0][9:0]    cfg_rate,
    input  wire  [1:0]         send,
    input  wire  [1:0][31:0]   limit,
    input  wire  [1:0]         p_linkerror,     // the protocol layer of this side asks for LinkError, Retrain
    input  wire  [1:0]         p_retrain,
    input  wire  [1:0]         p_hold,          // it does not answer
    input  wire                log,
    input  wire  [1:0]         mem_hit,         // flip one bit in the retry buffer of this side
    input  wire  [10:0]        mem_bit,
    input  wire  [1:0]         swap_cap,        // sideband of this side: capabilities without retry
    input  wire  [1:0]         die_rst,         // reset of this side alone, protocol layer and adapter
    input  wire                sb_alien,        // packets for others between those for the adapter, see sb_mixer
    input  wire  [1:0]         sb_late,         // with sb_alien, one cycle: a Rsp.Active out of the past comes to this side
    input  wire  [1:0]         sb_fake,         // with sb_alien, one cycle: a damaged packet whose data read like a Req.Active
    input  wire                sb_fake2,        // the same with one packet more in between
    input  wire                sb_mix,          // sb_mixer in the path without packets for others, for the pulses alone
    input  wire  [1:0]         sb_ask,          // with sb_alien or sb_mix, one cycle: the message sb_what (code, subcode) comes to this side
    input  wire  [15:0]        sb_what,
    input  wire  [15:0]        sb_watch,        // count this message in n_said
    input  wire  [1:0]         phy_show,        // the RDI of this side shows phy_state, whatever the PHY does
    input  wire  [3:0]         phy_state,

    output logic [1:0][3:0]    state,           // at the FDI
    output logic [1:0][31:0]   n_sent,          // by sending side: accepted at the FDI
    output logic [1:0][31:0]   n_good,          // arrived at the other FDI as the next one
    output logic [1:0][31:0]   n_bad,           // arrived wrong, twice or too early
    output logic [1:0][31:0]   n_gone,          // missing
    output logic [1:0][31:0]   n_cancel,        // cancelled, by sending side
    output logic [1:0][31:0]   lat_min, lat_max, lat_sum,       // FDI to FDI, of the flits in n_good since lat_clr
    input  wire                lat_clr,
    output logic [1:0][31:0]   phy_sent, phy_hurt,
    output logic [31:0]        n_trains, n_sb_hurt,
    output logic [1:0][31:0]   n_alien,
    output logic [1:0][31:0]   n_said, said_at, // how often this side has sent the message sb_watch, and in which cycle the last one
    output logic [1:0][2:0]    cause,
    output logic [1:0]         num_mode,
    output logic [1:0][47:0]   c_tx, c_rx, c_replays, c_repeated, c_nops, c_crc, c_seq, c_idle, c_retrains, c_sb,
    output logic [31:0]        cycle
);
    logic [1:0]          acc_v, out_v, out_c, open;
    logic [1:0][2047:0]  acc_d, out_d;
    logic [1:0]          r_lp_valid, r_lp_irdy, r_pl_trdy, r_pl_valid, r_pl_error, r_pl_stallreq, r_lp_stallack, r_pl_inband_pres,
                         r_pl_clk_req, r_lp_clk_ack, r_lp_wake_req, r_pl_wake_ack, r_lp_linkerror, r_pl_trainerror,
                         r_lp_cfg_vld, r_pl_cfg_crd, r_pl_cfg_vld, r_lp_cfg_crd;
    logic [1:0][2047:0]  r_lp_data, r_pl_data;
    logic [1:0][3:0]     r_lp_state_req, r_pl_state_sts, p_pl_state_sts;
    for (genvar s = 0; s < 2; s++) begin : show
        assign r_pl_state_sts[s] = phy_show[s] ? phy_state : p_pl_state_sts[s];
        assign up[s]             = r_pl_state_sts[s] inside {4'h1, 4'h3};       // Active, Active.PMNAK
    end
    logic [1:0][31:0]    r_lp_cfg, r_pl_cfg, m_lp_cfg, p_pl_cfg;
    logic [1:0]          p_pl_cfg_vld, p_lp_cfg_crd, up;
    logic [1:0][9:0][47:0] count;

    for (genvar s = 0; s < 2; s++) begin : side
        adapter_die #(
            .TX_LG(TX_LG), .SIDE(s), .RETRY_LG(RETRY_LG), .ACK_FLITS(ACK_FLITS), .ACK_CYCLES(ACK_CYCLES), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES),
            .RETRAIN_TRIES(RETRAIN_TRIES), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .NUM(s == 0 ? NUM0 : NUM1)
        ) u_die (
            .clk, .rst_n(rst_n && !die_rst[s]), .start(start[s]), .cfg_slow, .cfg_rate(cfg_rate[s]), .send(send[s]), .limit(limit[s]),
            .p_linkerror(p_linkerror[s]), .p_retrain(p_retrain[s]), .p_hold(p_hold[s]), .mem_hit(mem_hit[s]), .mem_bit,
            .acc_v(acc_v[s]), .acc_d(acc_d[s]), .out_v(out_v[s]), .out_d(out_d[s]), .out_c(out_c[s]), .open(open[s]), .state(state[s]), .n_sent(n_sent[s]),
            .r_lp_valid(r_lp_valid[s]), .r_lp_irdy(r_lp_irdy[s]), .r_lp_data(r_lp_data[s]), .r_pl_trdy(r_pl_trdy[s]),
            .r_pl_valid(r_pl_valid[s]), .r_pl_data(r_pl_data[s]), .r_pl_error(r_pl_error[s]), .r_lp_state_req(r_lp_state_req[s]),
            .r_pl_state_sts(r_pl_state_sts[s]), .r_pl_stallreq(r_pl_stallreq[s]), .r_lp_stallack(r_lp_stallack[s]),
            .r_pl_inband_pres(r_pl_inband_pres[s]), .r_pl_clk_req(r_pl_clk_req[s]), .r_lp_clk_ack(r_lp_clk_ack[s]),
            .r_lp_wake_req(r_lp_wake_req[s]), .r_pl_wake_ack(r_pl_wake_ack[s]), .r_lp_linkerror(r_lp_linkerror[s]),
            .r_pl_trainerror(r_pl_trainerror[s]), .r_lp_cfg(r_lp_cfg[s]), .r_lp_cfg_vld(r_lp_cfg_vld[s]), .r_pl_cfg_crd(r_pl_cfg_crd[s]),
            .r_pl_cfg(r_pl_cfg[s]), .r_pl_cfg_vld(r_pl_cfg_vld[s]), .r_lp_cfg_crd(r_lp_cfg_crd[s]),
            .cause(cause[s]), .num_mode(num_mode[s]), .count(count[s]));
        assign {c_sb[s], c_retrains[s], c_idle[s], c_seq[s], c_crc[s], c_nops[s], c_repeated[s], c_replays[s], c_rx[s], c_tx[s]} = count[s];
        adapter_score u_score (
            .clk, .rst_n, .now(cycle), .acc_v(acc_v[s]), .acc_d(acc_d[s]), .out_v(out_v[1-s]), .out_d(out_d[1-s]),
            .out_c(out_c[1-s]), .lat_clr, .n_good(n_good[s]), .n_bad(n_bad[s]), .n_gone(n_gone[s]), .n_cancel(n_cancel[s]),
            .lat_min(lat_min[s]), .lat_max(lat_max[s]), .lat_sum(lat_sum[s]));

        sb_mixer u_mixer (
            .clk, .rst_n(rst_n && !die_rst[s]), .on(sb_alien || sb_mix), .alien(sb_alien), .late(sb_late[s]), .fake(sb_fake[s]), .fake2(sb_fake2),
            .ask(sb_ask[s]), .what(sb_what), .phy(p_pl_cfg[s]), .phy_vld(p_pl_cfg_vld[s]), .phy_crd(p_lp_cfg_crd[s]),
            .cfg(r_pl_cfg[s]), .cfg_vld(r_pl_cfg_vld[s]), .cfg_crd(r_lp_cfg_crd[s]), .n(n_alien[s]));

        // A partner without retry: bit 5 of the capabilities taken out and the parity of the data corrected with it.
        logic [1:0] w;
        logic       cap, cap_q;
        logic [7:0] code_q;
        assign cap = w == 2'd0 ? r_lp_cfg[s][4:0] == 5'b11011 : cap_q;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin w <= '0; cap_q <= 1'b0; n_said[s] <= '0; said_at[s] <= '0; end
            else if (r_lp_cfg_vld[s]) begin
                cap_q <= cap;
                w     <= w == (cap ? 2'd3 : 2'd1) ? 2'd0 : w + 2'd1;
                if (w == 2'd0) code_q <= r_lp_cfg[s][21:14];
                if (w == 2'd1 && {code_q, r_lp_cfg[s][7:0]} == sb_watch) begin
                    n_said[s]  <= n_said[s] + 1;
                    said_at[s] <= cycle;
                end
            end
        assign m_lp_cfg[s] = r_lp_cfg[s] ^ (!cap || !swap_cap[s] ? 32'h0 : w == 2'd2 ? 32'h20 : w == 2'd1 ? 32'h8000_0000 : 32'h0);
    end

    logic [31:0] ps [2], ph [2];
    assign phy_sent = {ps[1], ps[0]};
    assign phy_hurt = {ph[1], ph[0]};
    rdi_model u_phy (
        .clk, .rst_n, .cfg_lat, .cfg_sb_lat, .cfg_trdy_pm, .cfg_skew, .cfg_cut, .cfg_err, .cfg_lose, .cfg_twice, .cfg_frame, .cfg_kinds,
        .cfg_stuck, .cfg_stuck_lane, .cfg_sb_lose, .cfg_sb_err, .do_retrain, .do_stall, .do_linkerror, .plan_on,
        .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data), .pl_trdy(r_pl_trdy), .pl_valid(r_pl_valid), .pl_data(r_pl_data),
        .pl_error(r_pl_error), .lp_state_req(r_lp_state_req), .pl_state_sts(p_pl_state_sts), .pl_inband_pres(r_pl_inband_pres),
        .lp_linkerror(r_lp_linkerror), .pl_trainerror(r_pl_trainerror), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack),
        .pl_clk_req(r_pl_clk_req), .lp_clk_ack(r_lp_clk_ack), .lp_wake_req(r_lp_wake_req), .pl_wake_ack(r_pl_wake_ack),
        .lp_cfg(m_lp_cfg), .lp_cfg_vld(r_lp_cfg_vld), .pl_cfg_crd(r_pl_cfg_crd), .pl_cfg(p_pl_cfg), .pl_cfg_vld(p_pl_cfg_vld),
        .lp_cfg_crd(p_lp_cfg_crd), .n_sent(ps), .n_hurt(ph), .n_trains, .n_sb_hurt
    );

    always_ff @(posedge clk or negedge rst_n) if (!rst_n) cycle <= '0; else cycle <= cycle + 1;

    // ------------------------------------------------------------ files
    // record: 2048 bits of data, 32 bits of flags, 32 bits of cycle.
    // Flags in out: 1 cancelled; in rrx: 1 valid, 2 framing error, 4 no flit, the RDI leaves Active, 8 the protocol
    // layer does not listen
    int    f_acc [2], f_out [2], f_rtx [2], f_rrx [2], f_sb [2];
    string dir;
    logic  log_q;
    initial if (!$value$plusargs("dir=%s", dir)) dir = ".";
    logic [1:0]          v_q, up_q, open_q;
    logic [1:0][2047:0]  d_q;
    always @(posedge clk) begin
        log_q <= log;
        if (log && !log_q) for (int s = 0; s < 2; s++) begin
            f_acc[s] = $fopen($sformatf("%s/acc%0d.bin", dir, s), "wb");
            f_out[s] = $fopen($sformatf("%s/out%0d.bin", dir, s), "wb");
            f_rtx[s] = $fopen($sformatf("%s/rtx%0d.bin", dir, s), "wb");
            f_rrx[s] = $fopen($sformatf("%s/rrx%0d.bin", dir, s), "wb");
            f_sb[s]  = $fopen($sformatf("%s/sb%0d.bin", dir, s), "wb");
        end
        if (!log && log_q) for (int s = 0; s < 2; s++) begin
            $fclose(f_acc[s]); $fclose(f_out[s]); $fclose(f_rtx[s]); $fclose(f_rrx[s]); $fclose(f_sb[s]);
        end
        v_q <= out_v;
        d_q <= out_d;
        up_q  <= up;
        open_q <= open;
        if (log && rst_n) for (int s = 0; s < 2; s++) begin
            if (acc_v[s])                                      $fwrite(f_acc[s], "%u", {acc_d[s], 32'd0, cycle});
            if (v_q[s])                                        $fwrite(f_out[s], "%u", {d_q[s], 31'd0, out_c[s], cycle});
            if (r_lp_valid[s] && r_lp_irdy[s] && r_pl_trdy[s]) $fwrite(f_rtx[s], "%u", {r_lp_data[s], 32'd0, cycle});
            if (up[s] && (r_pl_valid[s] || r_pl_error[s]))
                $fwrite(f_rrx[s], "%u", {r_pl_data[s], 28'd0, !open_q[s], 1'b0, r_pl_error[s], r_pl_valid[s], cycle});
            if (!up[s] && up_q[s])                             $fwrite(f_rrx[s], "%u", {2048'd0, 32'd4, cycle});
            if (r_lp_cfg_vld[s])                               $fwrite(f_sb[s], "%u", {r_lp_cfg[s], cycle});
        end
    end
endmodule

// ---------------------------------------------------------------------------------------------------------------
// One die of the bench: protocol layer model, adapter with its RAM, the rules of FDI and RDI.
module adapter_die #(
    parameter int TX_LG = 0, SIDE = 0,
    parameter int RETRY_LG = 6, ACK_FLITS = 8, ACK_CYCLES = 16, REPLAY_TMO = 375, REPLAY_TRIES = 4, RETRAIN_TRIES = 1,
    parameter int SB_REPEAT = 2000, SB_HOLD = 8000, SB_LIMIT = 16000, NUM = 1
) (
    input  wire          clk, rst_n,
    // protocol layer, see prot_model
    input  wire          start,
    input  wire  [7:0]   cfg_slow,
    input  wire  [9:0]   cfg_rate,
    input  wire          send,
    input  wire  [31:0]  limit,
    input  wire          p_linkerror, p_retrain, p_hold,
    // one bit of every place in the retry buffer turns when mem_hit rises
    input  wire          mem_hit,
    input  wire  [10:0]  mem_bit,
    // FDI, to look at
    output logic         acc_v,                 // flit accepted
    output logic [2047:0] acc_d,
    output logic         out_v,                 // flit shown
    output logic [2047:0] out_d,
    output logic         out_c,                 // the one of the cycle before is cancelled
    output logic         open,                  // the protocol layer takes flits
    output logic [3:0]   state,
    output logic [31:0]  n_sent,
    // RDI
    output logic         r_lp_valid, r_lp_irdy,
    output logic [2047:0] r_lp_data,
    input  wire          r_pl_trdy, r_pl_valid,
    input  wire  [2047:0] r_pl_data,
    input  wire          r_pl_error,
    output logic [3:0]   r_lp_state_req,
    input  wire  [3:0]   r_pl_state_sts,
    input  wire          r_pl_stallreq,
    output logic         r_lp_stallack,
    input  wire          r_pl_inband_pres, r_pl_clk_req,
    output logic         r_lp_clk_ack, r_lp_wake_req,
    input  wire          r_pl_wake_ack,
    output logic         r_lp_linkerror,
    input  wire          r_pl_trainerror,
    output logic [31:0]  r_lp_cfg,
    output logic         r_lp_cfg_vld,
    input  wire          r_pl_cfg_crd,
    input  wire  [31:0]  r_pl_cfg,
    input  wire          r_pl_cfg_vld,
    output logic         r_lp_cfg_crd,
    // counters: tx, rx, replays, repeated, nops, crc, seq, idle, retrains, sb from bit 0 up
    output logic [2:0]   cause,
    output logic         num_mode,
    output logic [9:0][47:0] count
);
    logic          lp_valid, lp_irdy, pl_trdy, pl_valid, pl_flit_cancel, pl_stallreq, lp_stallack, pl_inband_pres, pl_clk_req, lp_clk_ack,
                   lp_wake_req, pl_wake_ack, pl_rx_active_req, lp_rx_active_sts, lp_linkerror;
    logic [2047:0] lp_data, pl_data;
    logic [3:0]    lp_state_req, pl_state_sts;
    assign state = pl_state_sts;
    assign acc_v = lp_valid && lp_irdy && pl_trdy;
    assign acc_d = lp_data;
    assign out_v = pl_valid;
    assign out_d = pl_data;
    assign out_c = pl_flit_cancel;
    assign open  = pl_rx_active_req && lp_rx_active_sts && !lp_stallack;

    // Keep the protocol model's handshakes and use its accepted-flit counter
    // as the file index. A stalled transfer keeps the same data.
    logic [2047:0] random_data;
    if (TX_LG == 0) begin : random_source
        assign lp_data = random_data;
    end
    else begin : replay
        string dir;
        logic [2047:0] frames[0:(1<<TX_LG)-1];
        initial begin
            if (!$value$plusargs("packets=%s", dir)) $fatal(1, "package traffic missing");
            $readmemh($sformatf("%s/tx_%0d.hex", dir, SIDE), frames);
        end
        assign lp_data = frames[n_sent[TX_LG-1:0]];
    end
    prot_model u_prot (.lp_data(random_data), .do_linkerror(p_linkerror), .do_retrain(p_retrain), .hold(p_hold), .*);
    ucie_adapter_wrap #(
        .RETRY_LG(RETRY_LG), .ACK_FLITS(ACK_FLITS), .ACK_CYCLES(ACK_CYCLES), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES),
        .RETRAIN_TRIES(RETRAIN_TRIES), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .NUM_IN_CRC(NUM != 0)
    ) u_dut (
        .err_cause(cause), .n_tx_flits(count[0]), .n_rx_flits(count[1]), .n_replays(count[2]), .n_repeated(count[3]), .n_nops(count[4]),
        .n_crc_err(count[5]), .n_seq_err(count[6]), .n_idle(count[7]), .n_retrains(count[8]), .n_sb_err(count[9]), .*);
    fdi_rules u_fdi_rules (.*);
    rdi_rules u_rdi_rules (
        .clk, .rst_n, .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data), .pl_trdy(r_pl_trdy), .lp_state_req(r_lp_state_req),
        .pl_state_sts(r_pl_state_sts), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack), .lp_cfg_vld(r_lp_cfg_vld),
        .pl_cfg_vld(r_pl_cfg_vld), .lp_cfg_crd(r_lp_cfg_crd), .pl_cfg(r_pl_cfg));

    logic mem_q;
    always_ff @(posedge clk) begin
        mem_q <= mem_hit;
        if (mem_hit && !mem_q) for (int i = 0; i < (1 << RETRY_LG); i++) u_dut.u_retry.mem[i][mem_bit] = !u_dut.u_retry.mem[i][mem_bit];
    end
endmodule

// Packets on the way from the PHY to the adapter, and with `alien` others among them that are not for the adapter: accesses
// to registers, completions, the vendor packet of HBF, messages for the PHY that look like ours but for the receiver, or
// wishes of another kind of partner: L1, L2 and the link test with parity, which are refused, LinkReset and Disable, which
// the adapter does not know. Their credits end here, the PHY gets only those of its own packets.
// A pulse on `ask` puts in the message `what` (code, subcode).
// A pulse on `late` puts in one Rsp.Active, as a PHY would that delivers an old message after the return to Active.
// A pulse on `fake` puts in what a PHY makes of a message with data whose opcode has lost the bit "data follow": the
// header with wrong parity, then the data as a packet of their own, here with everything a Req.Active needs. With
// `fake2` those first data read like a header with data and take the next header with them, so that the data of that
// second message stand alone in the same way.
// Types and which of them carry data: HBF specification, table 14. Layout, parity and codes: from the UCIe generator of
// UC Berkeley (files and commit in rtl/ucie/ucie_adapter_pkg.sv),
//   Copyright (c) 2026, The Regents of the University of California (Regents)
//   BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
module sb_mixer (
    input  wire         clk, rst_n, on, alien, late, fake, fake2, ask,
    input  wire  [15:0] what,
    input  wire  [31:0] phy,
    input  wire         phy_vld,
    output logic        phy_crd,
    output logic [31:0] cfg,
    output logic        cfg_vld,
    input  wire         cfg_crd,
    output logic [31:0] n                       // packets put in
);
    logic [31:0]  words [$];                    // of the PHY, waiting
    logic         theirs [$];                   // packets handed over whose credit has not come back: of the PHY?
    logic [127:0] pkt;
    logic [127:0] mine [$];                     // packets put in on a pulse, one directly behind the other
    int           left, size;
    logic [31:0]  m_cfg;
    logic         m_vld, m_crd;
    assign cfg     = on ? m_cfg : phy;
    assign cfg_vld = on ? m_vld : phy_vld;
    assign phy_crd = on ? m_crd : cfg_crd;

    localparam logic [4:0] REG [15] = '{0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 16, 17, 25};
    localparam logic [7:0] CODE [4] = '{8'h01, 8'h03, 8'h04, 8'hFF};
    localparam logic [7:0] SUB [3]  = '{8'h00, 8'h01, 8'h51};
    localparam logic [15:0] WISH [5] = '{16'h0304, 16'h0308, 16'h0700, 16'h0309, 16'h030C};
    function automatic logic with_data(input logic [4:0] op);
        return op inside {5'd1, 5'd3, 5'd5, 5'd9, 5'd11, 5'd13, 5'd17, 5'd24, 5'd25, 5'd27};
    endfunction
    function automatic logic [127:0] other();
        for (int i = 0; i < 4; i++) other[32 * i +: 32] = $urandom();
        other[58:56] = 3'b101;
        case ($urandom_range(3))
            0: other[4:0] = REG[$urandom_range(14)];
            1: other[4:0] = 5'b10011;
            2: begin
                other[4:0]   = $urandom_range(1) == 1 ? 5'b10010 : 5'b11011;
                other[21:14] = CODE[$urandom_range(3)];
                other[39:32] = SUB[$urandom_range(2)];
                other[57:56] = 2'(2 + $urandom_range(2));       // 2, 3 or 0
            end
            default: begin other[4:0] = 5'b10010; {other[21:14], other[39:32]} = WISH[$urandom_range(4)]; end
        endcase
        if (!with_data(other[4:0])) other[127:64] = '0;
        other[62] = ^other[61:0];
        other[63] = ^other[127:64];
    endfunction

    // header of a message from the other adapter
    function automatic logic [63:0] head(input logic [4:0] op, input logic [7:0] code, input logic [7:0] sub, input logic [63:0] data);
        head        = '0;
        head[4:0]   = op; head[21:14] = code; head[31:29] = 3'b001; head[39:32] = sub; head[58:56] = 3'b101;
        head[62]    = ^head[61:0];
        head[63]    = ^data;
    endfunction
    localparam logic [63:0] LOST [3] = '{64'h1, 64'h4, 64'h8};  // one of these bits wrong, and 11011 is not a packet with data

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            words.delete(); theirs.delete(); mine.delete(); left = 0;
            m_vld <= 1'b0; m_crd <= 1'b0; n <= '0;
        end else if (on) begin
            if (phy_vld) words.push_back(phy);
            if (late) mine.push_back({64'd0, head(5'b10010, 8'h04, 8'h01, '0)});
            if (ask)  mine.push_back({64'd0, head(5'b10010, what[15:8], what[7:0], '0)});
            if (fake) begin
                automatic logic [63:0] req  = head(5'b10010, 8'h03, 8'h01, '0);
                automatic logic [63:0] more = head(5'b11011, 8'h02, 8'h00, req);
                mine.push_back({64'd0, head(5'b11011, 8'h02, 8'h00, fake2 ? more : req) ^ LOST[$urandom_range(2)]});
                if (fake2) mine.push_back({more, more});
                mine.push_back({64'd0, req});
            end
            if (left == 0) begin
                size = words.size() == 0 ? 0 : with_data(words[0][4:0]) ? 4 : 2;
                if (mine.size() != 0) begin
                    pkt  = mine.pop_front();
                    left = with_data(pkt[4:0]) ? 4 : 2;
                    theirs.push_back(1'b0);
                end else if (alien && $urandom_range(7) == 0) begin
                    pkt  = other();
                    left = with_data(pkt[4:0]) ? 4 : 2;
                    theirs.push_back(1'b0);
                    n <= n + 1;
                end else if (size != 0 && words.size() >= size) begin
                    for (int i = 0; i < size; i++) pkt[32 * i +: 32] = words.pop_front();
                    left = size;
                    theirs.push_back(1'b1);
                end
            end
            m_vld <= left != 0;
            if (left != 0) begin
                m_cfg <= pkt[31:0];
                pkt   = pkt >> 32;
                left--;
            end
            m_crd <= 1'b0;
            if (cfg_crd) begin
                assert (theirs.size() != 0) else $error("the adapter gives back a credit it does not have");
                m_crd <= theirs.pop_front();
            end
        end
endmodule

// Every flit accepted has to come out exactly once, in order, with the same 250 bytes; one counts only if no cancel
// follows it.
module adapter_score (
    input  wire          clk, rst_n,
    input  wire  [31:0]  now,                   // cycle
    input  wire          acc_v,
    input  wire  [2047:0] acc_d,
    input  wire          out_v,
    input  wire  [2047:0] out_d,
    input  wire          out_c,
    input  wire          lat_clr,
    output logic [31:0]  n_good, n_bad, n_gone, n_cancel,   // the next one; wrong, twice or too early; missing; cancelled
    output logic [31:0]  lat_min, lat_max, lat_sum
);
    typedef struct {logic [1999:0] p; int t;} item_t;
    item_t         q [$];                       // on the way
    logic [1999:0] got;
    logic          shown;                       // a flit was on the FDI in the cycle before
    int            shown_t;
    function automatic logic [1999:0] useful(input logic [2047:0] f);
        return {f[2031:1024], f[1007:16]};
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            q.delete();
            shown <= 1'b0; n_good <= '0; n_bad <= '0; n_gone <= '0; n_cancel <= '0; lat_min <= '1; lat_max <= '0; lat_sum <= '0;
        end else begin
            shown   <= out_v;
            got     <= useful(out_d);
            shown_t <= int'(now);
            if (acc_v) q.push_back('{useful(acc_d), int'(now)});
            if (lat_clr) begin lat_min <= '1; lat_max <= '0; lat_sum <= '0; end
            if (shown && out_c) n_cancel <= n_cancel + 1;
            if (shown && !out_c) begin
                if (q.size() != 0 && q[0].p == got) begin
                    automatic item_t i = q.pop_front();
                    automatic int    l = shown_t - i.t;
                    n_good <= n_good + 1;
                    if (!lat_clr) begin
                        lat_sum <= lat_sum + 32'(l);
                        if (32'(l) < lat_min) lat_min <= 32'(l);
                        if (32'(l) > lat_max) lat_max <= 32'(l);
                    end
                end else begin                  // if it is a later one, those before it are missing
                    automatic int k = 0;
                    n_bad <= n_bad + 1;
                    for (int i = 1; i < q.size() && i < 20; i++) if (k == 0 && q[i].p == got) k = i;
                    if (k != 0) begin
                        for (int i = 0; i <= k; i++) void'(q.pop_front());
                        n_gone <= n_gone + 32'(k);
                    end
                end
            end
        end
endmodule
`default_nettype wire
