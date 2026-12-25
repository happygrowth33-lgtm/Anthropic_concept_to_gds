// ucie_logphy: logical PHY of one UCIe-A x64 module, between the RDI and the front end.
//
// Main band: one flit of 256 bytes per cycle and direction, 32 bits per lane and cycle of 1 GHz,
// 32 GT/s. The transmitter has one register between RDI and lanes, the receiver the write side of
// a FIFO in rx_clk and its read side in clk, see ucie_logphy_rx.
// Sideband: a bit at a time with an enable, in clk; the front end moves it to and from 800 MHz.
// afe_*: every analog step of the training is one request (four-phase handshake); afe_ok says
// which receivers came through it, in the order valid lane, spare lanes, data lanes.
//
// Training starts by itself after reset. No flit is lost by a retrain that nobody forces with
// broken lanes: both senders stop at the stall handshake and everything on the way is delivered.
`default_nettype none
module ucie_logphy
    import ucie_phy_pkg::*;
#(
    parameter int SKEW     = 8,                     // UI a data lane may be earlier or later than valid
    parameter int FIFO_LG  = 2,
    parameter int RETRY_LG = 13,                    // see ucie_logphy_ltsm
    parameter int TO_LG    = 16,
    parameter int T_RESET  = 512,
    parameter int TRIES    = 4
) (
    input  wire              clk,
    input  wire              rst_n,
    // RDI
    input  wire              lp_irdy,
    input  wire              lp_valid,
    input  wire [FLIT_W-1:0] lp_data,
    output logic             pl_trdy,
    output logic             pl_valid,
    output logic [FLIT_W-1:0] pl_data,
    output logic             pl_error,              // framing error in this flit, never without pl_valid
    input  wire [3:0]        lp_state_req,
    output logic [3:0]       pl_state_sts,
    output logic             pl_inband_pres,
    input  wire              lp_linkerror,
    output logic             pl_trainerror,
    output logic             pl_stallreq,
    input  wire              lp_stallack,
    output logic             pl_clk_req,
    input  wire              lp_clk_ack,
    input  wire              lp_wake_req,
    output logic             pl_wake_ack,
    input  wire [31:0]       lp_cfg,                // packets of the adapter for the other die
    input  wire              lp_cfg_vld,
    output logic             pl_cfg_crd,            // one of them has left
    output logic [31:0]      pl_cfg,                // packets from the other die
    output logic             pl_cfg_vld,
    input  wire              lp_cfg_crd,            // the adapter has room for one more
    // main band
    output block_t           tx_data,
    output word_t            tx_vld,
    output logic [REDS-1:0][UI-1:0] tx_red,
    output logic             tx_en,                 // drivers and forwarded clock on
    input  wire              rx_clk,
    input  wire block_t      rx_data,
    input  wire word_t       rx_vld,
    input  wire [REDS-1:0][UI-1:0] rx_red,
    // sideband
    output logic             sb_tx_data,
    output logic             sb_tx_clk_en,
    input  wire              sb_rx_data,
    input  wire              sb_rx_clk_en,
    // front end
    output logic             afe_req,
    output logic [1:0]       afe_step,
    input  wire              afe_ack,
    input  wire [AFE_W-1:0]  afe_ok,
    // for software
    output logic [4:0]       o_ltsm,                // training state, numbers of UCIe
    output map_t             o_tx_map,              // lanes that spare lanes stand in for, FFh none
    output logic [7:0]       o_retrains,
    output logic [15:0]      o_frame_errs,          // malformed words on the valid lane
    output logic [15:0]      o_sb_errs              // sideband packets dropped
);
    localparam int SH_W = $clog2(UI + 2*SKEW);

    lanes_t                     tx_dn, tx_up, rx_dn, rx_up;
    logic                       go, tx_pat, tx_seed, rx_train, rx_seed, rx_open;
    logic                       any, gap, full, mal, mal_clr, tick, frame;
    block_t                     block;
    logic [SH_W-1:0]            v_sh;
    logic [LANES-1:0][SH_W-1:0] d_sh;
    logic                       go_clk, go_vld, go_lanes, job_done, job_ok;
    lanes_t                     job_good, lane_ok;
    logic [AFE_W-1:0]           rx_ok;
    logic                       vld_ok;
    logic                       clock, clock_sent, clock_seen;
    logic                       q_valid, q_has, q_done, m_valid, sb_err;
    msg_t                       q_msg, m_msg;
    logic [15:0]                q_info, m_info;
    logic [SB_W-1:0]            q_data, m_data;

    // ---------------------------------------------------------------- main band
    assign go      = lp_irdy && lp_valid && pl_trdy;
    assign pl_data = to_bytes(block);
    ucie_logphy_tx u_tx (
        .clk, .rst_n, .i_go(go), .i_data(lp_data), .pat(tx_pat), .seed(tx_seed), .dn(tx_dn), .up(tx_up),
        .tx_data, .tx_vld, .tx_red);
    ucie_logphy_rx #(.SKEW(SKEW), .FIFO_LG(FIFO_LG)) u_rx (
        .rx_clk, .clk, .rst_n, .rx_data, .rx_vld, .rx_red, .dn(rx_dn), .up(rx_up), .v_sh, .d_sh,
        .train(rx_train), .seed(rx_seed), .open(rx_open),
        .o_valid(pl_valid), .o_any(any), .o_block(block), .o_err(pl_error), .o_gap(gap), .o_full(full),
        .mal_clr, .o_mal(mal), .o_tick(tick));

    // what the front end said about the pins, seen from the lanes they carry
    always_ff @(posedge clk) begin
        if (afe_req && afe_ack) rx_ok <= afe_ok;
        vld_ok <= rx_ok[0];
        for (int l = 0; l < LANES; l++)
            if (rx_dn[l])      lane_ok[l] <= l % HALF == 0      ? rx_ok[1 + 2*(l/HALF)]     : rx_ok[REDS + l];
            else if (rx_up[l]) lane_ok[l] <= l % HALF == HALF-1 ? rx_ok[1 + 2*(l/HALF) + 1] : rx_ok[1 + REDS + (l + 1) % LANES];
            else               lane_ok[l] <= rx_ok[1 + REDS + l];
    end
    ucie_logphy_align #(.SKEW(SKEW)) u_align (
        .clk, .rst_n, .i_any(any), .i_block(block), .i_gap(gap), .i_mal(mal), .i_tick(tick), .mal_clr, .v_sh, .d_sh,
        .go_clk, .go_vld, .go_lanes, .vld_ok, .lane_ok, .done(job_done), .ok(job_ok), .o_good(job_good), .o_mal(frame));

    // ---------------------------------------------------------------- training
    ucie_logphy_ltsm #(.RETRY_LG(RETRY_LG), .TO_LG(TO_LG), .T_RESET(T_RESET), .TRIES(TRIES)) u_ltsm (
        .clk, .rst_n, .lp_state_req, .lp_linkerror, .lp_stallack, .lp_clk_ack,
        .pl_state_sts, .pl_inband_pres, .pl_trainerror, .pl_stallreq, .pl_trdy, .rx_open,
        .clock, .clock_sent, .clock_seen, .q_valid, .q_msg, .q_info, .q_has, .q_data, .q_done,
        .m_valid, .m_msg, .m_info, .m_data,
        .go_clk, .go_vld, .go_lanes, .job_done, .job_ok, .job_good, .i_mal(frame), .i_full(full),
        .rx_train, .rx_seed, .rx_dn, .rx_up, .tx_en, .tx_pat, .tx_seed, .tx_dn, .tx_up,
        .afe_req, .afe_step, .afe_ack, .o_state(o_ltsm), .o_map(o_tx_map), .o_retrains);

    // ---------------------------------------------------------------- sideband
    ucie_sideband_tx u_sb_tx (
        .clk, .rst_n, .clock, .clock_sent, .q_valid, .q_msg, .q_info, .q_has, .q_data, .q_done,
        .a_cfg(lp_cfg), .a_vld(lp_cfg_vld), .a_crd(pl_cfg_crd), .tx_data(sb_tx_data), .tx_en(sb_tx_clk_en));
    ucie_sideband_rx u_sb_rx (
        .clk, .rst_n, .rx_data(sb_rx_data), .rx_en(sb_rx_clk_en), .clock_seen, .m_valid, .m_msg, .m_info, .m_data,
        .a_cfg(pl_cfg), .a_vld(pl_cfg_vld), .a_crd(lp_cfg_crd), .o_err(sb_err));

    // ---------------------------------------------------------------- the rest
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pl_clk_req   <= 1'b0;
            pl_wake_ack  <= 1'b0;
            o_frame_errs <= '0;
            o_sb_errs    <= '0;
        end else begin
            pl_clk_req  <= 1'b1;                    // the clock is never gated
            pl_wake_ack <= lp_wake_req;
            if (frame && pl_state_sts == RDI_ACTIVE && !(&o_frame_errs)) o_frame_errs <= o_frame_errs + 1'b1;
            if (sb_err && !(&o_sb_errs))                                 o_sb_errs    <= o_sb_errs + 1'b1;
        end
endmodule
`default_nettype wire
