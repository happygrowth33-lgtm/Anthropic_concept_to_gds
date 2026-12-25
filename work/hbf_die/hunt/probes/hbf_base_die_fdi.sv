// hbf_base_die_fdi: keeps the AXI-over-UCIe layer alive while the adapter below it is reset (BUCR type 00).
//
// The open link core takes the state Reset for a lost link and has to be reset itself then. To it a restart of the
// adapter is shown as a Retrain: it stops, keeps its credits and buffers, and goes on when the state is Active
// again. This needs a quiet link, as 7.3 asks for anyway: flits that are under way get lost with the adapter.
// LinkError is passed on and stays: after it something is missing, and only a reset of both link layers helps.
//
//   PASS   everything goes through
//   STALL  the adapter is cut off: bring the link layer to a stop, as the FDI wants it before a Retrain
//   HOLD   show Retrain until the adapter has come back; its wishes for clock and receiver go through again
//
// The adapter may go at any time, also in the middle of a handshake. The FDI wants every one of them finished: a request
// stands until it is answered, an answer as long as its request, and presence is told once and for all.
//
// The same module stands at the NPU end. The contents of the flits pass beside it.
`default_nettype none
module hbf_base_die_fdi (
    input  wire         clk,
    input  wire         rst_n,                  // reset domain link
    input  wire         adp_on,                 // the adapter is connected; in clk
    // adapter
    input  wire  [3:0]  a_pl_state_sts,
    input  wire         a_pl_inband_pres,
    input  wire         a_pl_clk_req,
    input  wire         a_pl_wake_ack,
    input  wire         a_pl_rx_active_req,
    input  wire         a_pl_stallreq,
    input  wire         a_pl_trdy,
    input  wire         a_pl_valid,
    input  wire         a_pl_flit_cancel,
    // link layer
    output logic [3:0]  pl_state_sts,
    output logic        pl_inband_pres,
    output logic        pl_clk_req,
    output logic        pl_wake_ack,
    output logic        pl_rx_active_req,
    output logic        pl_stallreq,
    output logic        pl_trdy,
    output logic        pl_valid,
    output logic        pl_flit_cancel,
    input  wire         lp_stallack,
    input  wire         lp_wake_req,
    input  wire         lp_clk_ack,
    input  wire         lp_rx_active_sts
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_ERROR = 4'hA, ST_RETRAIN = 4'hB;     // of the FDI

    logic [3:0] sts;
    logic       pres, clkr, wake, rxr, stall, trdy, vld, cancel;
    hbf_sync_iso #(.W(12)) u_iso (.on(adp_on),
        .d({a_pl_state_sts, a_pl_inband_pres, a_pl_clk_req, a_pl_wake_ack, a_pl_rx_active_req, a_pl_stallreq, a_pl_trdy, a_pl_valid, a_pl_flit_cancel}),
        .q({sts, pres, clkr, wake, rxr, stall, trdy, vld, cancel}));

    typedef enum logic [1:0] {K_PASS, K_STALL, K_HOLD} state_t;
    state_t     st;
    logic [3:0] last;                           // state the link layer has seen last, while the adapter was there
    logic       used;                           // it has seen Active or LinkError: from now on it must not see Reset
    logic       gone;                           // the adapter is cut off, the link layer not yet at rest
    logic       vld_q;                          // a flit came in the cycle before, it may still be taken back
    logic       met;                            // presence has been told
    logic       wake_open, clk_open, rx_open;   // handshakes that are not over
    assign gone = st == K_STALL || (st == K_PASS && used && !adp_on);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st    <= K_PASS;
            last  <= ST_RESET;
            used  <= 1'b0;
            vld_q <= 1'b0;
            {met, wake_open, clk_open, rx_open} <= '0;
        end else begin
            vld_q     <= vld;
            met       <= pl_inband_pres;
            wake_open <= pl_wake_ack && lp_wake_req;
            clk_open  <= pl_clk_req && !lp_clk_ack;
            rx_open   <= pl_rx_active_req && !lp_rx_active_sts && pl_state_sts != ST_ERROR;     // nobody answers after an error
            if (st == K_PASS ? adp_on : st == K_HOLD && sts != ST_RESET) last <= sts;
            if (sts == ST_ACTIVE || sts == ST_ERROR) used <= 1'b1;
            if (gone) st <= last == ST_RETRAIN || (last == ST_ACTIVE && lp_stallack) ? K_HOLD : K_STALL;
            else if (st == K_HOLD && sts != ST_RESET) st <= K_PASS;
        end

    always_comb begin
        pl_state_sts     = sts;
        pl_rx_active_req = rxr || rx_open;
        pl_stallreq      = stall;
        if (gone) begin
            pl_state_sts     = last;
            pl_rx_active_req = last == ST_ACTIVE || rx_open;
            pl_stallreq      = last == ST_ACTIVE;
        end else if (st == K_HOLD && sts == ST_RESET) pl_state_sts = ST_RETRAIN;
    end
    assign pl_inband_pres = pres || met;
    assign pl_wake_ack    = wake || wake_open;
    assign pl_clk_req     = clkr || clk_open;
    // An adapter that is cut off neither takes flits nor sends any; while the link layer sees Retrain it does neither.
    assign pl_trdy        = trdy;
    assign pl_valid       = vld;
    assign pl_flit_cancel = cancel || (vld_q && !adp_on);

    // PROBE
    logic [$bits(rst_n) + $bits(adp_on) + $bits(a_pl_state_sts) + $bits(pl_state_sts) + $bits(st) + $bits(used) + $bits(pl_inband_pres) + $bits(pl_rx_active_req) + $bits(lp_rx_active_sts) + $bits(pl_stallreq) - 1:0] pr_now, pr_old;
    longint pr_t0, pr_t1;
    assign pr_now = {rst_n, adp_on, a_pl_state_sts, pl_state_sts, st, used, pl_inband_pres, pl_rx_active_req, lp_rx_active_sts, pl_stallreq};
    always @(posedge clk) begin
        pr_t0  <= $time;
        pr_t1  <= $time - pr_t0;
        pr_old <= pr_now;
        if (pr_now != pr_old) $display("PRB %0d %0d fdi rst_n %0h on %0h adp %0h link %0h st %0h used %0h pres %0h rxreq %0h rxsts %0h stall %0h %m", $time, pr_t1, rst_n, adp_on, a_pl_state_sts, pl_state_sts, st, used, pl_inband_pres, pl_rx_active_req, lp_rx_active_sts, pl_stallreq);
    end

endmodule
`default_nettype wire
