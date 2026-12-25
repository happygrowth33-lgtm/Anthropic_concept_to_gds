// The module d2d_model of tb/link once more, same name and ports, but with the real adapters in it: two
// ucie_adapter_wrap and the behavioural PHY between them. run.py link puts it in the place of
// tb/link/d2d_model.sv, so that the tests of the protocol layer run through the adapters.
//
// cfg_lat counts from FDI to FDI as in the model; 3 of these cycles are the adapters. cfg_err breaks
// flits in every way the PHY model knows; with MORE set a quarter as many vanish and an eighth come twice.
// cfg_lost, the state that newer models show after do_linkerror, has no effect: an adapter shows LinkError. cfg_late and cfg_fill have none either.
`default_nettype none
module d2d_model #(
    parameter int RETRY_LG = 6,
    parameter int MORE     = 1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [7:0]          cfg_lat,
    input  wire  [31:0]         cfg_err,
    input  wire  [9:0]          cfg_trdy_pm,
    input  wire  [7:0]          cfg_skew,
    input  wire                 do_retrain,
    input  wire                 do_linkerror,
    input  wire  [3:0]          cfg_lost = 4'hA,
    input  wire                 cfg_late = 1'b1,    // for the model only: which side comes up later (here side 1), and empty flits in idle cycles
    input  wire                 cfg_fill = 1'b0,

    input  wire  [1:0]          lp_valid,
    input  wire  [1:0]          lp_irdy,
    input  wire  [1:0][2047:0]  lp_data,
    input  wire  [1:0]          lp_stallack,
    input  wire  [1:0][3:0]     lp_state_req,
    input  wire  [1:0]          lp_wake_req,
    input  wire  [1:0]          lp_clk_ack,
    input  wire  [1:0]          lp_rx_active_sts,
    input  wire  [1:0]          lp_linkerror,
    output logic [1:0]          pl_valid,
    output logic [1:0][2047:0]  pl_data,
    output logic [1:0]          pl_flit_cancel,
    output logic [1:0]          pl_trdy,
    output logic [1:0]          pl_stallreq,
    output logic [1:0][3:0]     pl_state_sts,
    output logic [1:0]          pl_inband_pres,
    output logic [1:0]          pl_clk_req,
    output logic [1:0]          pl_wake_ack,
    output logic [1:0]          pl_rx_active_req,

    output logic [31:0]         n_flits [2],
    output logic [31:0]         n_replays [2],
    output logic                active
);
    logic [1:0]          r_lp_valid, r_lp_irdy, r_pl_trdy, r_pl_valid, r_pl_error, r_pl_stallreq, r_lp_stallack, r_pl_inband_pres,
                         r_pl_clk_req, r_lp_clk_ack, r_lp_wake_req, r_pl_wake_ack, r_lp_linkerror, r_pl_trainerror,
                         r_lp_cfg_vld, r_pl_cfg_crd, r_pl_cfg_vld, r_lp_cfg_crd;
    logic [1:0][2047:0]  r_lp_data, r_pl_data;
    logic [1:0][3:0]     r_lp_state_req, r_pl_state_sts;
    logic [1:0][31:0]    r_lp_cfg, r_pl_cfg;
    logic [1:0][47:0]    tx, rep;
    assign active = pl_state_sts == {2{4'h1}};

    for (genvar s = 0; s < 2; s++) begin : side
        ucie_adapter_wrap #(.RETRY_LG(RETRY_LG)) u_dut (
            .clk, .rst_n,
            .lp_valid(lp_valid[s]), .lp_irdy(lp_irdy[s]), .lp_data(lp_data[s]), .pl_trdy(pl_trdy[s]), .pl_valid(pl_valid[s]),
            .pl_data(pl_data[s]), .pl_flit_cancel(pl_flit_cancel[s]), .lp_state_req(lp_state_req[s]), .pl_state_sts(pl_state_sts[s]),
            .pl_stallreq(pl_stallreq[s]), .lp_stallack(lp_stallack[s]), .pl_inband_pres(pl_inband_pres[s]), .pl_clk_req(pl_clk_req[s]),
            .lp_clk_ack(lp_clk_ack[s]), .lp_wake_req(lp_wake_req[s]), .pl_wake_ack(pl_wake_ack[s]), .pl_rx_active_req(pl_rx_active_req[s]),
            .lp_rx_active_sts(lp_rx_active_sts[s]), .lp_linkerror(lp_linkerror[s]),
            .r_lp_valid(r_lp_valid[s]), .r_lp_irdy(r_lp_irdy[s]), .r_lp_data(r_lp_data[s]), .r_pl_trdy(r_pl_trdy[s]),
            .r_pl_valid(r_pl_valid[s]), .r_pl_data(r_pl_data[s]), .r_pl_error(r_pl_error[s]), .r_lp_state_req(r_lp_state_req[s]),
            .r_pl_state_sts(r_pl_state_sts[s]), .r_pl_stallreq(r_pl_stallreq[s]), .r_lp_stallack(r_lp_stallack[s]),
            .r_pl_inband_pres(r_pl_inband_pres[s]), .r_pl_clk_req(r_pl_clk_req[s]), .r_lp_clk_ack(r_lp_clk_ack[s]),
            .r_lp_wake_req(r_lp_wake_req[s]), .r_pl_wake_ack(r_pl_wake_ack[s]), .r_lp_linkerror(r_lp_linkerror[s]),
            .r_pl_trainerror(r_pl_trainerror[s]), .r_lp_cfg(r_lp_cfg[s]), .r_lp_cfg_vld(r_lp_cfg_vld[s]), .r_pl_cfg_crd(r_pl_cfg_crd[s]),
            .r_pl_cfg(r_pl_cfg[s]), .r_pl_cfg_vld(r_pl_cfg_vld[s]), .r_lp_cfg_crd(r_lp_cfg_crd[s]),
            .err_cause(), .num_mode(), .n_tx_flits(tx[s]), .n_rx_flits(), .n_replays(rep[s]), .n_repeated(), .n_nops(), .n_crc_err(),
            .n_seq_err(), .n_idle(), .n_retrains(), .n_sb_err()
        );
        assign n_flits[s]   = tx[s][31:0];
        assign n_replays[s] = rep[s][31:0];
        fdi_rules u_fdi_rules (
            .clk, .rst_n, .lp_valid(lp_valid[s]), .lp_irdy(lp_irdy[s]), .lp_data(lp_data[s]), .pl_trdy(pl_trdy[s]), .pl_valid(pl_valid[s]),
            .pl_flit_cancel(pl_flit_cancel[s]), .lp_state_req(lp_state_req[s]), .pl_state_sts(pl_state_sts[s]), .pl_stallreq(pl_stallreq[s]),
            .lp_stallack(lp_stallack[s]), .pl_rx_active_req(pl_rx_active_req[s]), .lp_rx_active_sts(lp_rx_active_sts[s]));
        rdi_rules u_rdi_rules (
            .clk, .rst_n, .lp_valid(r_lp_valid[s]), .lp_irdy(r_lp_irdy[s]), .lp_data(r_lp_data[s]), .pl_trdy(r_pl_trdy[s]),
            .lp_state_req(r_lp_state_req[s]), .pl_state_sts(r_pl_state_sts[s]), .pl_stallreq(r_pl_stallreq[s]), .lp_stallack(r_lp_stallack[s]),
            .lp_cfg_vld(r_lp_cfg_vld[s]), .pl_cfg_vld(r_pl_cfg_vld[s]), .lp_cfg_crd(r_lp_cfg_crd[s]), .pl_cfg(r_pl_cfg[s]));
    end

    logic [31:0] ps [2], ph [2];
    rdi_model #(.PLAN_LG(1)) u_phy (
        .clk, .rst_n, .cfg_lat(cfg_lat > 8'd4 ? cfg_lat - 8'd3 : 8'd1), .cfg_sb_lat(16'd120), .cfg_trdy_pm, .cfg_skew, .cfg_cut(1'b0),
        .cfg_err({2{cfg_err}}), .cfg_lose(MORE != 0 ? {2{cfg_err >> 2}} : '0), .cfg_twice(MORE != 0 ? {2{cfg_err >> 3}} : '0), .cfg_frame('0),
        .cfg_kinds('1), .cfg_stuck('0), .cfg_stuck_lane('0), .cfg_sb_lose('0), .cfg_sb_err('0), .do_retrain, .do_stall(1'b0), .do_linkerror,
        .plan_on(1'b0),
        .lp_valid(r_lp_valid), .lp_irdy(r_lp_irdy), .lp_data(r_lp_data), .pl_trdy(r_pl_trdy), .pl_valid(r_pl_valid), .pl_data(r_pl_data),
        .pl_error(r_pl_error), .lp_state_req(r_lp_state_req), .pl_state_sts(r_pl_state_sts), .pl_inband_pres(r_pl_inband_pres),
        .lp_linkerror(r_lp_linkerror), .pl_trainerror(r_pl_trainerror), .pl_stallreq(r_pl_stallreq), .lp_stallack(r_lp_stallack),
        .pl_clk_req(r_pl_clk_req), .lp_clk_ack(r_lp_clk_ack), .lp_wake_req(r_lp_wake_req), .pl_wake_ack(r_pl_wake_ack),
        .lp_cfg(r_lp_cfg), .lp_cfg_vld(r_lp_cfg_vld), .pl_cfg_crd(r_pl_cfg_crd), .pl_cfg(r_pl_cfg), .pl_cfg_vld(r_pl_cfg_vld),
        .lp_cfg_crd(r_lp_cfg_crd), .n_sent(ps), .n_hurt(ph), .n_trains(), .n_sb_hurt()
    );
endmodule
`default_nettype wire
