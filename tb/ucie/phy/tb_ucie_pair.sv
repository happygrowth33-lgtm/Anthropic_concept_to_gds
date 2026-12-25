// tb_ucie_pair: two logical PHYs and the lanes between them. Index 0 and 1 are the dies; a condition of
// the lanes carries the number of the die that receives. The bench drives all clocks: clk of each die, and
// rx_clk, the forwarded clock as it arrives at that die.
`default_nettype none
module tb_ucie_pair #(
    parameter int SKEW     = 8,
    parameter int RETRY_LG = 13,
    parameter int TO_LG    = 15,                    // a training that hangs must not take long here
    parameter int DLY      = 3
) (
    input  wire          clk_0,
    input  wire          clk_1,
    input  wire          rx_clk_0,
    input  wire          rx_clk_1,
    input  wire          rst_n_0,
    input  wire          rst_n_1,
    // RDI
    input  wire          lp_irdy [2],
    input  wire          lp_valid [2],
    input  wire [2047:0] lp_data [2],
    output wire          pl_trdy [2],
    output wire          pl_valid [2],
    output wire [2047:0] pl_data [2],
    output wire          pl_error [2],
    input  wire [3:0]    lp_state_req [2],
    output wire [3:0]    pl_state_sts [2],
    output wire          pl_inband_pres [2],
    input  wire          lp_linkerror [2],
    output wire          pl_trainerror [2],
    output wire          pl_stallreq [2],
    input  wire          lp_stallack [2],
    output wire          pl_clk_req [2],
    input  wire          lp_clk_ack [2],
    input  wire          lp_wake_req [2],
    output wire          pl_wake_ack [2],
    input  wire [31:0]   lp_cfg [2],
    input  wire          lp_cfg_vld [2],
    output wire          pl_cfg_crd [2],
    output wire [31:0]   pl_cfg [2],
    output wire          pl_cfg_vld [2],
    input  wire          lp_cfg_crd [2],
    output wire [4:0]    ltsm [2],
    output wire [31:0]   tx_map [2],
    output wire [7:0]    retrains [2],
    output wire [15:0]   frame_errs [2],
    output wire [15:0]   sb_errs [2],
    output int           sb_groups [2],             // groups of 64 bits that have arrived on the sideband
    output wire          sb_bit [2],                // what this die sends there
    output wire          sb_en [2],
    // conditions; offset and skew before and after the change to the full rate
    input  wire [4:0]    offset [2],
    input  wire [4:0]    offset_fast [2],
    input  wire [344:0]  skew [2],
    input  wire [344:0]  skew_fast [2],
    input  wire [68:0]   dead [2],
    input  wire [68:0]   dead_val [2],
    input  wire [31:0]   mean [2],
    input  wire [68:0]   flip [2],
    input  wire [31:0]   flip_ui [2],
    input  wire [31:0]   sb_mean [2],
    input  wire          sb_flip [2],
    input  wire [15:0]   afe_cycles [2],
    input  wire [68:0]   afe_good [2]
);
    wire [1:0] clk   = {clk_1, clk_0};
    wire [1:0] rx_i  = {rx_clk_1, rx_clk_0};
    wire [1:0] rst_n = {rst_n_1, rst_n_0};

    logic [63:0][31:0] tx_data [2], rx_data [2];
    logic [31:0]       tx_vld [2], rx_vld [2];
    logic [3:0][31:0]  tx_red [2], rx_red [2];
    logic [68:0]       afe_ok [2];
    logic [1:0]        afe_step [2];
    logic [1:0]        tx_en, rx_clk, sb_td, sb_te, sb_rd, sb_re, afe_req, afe_ack, fast;

    for (genvar i = 0; i < 2; i++) begin : g_die
        ucie_logphy #(.SKEW(SKEW), .RETRY_LG(RETRY_LG), .TO_LG(TO_LG)) u_phy (
            .clk(clk[i]), .rst_n(rst_n[i]),
            .lp_irdy(lp_irdy[i]), .lp_valid(lp_valid[i]), .lp_data(lp_data[i]), .pl_trdy(pl_trdy[i]),
            .pl_valid(pl_valid[i]), .pl_data(pl_data[i]), .pl_error(pl_error[i]),
            .lp_state_req(lp_state_req[i]), .pl_state_sts(pl_state_sts[i]), .pl_inband_pres(pl_inband_pres[i]),
            .lp_linkerror(lp_linkerror[i]), .pl_trainerror(pl_trainerror[i]), .pl_stallreq(pl_stallreq[i]),
            .lp_stallack(lp_stallack[i]), .pl_clk_req(pl_clk_req[i]), .lp_clk_ack(lp_clk_ack[i]),
            .lp_wake_req(lp_wake_req[i]), .pl_wake_ack(pl_wake_ack[i]),
            .lp_cfg(lp_cfg[i]), .lp_cfg_vld(lp_cfg_vld[i]), .pl_cfg_crd(pl_cfg_crd[i]),
            .pl_cfg(pl_cfg[i]), .pl_cfg_vld(pl_cfg_vld[i]), .lp_cfg_crd(lp_cfg_crd[i]),
            .tx_data(tx_data[i]), .tx_vld(tx_vld[i]), .tx_red(tx_red[i]), .tx_en(tx_en[i]),
            .rx_clk(rx_clk[i]), .rx_data(rx_data[i]), .rx_vld(rx_vld[i]), .rx_red(rx_red[i]),
            .sb_tx_data(sb_td[i]), .sb_tx_clk_en(sb_te[i]), .sb_rx_data(sb_rd[i]), .sb_rx_clk_en(sb_re[i]),
            .afe_req(afe_req[i]), .afe_step(afe_step[i]), .afe_ack(afe_ack[i]), .afe_ok(afe_ok[i]),
            .o_ltsm(ltsm[i]), .o_tx_map(tx_map[i]), .o_retrains(retrains[i]), .o_frame_errs(frame_errs[i]),
            .o_sb_errs(sb_errs[i]));
        afe_model u_afe (
            .clk(clk[i]), .rst_n(rst_n[i]), .afe_req(afe_req[i]), .afe_step(afe_step[i]), .afe_ack(afe_ack[i]),
            .afe_ok(afe_ok[i]), .cycles(afe_cycles[i]), .good(afe_good[i]), .fast(fast[i]));
        // from the other die to this one
        lane_model #(.DLY(DLY)) u_lanes (
            .rst_n(&rst_n), .tx_clk(clk[1-i]), .tx_data(tx_data[1-i]), .tx_vld(tx_vld[1-i]), .tx_red(tx_red[1-i]),
            .tx_en(tx_en[1-i]), .sb_tx_data(sb_td[1-i]), .sb_tx_clk_en(sb_te[1-i]),
            .rx_clk_i(rx_i[i]), .rx_clk_o(rx_clk[i]), .rx_data(rx_data[i]), .rx_vld(rx_vld[i]), .rx_red(rx_red[i]),
            .clk(clk[i]), .sb_rx_data(sb_rd[i]), .sb_rx_clk_en(sb_re[i]),
            .offset(fast[i] ? offset_fast[i] : offset[i]), .skew(fast[i] ? skew_fast[i] : skew[i]),
            .dead(dead[i]), .dead_val(dead_val[i]), .mean(mean[i]), .flip(flip[i]), .flip_ui(flip_ui[i]),
            .sb_mean(sb_mean[i]), .sb_flip(sb_flip[i]));

        assign sb_bit[i] = sb_td[i];
        assign sb_en[i]  = sb_te[i];
        int sb_bits, sb_idle;
        assign sb_groups[i] = sb_bits / 64;
        always_ff @(posedge clk[i] or negedge rst_n[i])
            if (!rst_n[i])               {sb_bits, sb_idle} <= '0;
            else if (sb_re[i])           begin sb_bits <= sb_bits + 1; sb_idle <= 0; end
            else if (sb_idle == 20)      sb_bits <= (sb_bits + 63) / 64 * 64;
            else                         sb_idle <= sb_idle + 1;

        // ---------------------------------------------------------------- rules of the RDI, from the first reset on
        bit   seen;
        logic off;
        always_ff @(negedge rst_n[i]) seen <= 1'b1;
        assign off = !rst_n[i] || !seen;
        logic pv;
        logic [3:0] sts;
        assign pv  = pl_valid[i];
        assign sts = pl_state_sts[i];
        a_trdy:   assert property (@(posedge clk[i]) disable iff (off) pl_trdy[i] |-> sts == 4'h1);
        a_valid:  assert property (@(posedge clk[i]) disable iff (off) pv |-> sts == 4'h1);
        a_frame:  assert property (@(posedge clk[i]) disable iff (off) pl_error[i] |-> pv);
        a_states: assert property (@(posedge clk[i]) disable iff (off) sts inside {4'h0, 4'h1, 4'hA, 4'hB});
        a_active: assert property (@(posedge clk[i]) disable iff (off) $rose(sts == 4'h1) |-> $past(sts) inside {4'h0, 4'hB}
                                   && pl_inband_pres[i] && !pl_stallreq[i]);
        a_leave:  assert property (@(posedge clk[i]) disable iff (off) $fell(sts == 4'h1) && sts != 4'hA
                                   |-> sts == 4'hB && $past(pl_stallreq[i]) && $past(lp_stallack[i]));
        a_error:  assert property (@(posedge clk[i]) disable iff (off) sts == 4'hA |=> sts == 4'hA);
        a_stall:  assert property (@(posedge clk[i]) disable iff (off) $fell(pl_stallreq[i]) |-> sts != 4'h1);
        // no words on the lanes outside of Active and of the states that need the pattern, three cycles after them
        logic quiet;
        assign quiet = sts != 4'h1 && !(ltsm[i] inside {5'h05, 5'h07, 5'h0D, 5'h13, 5'h14});
        a_silent: assert property (@(posedge clk[i]) disable iff (off)
                                   quiet && $past(quiet) && $past(quiet, 2) && $past(quiet, 3) |-> tx_vld[i] == '0);
    end
endmodule
`default_nettype wire
