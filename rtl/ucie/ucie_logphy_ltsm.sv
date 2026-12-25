// ucie_logphy_ltsm: link training, lane repair, state of the RDI.
//
// Both dies walk through the same steps. A step may have a local action, then sends one request
// and waits for the answer. Requests are of two kinds:
//   service  the partner looks at what this die sends, or takes a value, and answers with the
//            result. Served at any time during training, whatever step the server is in.
//   barrier  "I am done with this step". Answered only by a partner that says the same, or that
//            has gone on already because it has my answer. No die can be more than one barrier ahead.
// A request without answer is repeated every 2**RETRY_LG cycles, which must be longer than the
// slowest service, about 5200 cycles. So a sideband packet lost to a bit error costs time only.
// After 2**TO_LG cycles in one step the training fails; UCIe allows 8 ms, 2**23 cycles.
//
// The transmitter of a direction decides about the repair of its lanes: it gets one bit per lane
// from the receiver, works out the map and tells the receiver, then both switch over.
`default_nettype none
module ucie_logphy_ltsm
    import ucie_phy_pkg::*;
#(
    parameter int RETRY_LG = 13,
    parameter int TO_LG    = 16,
    parameter int T_RESET  = 512,                   // longer than the last answer needs on the sideband
    parameter int T_OPEN   = 64,                    // from my answer to the partner's request for Active to the first flit
    parameter int TRIES    = 4                      // trainings that may fail before the link is given up
) (
    input  wire              clk,
    input  wire              rst_n,
    // RDI
    input  wire [3:0]        lp_state_req,
    input  wire              lp_linkerror,
    input  wire              lp_stallack,
    input  wire              lp_clk_ack,
    output logic [3:0]       pl_state_sts,
    output logic             pl_inband_pres,
    output logic             pl_trainerror,
    output logic             pl_stallreq,
    output logic             pl_trdy,
    output logic             rx_open,               // one cycle ahead of pl_state_sts: words are flits
    // sideband
    output logic             clock,                 // send the clock pattern
    input  wire              clock_sent,
    input  wire              clock_seen,
    output logic             q_valid,
    output msg_t             q_msg,
    output logic [15:0]      q_info,
    output logic             q_has,
    output logic [SB_W-1:0]  q_data,
    input  wire              q_done,
    input  wire              m_valid,
    input  wire msg_t        m_msg,
    input  wire [15:0]       m_info,
    input  wire [SB_W-1:0]   m_data,
    // receiver and its searches
    output logic             go_clk,
    output logic             go_vld,
    output logic             go_lanes,
    input  wire              job_done,
    input  wire              job_ok,
    input  wire lanes_t      job_good,
    input  wire              i_mal,
    input  wire              i_full,
    output logic             rx_train,
    output logic             rx_seed,
    output lanes_t           rx_dn,
    output lanes_t           rx_up,
    // transmitter
    output logic             tx_en,
    output logic             tx_pat,
    output logic             tx_seed,
    output lanes_t           tx_dn,
    output lanes_t           tx_up,
    // front end
    output logic             afe_req,
    output logic [1:0]       afe_step,
    input  wire              afe_ack,
    // for software
    output logic [4:0]       o_state,
    output map_t             o_map,                 // repair of my transmitter
    output logic [7:0]       o_retrains
);
    typedef enum logic [4:0] {
        S_RESET, S_CLOCK, S_OOR, S_SBDONE, S_PARAM, S_CAL, S_RCLK, S_VAL, S_TEST, S_SCAN, S_APPLY, S_END,
        S_SPEED, S_LINIT, S_ACTIVE, S_STALL, S_RTREQ, S_PHYRT, S_TERR, S_DEAD} step_t;
    step_t                  step, next;
    logic                   fast;                   // the front end runs at 32 GT/s: MBTRAIN, not MBINIT
    logic                   been_up;                // Active was reached since reset
    logic [$clog2(TRIES):0] tries;
    logic [TO_LG-1:0]       tmr;                    // cycles in this step
    logic                   retry;

    // ---------------------------------------------------------------- the steps
    msg_t        msg;                               // request of the step
    logic        ask, may_ask, barrier, limit;      // there is one; now; its kind; the step may time out
    logic        afe_step_on, afe_done, active;
    logic        asked, hit, fails, told;
    logic [4:0]  st;
    logic [2:0]  heard;                             // clock patterns sent since the partner was heard
    logic        oor_out;
    logic        scan_end, no_way;                  // too many bad lanes
    logic [3:0]  errs;
    logic        again;
    // answers owed to the partner
    logic        service, simple, checkpoint;       // kinds of request in m_msg; simple: answered at once
    msg_t        pend, prev, job, rs_msg;           // barrier the partner is at, my last one, service at work
    logic        pend_v, pend_ok, rs_v, rs_has, rs_take;
    logic [15:0] rs_info;
    logic        rs_ok;                             // the parameters are mine
    logic        opened;                            // my answer to the request for Active is out
    logic        rq_v, q_rs;                        // a request waits; the message on its way is an answer

    always_comb begin
        msg = M_TRAINERROR;
        {ask, barrier, limit} = 3'b101;
        afe_step_on = 1'b0;
        may_ask     = 1'b1;
        case (step)
            S_RESET:  begin st = LS_RESET;           {ask, barrier, limit} = 3'b000; end
            S_CLOCK:  begin st = LS_SBINIT;          {ask, barrier, limit} = 3'b000; end
            S_OOR:    begin st = LS_SBINIT;          msg = M_OOR; end
            S_SBDONE: begin st = LS_SBINIT;          msg = M_SBINIT; barrier = 1'b1; end
            S_PARAM:  begin st = LS_PARAM;           msg = M_PARAM; end
            S_CAL:    begin st = LS_CAL;             msg = M_CAL; barrier = 1'b1; afe_step_on = 1'b1; end
            S_RCLK:   begin st = LS_REPAIRCLK;       msg = M_RCLK; end
            S_VAL:    begin st = fast ? LS_VALTRAINCENTER : LS_REPAIRVAL; msg = fast ? M_VTC : M_RVAL; end
            S_TEST:   begin st = fast ? LS_LINKSPEED : LS_REPAIRMB; msg = M_TEST; end
            S_SCAN:   begin st = fast ? LS_REPAIR : LS_REPAIRMB; ask = 1'b0; end
            S_APPLY:  begin st = fast ? LS_REPAIR : LS_REPAIRMB; msg = fast ? M_REP_APPLY : M_RMB_APPLY; end
            S_END:    begin st = fast ? LS_LINKSPEED : LS_REPAIRMB; msg = fast ? M_LINKSPEED : M_RMB_END; barrier = 1'b1; end
            S_SPEED:  begin st = LS_SPEEDIDLE;       msg = M_SPEED; barrier = 1'b1; afe_step_on = 1'b1; end
            S_LINIT:  begin
                st = LS_LINKINIT;                    msg = M_RDI_ACTIVE; {barrier, limit} = 2'b10;
                may_ask = pl_inband_pres && lp_state_req == RDI_ACTIVE;
            end
            S_ACTIVE: begin st = LS_ACTIVE;          {ask, limit} = 2'b00; end
            S_STALL:  begin st = LS_ACTIVE;          {ask, limit} = 2'b00; end
            S_RTREQ:  begin st = LS_ACTIVE;          msg = M_RDI_RETRAIN; barrier = 1'b1; end
            S_PHYRT:  begin st = LS_PHYRETRAIN;      msg = M_PHYRETRAIN; barrier = 1'b1; end
            S_TERR:   begin st = LS_TRAINERROR;      limit = 1'b0; end
            default:  begin st = LS_TRAINERROR;      msg = M_RDI_LINKERROR; limit = 1'b0; may_ask = !told; end
        endcase
        if (afe_step_on) may_ask = afe_done;
    end
    assign active = step inside {S_ACTIVE, S_STALL, S_RTREQ};
    assign hit    = asked && m_valid && m_msg == answer_to(msg);
    assign retry  = &tmr[RETRY_LG-1:0];
    assign again  = lp_state_req == RDI_RETRAIN || errs[3] || i_full || (pend_v && pend == M_RDI_RETRAIN);

    always_comb begin
        next  = step;
        fails = 1'b0;
        case (step)
            S_RESET:  if (32'(tmr) == T_RESET) next = S_CLOCK;
            S_CLOCK:  if (heard == 3'd5) next = S_OOR;
            S_OOR:    if (m_valid && ((m_msg == M_OOR && oor_out) || m_msg == M_SBINIT)) next = S_SBDONE;
            S_SBDONE: if (hit) next = S_PARAM;
            S_PARAM:  if (hit) begin
                next  = S_CAL;
                fails = m_data != PARAM;
            end
            S_CAL:    if (hit) next = S_RCLK;
            S_RCLK:   if (hit && m_info == INFO_CLK_OK) next = S_VAL;
            S_VAL:    if (hit && m_info[0]) next = S_TEST;
            S_TEST:   if (hit) next = &m_data ? S_END : S_SCAN;
            S_SCAN:   if (scan_end) begin
                next  = S_APPLY;
                fails = no_way;
            end
            S_APPLY:  if (hit) next = S_TEST;
            S_END:    if (hit) next = fast ? S_LINIT : S_SPEED;
            S_SPEED:  if (hit) next = S_VAL;
            S_LINIT:  if (hit) next = S_ACTIVE;
            S_ACTIVE: if (again) next = S_STALL;
            S_STALL:  if (lp_stallack) next = S_RTREQ;
            S_RTREQ:  if (hit) next = S_PHYRT;
            S_PHYRT:  if (hit) next = S_SPEED;
            S_TERR:   if (hit || retry) next = tries == '0 || been_up ? S_DEAD : S_RESET;
            default:  ;
        endcase
        if (fails || (limit && &tmr)) next = S_TERR;
        // the partner has given up or starts from the beginning
        if ((m_valid && m_msg == M_TRAINERROR && step != S_RESET) || (clock_seen && step > S_OOR))
            next = tries == '0 || been_up ? S_DEAD : S_RESET;
        if (lp_linkerror || lp_state_req == RDI_LINKERROR || (m_valid && m_msg == M_RDI_LINKERROR) || step == S_DEAD)
            next = S_DEAD;
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            step       <= S_RESET;
            fast       <= 1'b0;
            been_up    <= 1'b0;
            tries      <= ($clog2(TRIES)+1)'(TRIES - 1);
            tmr        <= '0;
            heard      <= '0;
            oor_out    <= 1'b0;
            told       <= 1'b0;
            afe_req    <= 1'b0;
            afe_done   <= 1'b0;
            afe_step   <= AFE_CAL;
            o_retrains <= '0;
        end else begin
            step <= next;
            if (step == S_CLOCK && heard == '0) heard <= 3'(clock_seen);
            else if (clock_sent)                heard <= heard + 1'b1;     // four more
            if (step == S_OOR && q_done && q_msg == M_OOR) oor_out <= 1'b1;
            if (step == S_DEAD && (hit || &tmr))           told    <= 1'b1;

            // request of the front end: up until ack, the next one after ack has gone
            if (afe_step_on && !afe_done && !afe_ack) begin
                afe_req  <= 1'b1;
                afe_step <= step == S_CAL ? AFE_CAL : been_up ? AFE_AGAIN : AFE_SPEED;
            end
            if (afe_req && afe_ack) begin
                afe_req  <= 1'b0;
                afe_done <= 1'b1;
            end

            // In Active the timer waits for my answer to the partner's request for Active: without it the partner
            // does not take flits. It stops at T_OPEN.
            if (next != step) begin
                tmr      <= '0;
                heard    <= '0;
                oor_out  <= 1'b0;
                afe_done <= 1'b0;
            end else if (step == S_ACTIVE ? 32'(tmr) != T_OPEN && opened : !afe_step_on || afe_done)
                tmr <= tmr + 1'b1;

            if (step == S_SPEED && next == S_VAL) fast    <= 1'b1;
            if (step == S_ACTIVE)                 been_up <= 1'b1;
            if (next == S_RESET && step != S_RESET) begin
                fast  <= 1'b0;
                tries <= tries - 1'b1;
            end
            if (step == S_RTREQ && next == S_PHYRT) o_retrains <= o_retrains + 1'b1;
            if (next == S_DEAD && step != S_DEAD && m_valid && m_msg == M_RDI_LINKERROR) told <= 1'b1;
        end

    // ---------------------------------------------------------------- answers
    always_comb begin
        service    = 1'b0;
        simple     = 1'b0;
        checkpoint = 1'b0;
        case (m_msg)
            M_RCLK, M_RVAL, M_VTC, M_TEST:                              service    = m_valid && rx_train;
            M_RMB_APPLY, M_REP_APPLY:                                   simple     = m_valid && rx_train;
            M_PARAM, M_TRAINERROR, M_RDI_LINKERROR:                     simple     = m_valid;
            M_SBINIT, M_CAL, M_RMB_END, M_SPEED, M_LINKSPEED,
            M_PHYRETRAIN, M_RDI_ACTIVE, M_RDI_RETRAIN:                  checkpoint = m_valid;
            default: ;
        endcase
    end
    assign pend_ok = pend_v && ((asked && barrier && pend == msg) || pend == prev)
                     && !rs_v && !simple && !job_done;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pend_v   <= 1'b0;
            rs_v     <= 1'b0;
            pend     <= '0;
            prev     <= '0;
            go_clk   <= 1'b0;
            go_vld   <= 1'b0;
            go_lanes <= 1'b0;
            rx_dn    <= '0;
            rx_up    <= '0;
        end else begin
            go_clk   <= service && m_msg == M_RCLK;
            go_vld   <= service && m_msg inside {M_RVAL, M_VTC};
            go_lanes <= service && m_msg == M_TEST;
            if (simple || job_done || pend_ok) rs_v <= 1'b1;
            else if (rs_take)                  rs_v <= 1'b0;
            if (step == S_RESET) pend_v <= 1'b0;
            else if (checkpoint) begin
                pend_v <= 1'b1;
                pend   <= m_msg;
            end else if (pend_ok) pend_v <= 1'b0;
            if (step == S_RESET)     prev <= '0;
            else if (hit && barrier) prev <= msg;
            if (step == S_RESET) begin
                rx_dn <= '0;
                rx_up <= '0;
            end else if (simple && m_msg inside {M_RMB_APPLY, M_REP_APPLY}) begin
                rx_dn <= moved_down(m_data[31:0]);
                rx_up <= moved_up(m_data[31:0]);
            end
        end
    always_ff @(posedge clk) begin
        if (service) job <= m_msg;
        if (simple) begin
            rs_msg  <= answer_to(m_msg);
            rs_info <= '0;
            rs_has  <= m_msg == M_PARAM;
            rs_ok   <= m_data == PARAM;
        end else if (job_done) begin
            rs_msg  <= answer_to(job);
            rs_info <= !job_ok || job == M_TEST ? '0 : job == M_RCLK ? INFO_CLK_OK : 16'h0001;
            rs_has  <= job == M_TEST;
        end else if (pend_ok) begin
            rs_msg  <= answer_to(pend);
            rs_info <= pend == M_PHYRETRAIN ? INFO_SPEEDIDLE : '0;
            rs_has  <= 1'b0;
        end
    end

    // ---------------------------------------------------------------- one message at a time to the sideband
    assign rs_take = !q_valid && rs_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            asked   <= 1'b0;
            rq_v    <= 1'b0;
            q_valid <= 1'b0;
            q_rs    <= 1'b0;
            opened  <= 1'b0;
        end else begin
            if (!(step inside {S_LINIT, S_ACTIVE}))                        opened <= 1'b0;
            else if (q_done && q_rs && q_msg == answer_to(M_RDI_ACTIVE))   opened <= 1'b1;
            if (q_done) q_valid <= 1'b0;
            if (!q_valid && (rs_v || (rq_v && next == step))) begin
                q_valid <= 1'b1;
                q_rs    <= rs_v;
                if (!rs_v) rq_v <= 1'b0;
            end
            if (ask && may_ask && (!asked || retry || (step == S_OOR && q_done))) begin
                asked <= 1'b1;
                rq_v  <= 1'b1;
            end
            if (hit) asked <= 1'b0;                 // a result that was not good enough is asked for again
            if (next != step) begin
                asked <= 1'b0;
                rq_v  <= 1'b0;
            end
        end
    always_ff @(posedge clk)
        if (!q_valid) begin
            q_msg  <= rs_v ? rs_msg  : msg;
            q_info <= rs_v ? rs_info : step == S_PHYRT ? INFO_SPEEDIDLE : '0;
            q_has  <= rs_v ? rs_has  : step inside {S_PARAM, S_APPLY};
        end
    always_comb
        if (q_rs) q_data = q_msg == answer_to(M_TEST) ? job_good : rs_ok ? PARAM : '0;
        else      q_data = q_msg == M_PARAM ? PARAM : SB_W'(o_map);

    // ---------------------------------------------------------------- lane repair of my transmitter
    lanes_t     dead, dead_new;                     // pins, not lanes
    logic [6:0] pos;
    logic       spare_bad;
    always_comb begin
        spare_bad = 1'b0;
        for (int p = 0; p < LANES; p++)
            dead_new[p] = !tx_dn[p] && !tx_up[p] && !m_data[p];
        for (int h = 0; h < LANES/HALF; h++) begin
            for (int p = 0; p < HALF-1; p++) begin
                if (tx_dn[h*HALF+p+1]) dead_new[h*HALF+p]   = !m_data[h*HALF+p+1];
                if (tx_up[h*HALF+p])   dead_new[h*HALF+p+1] = !m_data[h*HALF+p];
            end
            if (tx_dn[h*HALF]        && !m_data[h*HALF])        spare_bad = 1'b1;
            if (tx_up[h*HALF+HALF-1] && !m_data[h*HALF+HALF-1]) spare_bad = 1'b1;
        end
    end
    assign scan_end = pos[6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            dead   <= '0;
            pos    <= '0;
            no_way <= 1'b0;
            o_map  <= {REDS{SPARE}};
            tx_dn  <= '0;
            tx_up  <= '0;
        end else if (step == S_RESET) begin
            dead   <= '0;
            o_map  <= {REDS{SPARE}};
            tx_dn  <= '0;
            tx_up  <= '0;
        end else if (step == S_TEST && hit) begin
            dead   <= dead | dead_new;
            no_way <= spare_bad;
            pos    <= '0;
            if (!(&m_data)) o_map <= {REDS{SPARE}};
        end else if (step == S_SCAN && !scan_end) begin
            // lane pos stands at bit 0; 64 steps bring everything back to its place
            dead <= {dead[0], dead[LANES-1:1]};
            pos  <= pos + 1'b1;
            if (dead[0]) begin
                if (o_map[{pos[5], 1'b0}] == SPARE)      o_map[{pos[5], 1'b0}] <= 8'(pos[5:0]);
                else if (o_map[{pos[5], 1'b1}] == SPARE) o_map[{pos[5], 1'b1}] <= 8'(pos[5:0]);
                else                                     no_way <= 1'b1;
            end
        end else if (step == S_APPLY && hit) begin
            tx_dn <= moved_down(o_map);
            tx_up <= moved_up(o_map);
        end

    // ---------------------------------------------------------------- outputs that follow the step
    logic fatal;
    logic [9:0] forget;                             // one malformed word is forgiven every 1024 cycles
    assign rx_open = active;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pl_state_sts   <= RDI_RESET;
            pl_inband_pres <= 1'b0;
            pl_trainerror  <= 1'b0;
            pl_stallreq    <= 1'b0;
            pl_trdy        <= 1'b0;
            fatal          <= 1'b0;
            clock          <= 1'b0;
            rx_train       <= 1'b1;
            rx_seed        <= 1'b0;
            tx_en          <= 1'b0;
            tx_pat         <= 1'b0;
            tx_seed        <= 1'b0;
            o_state        <= LS_RESET;
            errs           <= '0;
            forget         <= '0;
        end else begin
            pl_state_sts   <= step == S_DEAD ? RDI_LINKERROR : active ? RDI_ACTIVE : been_up ? RDI_RETRAIN : RDI_RESET;
            pl_inband_pres <= (step == S_LINIT && lp_clk_ack) || (pl_inband_pres && !(step inside {S_RESET, S_TERR, S_DEAD}));
            if (next == S_DEAD && step != S_DEAD && !lp_linkerror && lp_state_req != RDI_LINKERROR
                && !(m_valid && m_msg == M_RDI_LINKERROR)) fatal <= 1'b1;
            pl_trainerror  <= fatal;
            // stays up until the adapter has seen the new state
            pl_stallreq    <= step inside {S_STALL, S_RTREQ} || (pl_stallreq && pl_state_sts == RDI_ACTIVE);
            pl_trdy        <= (step == S_ACTIVE && 32'(tmr) == T_OPEN) || (step == S_STALL && pl_trdy && !lp_stallack);
            clock          <= step == S_CLOCK;
            rx_train       <= !(active || step == S_LINIT);
            rx_seed        <= step == S_LINIT && rx_train;
            tx_seed        <= step == S_LINIT && rx_train;
            tx_en          <= !(step inside {S_RESET, S_CLOCK, S_OOR, S_SBDONE, S_PARAM, S_CAL, S_TERR, S_DEAD});
            tx_pat         <= step inside {S_VAL, S_TEST, S_SCAN, S_APPLY};
            o_state        <= st;
            forget         <= forget + 1'b1;
            if (step != S_ACTIVE)             errs <= '0;
            else if (i_mal && !(&errs))       errs <= errs + 1'b1;
            else if (&forget && errs != '0)   errs <= errs - 1'b1;
        end
endmodule
`default_nettype wire
