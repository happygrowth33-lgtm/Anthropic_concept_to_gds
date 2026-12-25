// ucie_adapter_lsm: link management of the adapter, at the FDI, at the RDI and with the other adapter.
//
//   RESET   the PHY has not trained yet
//   WAKE    wake handshake at the RDI
//   PHYUP   RDI asked for Active
//   PARAM   capabilities and vendor message out, those of the partner in (once after reset, not after a Retrain)
//   PROTUP  presence shown at the FDI, wait until the protocol layer is awake and asks for Active
//   SHAKE   Req.Active and Rsp.Active in both directions; we answer when our protocol layer listens
//   ACTIVE  flits
//   STALL   the RDI has left Active: bring the protocol layer to a stop
//   CLOSE   the last flit has been judged, then the FDI reports Retrain
//   TRAIN   wait for RDI and protocol layer to come back
//   ERROR   LinkError, held until reset
//
// How long a Retrain may take is the PHY's business; it ends in Active or LinkError. LinkReset and Disabled at the RDI, by
// which the other die takes the link down, count like LinkError. Any other state is none we have asked for: we wait for
// Active as in a Retrain, but only for SB_LIMIT cycles.
//
// The RDI follows the PHY on its own in all states: request NOP, then Active after every fall, and a
// stall request is answered as soon as the sender is quiet. So a Retrain may come at any time.
//
// Sideband messages may get lost. A request is repeated every SB_REPEAT cycles and every request is
// answered, a repeated one too; after SB_LIMIT cycles without an answer the link is given up.
// The partner's vendor message tells whether it understands numbered flits, and comes before its capabilities. If it is
// missing then, it got lost and is asked for; a partner that does not send it for SB_HOLD cycles is of another kind.
//
// Rule for the PHY: after a Retrain the RDI becomes Active only when all sideband messages of both directions
// from before have been delivered, at least 3 cycles after the last word. A Rsp.Active that came later would pass
// for the answer to the new request.
//
// A partner that asks for our capabilities after it has asked for Active was reset while we were not. Its
// numbers begin anew and may by chance look like acknowledgements of ours: LinkError before any flit is lost.
//
// Exchange of Req/Rsp.Active and of the parameters, refusal of L1 and L2: as in the adapter of the UCIe generator of UC Berkeley,
// AdapterInitSM.scala, AdapterLSM.scala and AdapterLSMResponder.scala (commit in ucie_adapter_pkg); repeating the requests is our addition.
//   Copyright (c) 2026, The Regents of the University of California (Regents)
//   BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
`default_nettype none
module ucie_adapter_lsm
    import ucie_adapter_pkg::*;
#(
    parameter int   SB_REPEAT     = 1_000_000,  // cycles until a request is repeated (1 ms at 1 GHz)
    parameter int   SB_HOLD       = 4_000_000,  // cycles until a partner we keep waiting is told so
    parameter int   SB_LIMIT      = 8_000_000,  // cycles without an answer until the link is given up
    parameter int   RETRAIN_TRIES = 1,          // Retrains for repeats in vain before the link is given up
    parameter logic NUM_IN_CRC    = 1'b1        // send numbered flits if the partner understands them
) (
    input  wire         clk,
    input  wire         rst_n,
    // FDI
    input  wire         lp_stallack,
    input  wire  [3:0]  lp_state_req,
    input  wire         lp_wake_req,
    input  wire         lp_clk_ack,
    input  wire         lp_rx_active_sts,
    input  wire         lp_linkerror,
    output logic        pl_stallreq,
    output logic [3:0]  pl_state_sts,
    output logic        pl_inband_pres,
    output logic        pl_clk_req,
    output logic        pl_wake_ack,
    output logic        pl_rx_active_req,
    // RDI
    output logic [3:0]  r_lp_state_req,
    input  wire  [3:0]  r_pl_state_sts,
    input  wire         r_pl_inband_pres,
    output logic        r_lp_linkerror,
    input  wire         r_pl_trainerror,
    input  wire         r_pl_stallreq,
    output logic        r_lp_stallack,
    input  wire         r_pl_clk_req,
    output logic        r_lp_clk_ack,
    output logic        r_lp_wake_req,
    input  wire         r_pl_wake_ack,
    // sideband messages
    output logic        put_cap, put_want, put_req, put_rsp, put_wait, put_pmnak, put_parnak,
    input  wire         got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity,
    // sender and receiver
    output logic        tx_en,                  // flits may go out
    output logic        fdi_open,               // the protocol layer may send
    output logic        num_in_crc,
    input  wire         tx_quiet,
    input  wire         give_up,                // repeats in vain
    input  wire         progress,               // something was acknowledged
    output logic        link_up,                // RDI is Active
    output logic        rx_open,                // the protocol layer listens
    input  wire         rx_idle,
    input  wire         heard,                  // a good flit has come since the RDI is Active
    // for software
    output cause_t      cause,
    output logic        ev_retrain
);
    typedef enum logic [3:0] {S_RESET, S_WAKE, S_PHYUP, S_PARAM, S_PROTUP, S_SHAKE, S_ACTIVE,
                              S_STALL, S_CLOSE, S_TRAIN, S_ERROR} state_t;
    state_t st;

    // ------------------------------------------------------------ RDI
    // The state of the PHY comes late in the cycle, over wires without a register between it and us. The state machine sees
    // it one cycle later; only the flits (tx_en, link_up) follow it at once.
    logic now_up;                               // RDI is Active in this cycle
    logic up, up_q;                             // ... as the state machine sees it, and what it saw one cycle ago
    logic pres, woke;                           // the PHY has trained; it is awake
    logic gone;                                 // the PHY tells the end of the link
    logic away;                                 // neither Active nor Retrain
    logic ask_train;                            // we want a Retrain
    assign now_up  = r_pl_state_sts == ST_ACTIVE || r_pl_state_sts == ST_PMNAK;
    assign link_up = now_up;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {up, up_q, pres, woke, gone, away} <= '0;
            r_lp_state_req <= ST_RESET; r_lp_stallack <= 1'b0; r_lp_clk_ack <= 1'b0;
        end else begin
            up           <= now_up;
            up_q         <= up;
            pres         <= r_pl_inband_pres;
            woke         <= r_pl_wake_ack;
            gone         <= r_pl_trainerror || r_pl_state_sts == ST_LINKERROR || r_pl_state_sts == ST_LINKRESET || r_pl_state_sts == ST_DISABLED;
            away         <= !now_up && r_pl_state_sts != ST_RETRAIN;
            r_lp_clk_ack <= r_pl_clk_req;
            // the PHY leaves Retrain only after it has seen "no request" and then Active
            if (st == S_RESET || st == S_WAKE || st == S_ERROR || (up_q && !up)) r_lp_state_req <= ST_RESET;
            else                r_lp_state_req <= up && ask_train ? ST_RETRAIN : ST_ACTIVE;
            r_lp_stallack <= r_pl_stallreq && !tx_en && tx_quiet;
        end

    // ------------------------------------------------------------ messages of the partner
    logic cap_in, cap_ok, cap_no;               // capabilities have come, they fit; the last ones did not
    logic own_in;                               // the vendor message has come: the partner is of our kind
    logic met;                                  // Req.Active has come since our reset, so the partner has our capabilities
    logic req_in, rsp_in;                       // Req.Active waits for our answer, Rsp.Active has come
    logic req_out, rsp_out;                     // ours, since the RDI is Active
    logic listen;                               // our protocol layer takes flits
    logic fall;                                 // RDI leaves Active: both sides begin the handshake anew
    logic owing;                                // in SHAKE: a message of the partner is missing
    assign fall   = up_q && !up;
    assign listen = pl_rx_active_req && lp_rx_active_sts;
    // Its answer; or its request, because our own kind asks before it answers. If only the answer has come, the
    // request got lost, and a partner misled by an old answer will not ask again.
    assign owing  = rsp_in ? own_in && !req_in && !rsp_out : req_out;

    // ------------------------------------------------------------ wishes we refuse
    // There are no power states here and no link test with parity. A partner that asks for them is told so; without an answer it
    // would take the link down after its own time limit. For us nothing changes, the flits go on. The answer to L1 and L2
    // has to wait, so that a protocol layer that wants the same can say so in time (ours never does).
    localparam int PM_W = $clog2(PMNAK_WAIT + 1);
    logic            pm_in, pm_end;             // a wish is open; its time is over
    logic [PM_W-1:0] pm_cnt;
    assign pm_end = pm_cnt == PM_W'(PMNAK_WAIT);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pm_in <= 1'b0; pm_cnt <= '0;
        end else begin
            pm_in  <= got_pm || (pm_in && !pm_end);
            pm_cnt <= pm_in && !pm_end ? pm_cnt + 1'b1 : '0;
        end

    // ------------------------------------------------------------ time limits
    logic starting;                             // the RDI has not been Active yet
    assign starting = st == S_RESET || st == S_WAKE || st == S_PHYUP;
    localparam int WAIT_W = $clog2(SB_LIMIT + 1);
    localparam int REP_W  = $clog2(SB_REPEAT + 1);
    localparam int HOLD_W = $clog2(SB_HOLD + 1);
    logic [WAIT_W-1:0] wait_cnt;                // since we wait for partner or PHY, or since its "not yet" or first capabilities
    logic [REP_W-1:0]  rep_cnt;
    logic [HOLD_W-1:0] hold_cnt;                // since the partner's request
    logic              waiting, repeat_now, too_long, hold_long;
    assign waiting    = st == S_PARAM || (st == S_SHAKE && up && owing) || ask_train || (away && !starting);
    assign repeat_now = rep_cnt == REP_W'(SB_REPEAT);
    assign too_long   = wait_cnt == WAIT_W'(SB_LIMIT);
    assign hold_long  = hold_cnt == HOLD_W'(SB_HOLD);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wait_cnt <= '0; rep_cnt <= '0; hold_cnt <= '0;
        end else begin
            wait_cnt <= (!waiting || got_wait || (got_cap && !cap_in)) ? '0 : wait_cnt + 1'b1;
            rep_cnt  <= (!waiting || repeat_now) ? '0 : rep_cnt + 1'b1;
            hold_cnt <= (!req_in || hold_long) ? '0 : hold_cnt + 1'b1;
        end

    // ------------------------------------------------------------ why the link has to be given up
    localparam int TRN_W = $clog2(RETRAIN_TRIES + 1);
    logic [TRN_W-1:0] trains;                   // Retrains asked for without progress since
    cause_t           fault;
    always_comb begin
        fault = E_NONE;
        if (give_up && st == S_ACTIVE && !ask_train && trains == TRN_W'(RETRAIN_TRIES)) fault = E_RETRY;
        if (too_long)                                                fault = away ? E_PHY : E_TIME;
        if (met && got_want)                                         fault = E_PART;
        if ((cap_in && !cap_ok) || (too_long && cap_no))             fault = E_CAP;
        if (lp_linkerror)                                            fault = E_PROT;
        if (gone)                                                    fault = E_PHY;
    end

    assign ev_retrain = st == S_ACTIVE && !up && fault == E_NONE;
    assign fdi_open   = st == S_ACTIVE;
    // A flit of the partner proves that it is Active and so has opened its receiver and sent its
    // Rsp.Active, which may still be on the slow sideband or lost: no need to wait for it.
    logic partner_open;
    assign partner_open = st == S_ACTIVE || (st == S_SHAKE && heard);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= S_RESET; cause <= E_NONE;
            pl_stallreq <= 1'b0; pl_state_sts <= ST_RESET; pl_inband_pres <= 1'b0; pl_clk_req <= 1'b0;
            pl_wake_ack <= 1'b0; pl_rx_active_req <= 1'b0; r_lp_linkerror <= 1'b0; r_lp_wake_req <= 1'b0;
            {put_cap, put_want, put_req, put_rsp, put_wait, put_pmnak, put_parnak} <= '0;
            {cap_in, cap_ok, cap_no, own_in, met, req_in, rsp_in, req_out, rsp_out} <= '0;
            tx_en <= 1'b0; num_in_crc <= 1'b0; rx_open <= 1'b0; ask_train <= 1'b0; trains <= '0;
        end else begin
            pl_wake_ack <= lp_wake_req;
            {put_cap, put_req, put_rsp, put_wait} <= '0;
            put_pmnak   <= pm_in && pm_end;
            put_parnak  <= got_parity;

            if (got_own) begin
                own_in     <= 1'b1;
                num_in_crc <= NUM_IN_CRC && own_num;
            end
            // One parity bit guards the capabilities, so every second garbled message passes for sound. If they do not fit, we
            // ask once more and believe it only the second time in a row. Once they have fitted, later ones do not count.
            if (got_cap && !cap_ok) begin
                cap_in <= cap_fits || cap_no;
                cap_ok <= cap_fits;
                cap_no <= !cap_fits;
            end
            if (got_req) {met, req_in} <= '1;
            if (got_rsp) rsp_in <= 1'b1;
            if (progress) trains <= '0;

            tx_en   <= now_up && !r_pl_stallreq && partner_open && st != S_ERROR && fault == E_NONE;
            rx_open <= listen && (st == S_SHAKE || st == S_ACTIVE || (st == S_STALL && !lp_stallack));

            // the partner's Req.Active is answered as soon as our protocol layer listens, a repeated one again
            if (req_in && up && listen && rx_open && (st == S_SHAKE || st == S_ACTIVE)) begin
                put_rsp <= 1'b1;
                rsp_out <= 1'b1;
                req_in  <= got_req;
            end else if (hold_long && up) put_wait <= 1'b1;

            case (st)
                S_RESET: if (pres) begin
                    r_lp_wake_req <= 1'b1;
                    st            <= S_WAKE;
                end
                S_WAKE:  if (woke) st <= S_PHYUP;
                S_PHYUP: if (up) begin
                    put_cap  <= 1'b1;
                    put_want <= !cap_in;
                    st       <= S_PARAM;
                end
                S_PARAM: if (cap_in && (own_in || wait_cnt == WAIT_W'(SB_HOLD))) begin
                    pl_inband_pres <= 1'b1;
                    pl_clk_req     <= 1'b1;
                    st             <= S_PROTUP;
                end else if (repeat_now) begin
                    put_cap  <= 1'b1;
                    put_want <= 1'b1;
                end
                S_PROTUP: if (lp_clk_ack && lp_wake_req && pl_wake_ack && lp_state_req == ST_ACTIVE) st <= S_SHAKE;
                S_SHAKE: begin
                    if (up && (!req_out || (repeat_now && !rsp_in))) begin
                        put_req <= 1'b1;
                        req_out <= 1'b1;
                    end
                    if (req_in && up && !lp_rx_active_sts) pl_rx_active_req <= 1'b1;
                    if (up && rsp_out && (rsp_in || heard)) begin
                        pl_state_sts <= ST_ACTIVE;
                        st           <= S_ACTIVE;
                    end
                end
                S_ACTIVE: begin
                    if ((give_up || lp_state_req == ST_RETRAIN) && !ask_train && up) begin
                        ask_train <= 1'b1;
                        if (give_up) trains <= trains + 1'b1;
                    end
                    if (!up) begin
                        ask_train   <= 1'b0;
                        pl_stallreq <= 1'b1;
                        st          <= S_STALL;
                    end
                end
                S_STALL: if (lp_stallack) st <= S_CLOSE;
                S_CLOSE: if (!rx_open && rx_idle) begin
                    pl_state_sts     <= ST_RETRAIN;
                    pl_rx_active_req <= 1'b0;
                    st               <= S_TRAIN;
                end
                S_TRAIN: begin
                    pl_stallreq <= 1'b0;
                    if (!pl_stallreq && !lp_stallack && !lp_rx_active_sts && up && lp_state_req == ST_ACTIVE) st <= S_SHAKE;
                end
                default: ;
            endcase

            // The partner misses our capabilities or vendor message although we have sent them: they got lost. (Up to
            // PARAM they are still to come or on their way, or repeated without being asked for.)
            if (got_want && !starting && st != S_PARAM) begin
                put_cap  <= 1'b1;
                put_want <= 1'b0;
            end
            // What was said before counts no more. An answer that comes while the RDI is down is an old one, because
            // our request goes out only when it is up. A request may be new: the partner may be up earlier.
            if (!up) {rsp_in, req_out, rsp_out} <= '0;
            if (fall) req_in <= got_req;

            if (fault != E_NONE && st != S_ERROR) begin
                st               <= S_ERROR;
                cause            <= fault;
                pl_state_sts     <= ST_LINKERROR;
                pl_stallreq      <= 1'b0;
                pl_rx_active_req <= 1'b0;
                rx_open          <= 1'b0;
                tx_en            <= 1'b0;
                r_lp_linkerror   <= 1'b1;       // the PHY tells the other die
            end
            if (st == S_ERROR) {put_cap, put_req, put_rsp, put_wait, put_pmnak, put_parnak} <= '0;
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    if (SB_REPEAT >= SB_HOLD || SB_HOLD >= SB_LIMIT) begin : g_bad $error("SB_REPEAT < SB_HOLD < SB_LIMIT is needed"); end
    a_old:       assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) !up |=> !rsp_in);
    a_stall_rdi: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(r_lp_stallack) |-> $past(r_pl_stallreq));
    a_stall_fdi: assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        $fell(pl_stallreq) |-> $past(lp_stallack) || pl_state_sts == ST_LINKERROR);
    a_rx_req:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(pl_rx_active_req) |-> !$past(lp_rx_active_sts));
    a_active:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(pl_state_sts == ST_ACTIVE) |-> lp_rx_active_sts);
    /* verilator lint_on SYNCASYNCNET */
`endif

    // PROBE
    logic [$bits(rst_n) + $bits(st) + $bits(now_up) + $bits(tx_en) + $bits(rx_open) + $bits(heard) + $bits(put_cap) + $bits(put_want) + $bits(put_req) + $bits(put_rsp) + $bits(got_cap) + $bits(got_own) + $bits(got_want) + $bits(got_req) + $bits(got_rsp) - 1:0] pr_now, pr_old;
    longint pr_t0, pr_t1;
    assign pr_now = {rst_n, st, now_up, tx_en, rx_open, heard, put_cap, put_want, put_req, put_rsp, got_cap, got_own, got_want, got_req, got_rsp};
    always @(posedge clk) begin
        pr_t0  <= $time;
        pr_t1  <= $time - pr_t0;
        pr_old <= pr_now;
        if (pr_now != pr_old) $display("PRB %0d %0d lsm rst_n %0h st %0h up %0h txen %0h rxopen %0h heard %0h pcap %0h pwant %0h preq %0h prsp %0h gcap %0h gown %0h gwant %0h greq %0h grsp %0h %m", $time, pr_t1, rst_n, st, now_up, tx_en, rx_open, heard, put_cap, put_want, put_req, put_rsp, got_cap, got_own, got_want, got_req, got_rsp);
    end

endmodule
`default_nettype wire
