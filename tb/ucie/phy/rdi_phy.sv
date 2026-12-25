// rdi_phy: two logical PHYs and the lanes between them with the name and the ports of the behavioural
// rdi_model of the adapter's bench. Compiled in its place, the adapter's bench, and with d2d_adapter.sv the
// benches of the link as well, run on RTL down to the lanes.
//
// The lanes get a random bit offset, random skews and BROKEN dead data lanes per direction at every reset, other
// offsets and skews after the change of the rate. Of the conditions of the model there are those that
// wires can cause: cfg_err and cfg_sb_err as rates of wrong bits that hurt this share of the flits and packets,
// cfg_stuck, and do_retrain, which disturbs the valid lane until the PHY trains again. The others do nothing.
`default_nettype none
module rdi_model #(
    parameter int TRAIN    = 48,                    // of the behavioural model, not used
    parameter int PLAN_LG  = 17,                    // same
    parameter int DLY      = 3,
    parameter int BROKEN   = 1,
    parameter int TO_LG    = 16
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

    input  wire  [1:0]         lp_valid,
    input  wire  [1:0]         lp_irdy,
    input  wire  [1:0][2047:0] lp_data,
    output logic [1:0]         pl_trdy,
    output logic [1:0]         pl_valid,
    output logic [1:0][2047:0] pl_data,
    output logic [1:0]         pl_error,
    input  wire  [1:0][3:0]    lp_state_req,
    output logic [1:0][3:0]    pl_state_sts,
    output logic [1:0]         pl_inband_pres,
    input  wire  [1:0]         lp_linkerror,
    output logic [1:0]         pl_trainerror,
    output logic [1:0]         pl_stallreq,
    input  wire  [1:0]         lp_stallack,
    output logic [1:0]         pl_clk_req,
    input  wire  [1:0]         lp_clk_ack,
    input  wire  [1:0]         lp_wake_req,
    output logic [1:0]         pl_wake_ack,
    input  wire  [1:0][31:0]   lp_cfg,
    input  wire  [1:0]         lp_cfg_vld,
    output logic [1:0]         pl_cfg_crd,
    output logic [1:0][31:0]   pl_cfg,
    output logic [1:0]         pl_cfg_vld,
    input  wire  [1:0]         lp_cfg_crd,

    output logic [31:0]        n_sent [2],          // flits taken, by direction
    output logic [31:0]        n_hurt [2],          // of these arrived wrong
    output logic [31:0]        n_trains,
    output logic [31:0]        n_sb_hurt
);
    logic [1:0][63:0][31:0] tx_data, rx_data;
    logic [1:0][31:0]       tx_vld, rx_vld;
    logic [1:0][3:0][31:0]  tx_red, rx_red;
    logic [1:0][68:0]       afe_ok;
    logic [1:0][1:0]        afe_step;
    logic [1:0]             tx_en, rx_clk, sb_td, sb_te, sb_rd, sb_re, afe_req, afe_ack, fast;
    logic [1:0][7:0]        trains;
    logic [1:0][15:0]       sb_errs;
    assign n_trains  = 32'(trains[0]);
    assign n_sb_hurt = 32'(sb_errs[0]) + 32'(sb_errs[1]);

    // bits between two errors, so that `share` / 2**32 of the units of n bits are hurt
    function automatic logic [31:0] apart(input logic [31:0] share, input int n);
        apart = share == 0 ? 32'd0 : 32'(min64(64'h4000_0000, (64'(n) << 32) / 64'(share)));
    endfunction
    function automatic logic [63:0] min64(input logic [63:0] a, input logic [63:0] b);
        min64 = a < b ? a : b;
    endfunction

    for (genvar i = 0; i < 2; i++) begin : g_die
        ucie_logphy #(.TO_LG(TO_LG)) u_phy (
            .clk, .rst_n, .lp_irdy(lp_irdy[i]), .lp_valid(lp_valid[i]), .lp_data(lp_data[i]), .pl_trdy(pl_trdy[i]),
            .pl_valid(pl_valid[i]), .pl_data(pl_data[i]), .pl_error(pl_error[i]), .lp_state_req(lp_state_req[i]),
            .pl_state_sts(pl_state_sts[i]), .pl_inband_pres(pl_inband_pres[i]), .lp_linkerror(lp_linkerror[i]),
            .pl_trainerror(pl_trainerror[i]), .pl_stallreq(pl_stallreq[i]), .lp_stallack(lp_stallack[i]), .pl_clk_req(pl_clk_req[i]),
            .lp_clk_ack(lp_clk_ack[i]), .lp_wake_req(lp_wake_req[i]), .pl_wake_ack(pl_wake_ack[i]), .lp_cfg(lp_cfg[i]),
            .lp_cfg_vld(lp_cfg_vld[i]), .pl_cfg_crd(pl_cfg_crd[i]), .pl_cfg(pl_cfg[i]), .pl_cfg_vld(pl_cfg_vld[i]), .lp_cfg_crd(lp_cfg_crd[i]),
            .tx_data(tx_data[i]), .tx_vld(tx_vld[i]), .tx_red(tx_red[i]), .tx_en(tx_en[i]), .rx_clk(rx_clk[i]), .rx_data(rx_data[i]),
            .rx_vld(rx_vld[i]), .rx_red(rx_red[i]), .sb_tx_data(sb_td[i]), .sb_tx_clk_en(sb_te[i]), .sb_rx_data(sb_rd[i]),
            .sb_rx_clk_en(sb_re[i]), .afe_req(afe_req[i]), .afe_step(afe_step[i]), .afe_ack(afe_ack[i]), .afe_ok(afe_ok[i]),
            .o_ltsm(), .o_tx_map(), .o_retrains(trains[i]), .o_frame_errs(), .o_sb_errs(sb_errs[i]));
        afe_model u_afe (.clk, .rst_n, .afe_req(afe_req[i]), .afe_step(afe_step[i]), .afe_ack(afe_ack[i]), .afe_ok(afe_ok[i]),
                         .cycles(16'd20), .good('1), .fast(fast[i]));

        // the lanes that arrive at this die; its clock comes in phase or half a cycle late
        logic [1:0][4:0]       offset;
        logic [1:0][68:0][4:0] skew;
        logic [68:0]           broken, dead, noise;
        logic                  disturb;
        always_ff @(negedge rst_n) begin
            broken = '0;
            while ($countones(broken) != BROKEN) broken[$urandom_range(63)] = 1'b1;
            noise = 69'({$urandom(), $urandom(), $urandom()});
            for (int r = 0; r < 2; r++) begin
                offset[r] = 5'($urandom());
                for (int l = 0; l < 69; l++) skew[r][l] = l == 68 ? 5'd8 : 5'($urandom_range(16));
            end
        end
        assign dead = broken | (69'(cfg_stuck[1-i]) << cfg_stuck_lane);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)          disturb <= 1'b0;
            else if (do_retrain) disturb <= 1'b1;
            else if (pl_state_sts[i] != 4'h1) disturb <= 1'b0;
        lane_model #(.DLY(DLY)) u_lanes (
            .rst_n, .tx_clk(clk), .tx_data(tx_data[1-i]), .tx_vld(tx_vld[1-i]), .tx_red(tx_red[1-i]), .tx_en(tx_en[1-i]),
            .sb_tx_data(sb_td[1-i]), .sb_tx_clk_en(sb_te[1-i]), .rx_clk_i(i == 0 ? clk : !clk), .rx_clk_o(rx_clk[i]), .rx_data(rx_data[i]),
            .rx_vld(rx_vld[i]), .rx_red(rx_red[i]), .clk, .sb_rx_data(sb_rd[i]), .sb_rx_clk_en(sb_re[i]),
            .offset(offset[fast[1-i]]), .skew(skew[fast[1-i]]), .dead, .dead_val(noise), .mean(apart(cfg_err[1-i], 2048)),
            .flip(69'(disturb) << 68), .flip_ui(32'h10), .sb_mean(apart(cfg_sb_err, 128)), .sb_flip(1'b0));

        logic [2047:0] way [$];                     // flits on the way to this die
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                n_sent[1-i] <= '0;
                n_hurt[1-i] <= '0;
                way.delete();
            end else begin
                if (lp_valid[1-i] && lp_irdy[1-i] && pl_trdy[1-i]) begin
                    n_sent[1-i] <= n_sent[1-i] + 1;
                    way.push_back(lp_data[1-i]);
                end
                if (pl_valid[i] && way.size() != 0) begin
                    if (way[0] != pl_data[i]) n_hurt[1-i] <= n_hurt[1-i] + 1;
                    void'(way.pop_front());
                end
            end
    end
endmodule
`default_nettype wire
