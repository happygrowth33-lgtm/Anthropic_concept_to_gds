// ucie_adapter_wrap: adapter with its retry buffer. For simulation and as the pattern for the
// module in which the RAM macro is put beside the hardened ucie_adapter.
`default_nettype none
module ucie_adapter_wrap
    import ucie_adapter_pkg::*;
#(
    parameter int   RETRY_LG      = 6,
    parameter int   ACK_FLITS     = 8,
    parameter int   ACK_CYCLES    = 16,
    parameter int   REPLAY_TMO    = 375,
    parameter int   REPLAY_TRIES  = 4,
    parameter int   RETRAIN_TRIES = 1,
    parameter int   SB_REPEAT     = 1_000_000,
    parameter int   SB_HOLD       = 4_000_000,
    parameter int   SB_LIMIT      = 8_000_000,
    parameter logic NUM_IN_CRC    = 1'b1,
    parameter int   CNT_W         = 48
) (
    input  wire              clk,
    input  wire              rst_n,
    // FDI
    input  wire              lp_valid, lp_irdy,
    input  wire  [2047:0]    lp_data,
    output logic             pl_trdy, pl_valid,
    output logic [2047:0]    pl_data,
    output logic             pl_flit_cancel,
    input  wire  [3:0]       lp_state_req,
    output logic [3:0]       pl_state_sts,
    output logic             pl_stallreq,
    input  wire              lp_stallack,
    output logic             pl_inband_pres, pl_clk_req,
    input  wire              lp_clk_ack, lp_wake_req,
    output logic             pl_wake_ack, pl_rx_active_req,
    input  wire              lp_rx_active_sts, lp_linkerror,
    // RDI
    output logic             r_lp_valid, r_lp_irdy,
    output logic [2047:0]    r_lp_data,
    input  wire              r_pl_trdy, r_pl_valid,
    input  wire  [2047:0]    r_pl_data,
    input  wire              r_pl_error,
    output logic [3:0]       r_lp_state_req,
    input  wire  [3:0]       r_pl_state_sts,
    input  wire              r_pl_stallreq,
    output logic             r_lp_stallack,
    input  wire              r_pl_inband_pres, r_pl_clk_req,
    output logic             r_lp_clk_ack, r_lp_wake_req,
    input  wire              r_pl_wake_ack,
    output logic             r_lp_linkerror,
    input  wire              r_pl_trainerror,
    output logic [31:0]      r_lp_cfg,
    output logic             r_lp_cfg_vld,
    input  wire              r_pl_cfg_crd,
    input  wire  [31:0]      r_pl_cfg,
    input  wire              r_pl_cfg_vld,
    output logic             r_lp_cfg_crd,
    // for software
    output logic [2:0]       err_cause,
    output logic             num_mode,
    output logic [CNT_W-1:0] n_tx_flits, n_rx_flits, n_replays, n_repeated, n_nops,
    output logic [CNT_W-1:0] n_crc_err, n_seq_err, n_idle, n_retrains, n_sb_err
);
    logic                ram_we, ram_re;
    logic [RETRY_LG-1:0] ram_waddr, ram_raddr;
    logic [KEEP_W-1:0]   ram_wdata, ram_rdata;

    ucie_adapter #(
        .RETRY_LG(RETRY_LG), .ACK_FLITS(ACK_FLITS), .ACK_CYCLES(ACK_CYCLES), .REPLAY_TMO(REPLAY_TMO),
        .REPLAY_TRIES(REPLAY_TRIES), .RETRAIN_TRIES(RETRAIN_TRIES), .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD),
        .SB_LIMIT(SB_LIMIT), .NUM_IN_CRC(NUM_IN_CRC), .CNT_W(CNT_W)
    ) u_adapter (.*);

    ram_1r1w #(.AW(RETRY_LG), .DW(KEEP_W)) u_retry (
        .clk, .we(ram_we), .waddr(ram_waddr), .wdata(ram_wdata), .re(ram_re), .raddr(ram_raddr), .rdata(ram_rdata)
    );
endmodule
`default_nettype wire
