// ucie_adapter: die-to-die adapter of one UCIe module, flit format 6, 256 bytes per cycle.
//
//   FDI (lp_*, pl_*)                                                   RDI (r_lp_*, r_pl_*)
//   flits of the    --> ucie_adapter_tx  number, header, CRC, repeat -->  flits to the PHY
//   protocol layer         |  ^      |  ^ retry buffer (ram_*, outside)
//                    Ack, Nak of the partner | what to acknowledge
//                          |  |      |  |
//   flits, cancel   <-- ucie_adapter_rx  CRC, number                 <--  flits from the PHY
//   states          <-> ucie_adapter_lsm link management             <->  states
//                       ucie_adapter_sb  messages                    <->  sideband (r_lp_cfg, r_pl_cfg)
//
// Latency without errors: 2 cycles from FDI to RDI, 1 cycle from RDI to FDI. No input reaches an
// output within a cycle. The retry buffer is a RAM with one write and one read port outside this
// module (ucie_adapter_wrap has it), read data one cycle after ram_re.
//
// What the adapter does not do: L1/L2 and link tests with parity while the link runs (a partner that asks for them is
// refused), LinkReset and Disable, register access over the sideband, a second stack or protocol, flit formats other
// than 6. After LinkError it needs a reset, like the protocol layer behind it.
`default_nettype none
module ucie_adapter
    import ucie_adapter_pkg::*;
#(
    parameter int   RETRY_LG      = 6,          // places for flits, 2**RETRY_LG (7: 127); no gaps with 2 * (cycles RDI to RDI) + 16 or more
    parameter int   ACK_FLITS     = 8,
    parameter int   ACK_CYCLES    = 16,
    parameter int   REPLAY_TMO    = 375,        // cycles, must be longer than the round trip
    parameter int   REPLAY_TRIES  = 4,
    parameter int   RETRAIN_TRIES = 1,
    parameter int   SB_REPEAT     = 1_000_000,
    parameter int   SB_HOLD       = 4_000_000,
    parameter int   SB_LIMIT      = 8_000_000,
    parameter logic NUM_IN_CRC    = 1'b1,       // 0: plain UCIe, blind for flits that vanish without a trace
    parameter int   CNT_W         = 48
) (
    input  wire                 clk,
    input  wire                 rst_n,

    // -------------------------------- FDI, one flit per cycle
    input  wire                 lp_valid,
    input  wire                 lp_irdy,
    input  wire  [2047:0]       lp_data,
    output logic                pl_trdy,
    output logic                pl_valid,
    output logic [2047:0]       pl_data,
    output logic                pl_flit_cancel, // the flit of the cycle before does not count
    input  wire  [3:0]          lp_state_req,
    output logic [3:0]          pl_state_sts,
    output logic                pl_stallreq,
    input  wire                 lp_stallack,
    output logic                pl_inband_pres,
    output logic                pl_clk_req,
    input  wire                 lp_clk_ack,
    input  wire                 lp_wake_req,
    output logic                pl_wake_ack,
    output logic                pl_rx_active_req,
    input  wire                 lp_rx_active_sts,
    input  wire                 lp_linkerror,

    // -------------------------------- RDI
    output logic                r_lp_valid,
    output logic                r_lp_irdy,
    output logic [2047:0]       r_lp_data,
    input  wire                 r_pl_trdy,
    input  wire                 r_pl_valid,
    input  wire  [2047:0]       r_pl_data,
    input  wire                 r_pl_error,     // framing error on the valid lane, with or without r_pl_valid
    output logic [3:0]          r_lp_state_req,
    input  wire  [3:0]          r_pl_state_sts,
    input  wire                 r_pl_stallreq,
    output logic                r_lp_stallack,
    input  wire                 r_pl_inband_pres,
    input  wire                 r_pl_clk_req,
    output logic                r_lp_clk_ack,
    output logic                r_lp_wake_req,
    input  wire                 r_pl_wake_ack,
    output logic                r_lp_linkerror,
    input  wire                 r_pl_trainerror,
    // sideband packets, 32 bits per cycle; a credit stands for one whole packet
    output logic [31:0]         r_lp_cfg,
    output logic                r_lp_cfg_vld,
    input  wire                 r_pl_cfg_crd,   // the PHY returns a credit for r_lp_cfg
    input  wire  [31:0]         r_pl_cfg,
    input  wire                 r_pl_cfg_vld,
    output logic                r_lp_cfg_crd,   // the adapter returns a credit for r_pl_cfg

    // -------------------------------- retry buffer: RAM outside
    output logic                ram_we,
    output logic [RETRY_LG-1:0] ram_waddr,
    output logic [KEEP_W-1:0]   ram_wdata,
    output logic                ram_re,
    output logic [RETRY_LG-1:0] ram_raddr,
    input  wire  [KEEP_W-1:0]   ram_rdata,

    // -------------------------------- for software; the counters run on and wrap
    output logic [2:0]          err_cause,      // why LinkError: cause_t
    output logic                num_mode,       // we send numbered flits
    output logic [CNT_W-1:0]    n_tx_flits,     // payload flits accepted from the protocol layer
    output logic [CNT_W-1:0]    n_rx_flits,     // payload flits handed over and not cancelled
    output logic [CNT_W-1:0]    n_replays,      // repeats begun
    output logic [CNT_W-1:0]    n_repeated,     // payload flits sent again
    output logic [CNT_W-1:0]    n_nops,         // NOP flits sent
    output logic [CNT_W-1:0]    n_crc_err,      // flits received with a CRC or framing error, or with the number 0
    output logic [CNT_W-1:0]    n_seq_err,      // gaps found by the number of a good flit
    output logic [CNT_W-1:0]    n_idle,         // cycles in Active in which no payload flit was sent
    output logic [CNT_W-1:0]    n_retrains,
    output logic [CNT_W-1:0]    n_sb_err        // sideband packets dropped: a parity error, or directly behind one
);
    logic       tx_en, fdi_open, link_up, rx_open, rx_idle, heard, tx_quiet, give_up, progress;
    logic [7:0] last, ack_num;
    logic       nak, due, ack_sent, ack_v, ack_nak;
    logic       put_cap, put_want, put_req, put_rsp, put_wait, put_pmnak, put_parnak;
    logic       got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity;
    logic       ev_new, ev_out, ev_nop, ev_replay, ev_good, ev_crc, ev_seq, ev_retrain, ev_bad;
    logic       old_out;
    cause_t     cause;

    ucie_adapter_tx #(.RETRY_LG(RETRY_LG), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES)) u_tx (
        .clk, .rst_n, .lp_valid, .lp_irdy, .lp_data, .pl_trdy, .r_lp_valid, .r_lp_data, .r_pl_trdy,
        .tx_en, .fdi_open, .num_in_crc(num_mode), .quiet(tx_quiet), .give_up, .progress,
        .rx_last(last), .rx_nak(nak), .rx_due(due), .ack_sent, .ack_v, .ack_nak, .ack_num,
        .ram_we, .ram_waddr, .ram_wdata, .ram_re, .ram_raddr, .ram_rdata,
        .ev_new, .ev_out, .ev_again(old_out), .ev_nop, .ev_replay
    );
    assign r_lp_irdy = r_lp_valid;

    ucie_adapter_rx #(.ACK_FLITS(ACK_FLITS), .ACK_CYCLES(ACK_CYCLES)) u_rx (
        .clk, .rst_n, .r_pl_valid, .r_pl_data, .r_pl_error, .pl_valid, .pl_data, .pl_flit_cancel,
        .link_up, .rx_open, .rx_idle, .heard, .last, .nak, .due, .ack_sent, .ack_v, .ack_nak, .ack_num,
        .ev_good, .ev_crc, .ev_seq
    );

    ucie_adapter_lsm #(
        .SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .RETRAIN_TRIES(RETRAIN_TRIES), .NUM_IN_CRC(NUM_IN_CRC)
    ) u_lsm (
        .clk, .rst_n, .lp_stallack, .lp_state_req, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts, .lp_linkerror,
        .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack, .pl_rx_active_req,
        .r_lp_state_req, .r_pl_state_sts, .r_pl_inband_pres, .r_lp_linkerror, .r_pl_trainerror,
        .r_pl_stallreq, .r_lp_stallack, .r_pl_clk_req, .r_lp_clk_ack, .r_lp_wake_req, .r_pl_wake_ack,
        .put_cap, .put_want, .put_req, .put_rsp, .put_wait, .put_pmnak, .put_parnak,
        .got_cap, .cap_fits, .got_own, .own_num, .got_want, .got_req, .got_rsp, .got_wait, .got_pm, .got_parity,
        .tx_en, .fdi_open, .num_in_crc(num_mode), .tx_quiet, .give_up, .progress, .link_up, .rx_open, .rx_idle, .heard,
        .cause, .ev_retrain
    );
    assign err_cause = cause;

    ucie_adapter_sb #(.NUM_IN_CRC(NUM_IN_CRC)) u_sb (
        .clk, .rst_n, .put_cap, .put_want, .put_req, .put_rsp, .put_wait, .put_pmnak, .put_parnak,
        .got_cap, .cap_fits, .got_own, .own_num, .got_want, .got_req, .got_rsp, .got_wait, .got_pm, .got_parity, .ev_bad,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd
    );

    // ------------------------------------------------------------ counters
    // One register between event and counter: nobody needs them to the cycle.
    localparam int N = 10;
    logic [N-1:0]            ev;
    logic [N-1:0][CNT_W-1:0] n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ev <= '0; n <= '0;
        end else begin
            ev <= {ev_bad, ev_retrain, fdi_open && !ev_out, ev_seq, ev_crc, ev_nop, old_out, ev_replay, ev_good, ev_new};
            for (int i = 0; i < N; i++) if (ev[i]) n[i] <= n[i] + 1'b1;
        end
    assign {n_sb_err, n_retrains, n_idle, n_seq_err, n_crc_err, n_nops, n_repeated, n_replays, n_rx_flits, n_tx_flits} = n;
endmodule
`default_nettype wire
