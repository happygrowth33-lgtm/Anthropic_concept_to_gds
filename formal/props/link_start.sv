// The start of the link: both ends reach ENABLED within K cycles once both FDIs are Active, whatever comes first; the same
// after a deactivation, with data just before it; no message is ever refused as invalid; nothing of an old session is left.
//
// What is real: AOU_ACTIVATION_CTRL at both ends, and four pieces of text that run.py takes out of the RTL files (`take` in proofs.py):
//   pending_base, pending_npu   what counts as "something waits" (hbf_link_rx, npu_host_rx): the own start waits for its end
//   waits_base, waits_npu       the message that waits: activation first, then the CrdtGrant (hbf_link_ctl, npu_host_ctl)
// What is a model: the transmitters, the adapters and the wires. A flit is reduced to its kind. Between the choice of a message at one
// end and pl_valid at the other one there are up to N flits; each arrives 1 to D cycles after it was chosen, in order; a message that
// waits is chosen after at most T cycles. More than N are under way only if they are empty or hold nothing but credits.
// Taken out: the time-outs of 2**18 cycles and more (a_wait shows that no wait comes near them), and the pause of 8 cycles or more that
// a deactivation waits for (it may come at once).
`default_nettype none
package link_start_pkg;
    typedef enum logic [2:0] {EMPTY, CREDITS, GRANT, DATA, ACT_REQ, ACT_ACK, DEACT_REQ, DEACT_ACK} kind_t;
    typedef struct packed {
        logic  tag;             // session in which it was sent, counted modulo 2
        logic  runs;            // its last message goes on in the next flit
        kind_t kind;
    } flit_t;
endpackage

// ------------------------------------------------------------------------------------------------ one end
module link_end
    import link_start_pkg::*;
#(
    parameter bit BASE = 1'b1                   // the base die (hbf_link_ctl, hbf_link_rx), or the NPU (npu_host_ctl, npu_host_rx)
) (
    input  wire          clk, rst_n,
    input  wire          active,                // the own FDI is Active
    input  wire          sw_we,                 // software (at first hbf_link_cfg) writes {stop, start}
    input  wire  [1:0]   sw_wd,
    input  wire          clean, accept,         // NPU: every request has been answered; one has just come
    input  wire          waits,                 // a request or write data is in the receiver, and shows
    input  wire          pl_valid, pl_flit_cancel,
    input  flit_t        pl_flit,
    output logic         misc_valid,
    output kind_t        misc_kind,
    input  wire          misc_ready,
    output logic         commit,                // a good flit, one cycle after it came
    output flit_t        f,
    output logic         enabled, disabled, leaving, start, stop, go, count, on, was, pending, act_valid, grant_valid, error, rest
);
    logic         av, ar, ap, mv, gv, req_on, rsp_on, req_go, rsp_go, act_v;
    logic [3:0]   ao, act_op;
    logic [79:0]  act_m, crd_m, misc;

    // the two bits of AOU_INIT: hardware clears start in ENABLED and stop in DISABLED (AOU_CORE_SFR)
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {stop, start} <= '0;
        else begin
            start <= sw_we ? sw_wd[0] : start && !enabled;
            stop  <= sw_we ? sw_wd[1] : stop && !disabled;
        end

    AOU_ACTIVATION_CTRL u_act (
        .I_CLK(clk), .I_RESETN(rst_n), .I_UCIE_INIT_DONE(active), .I_ACTIVATE_START(start),
        .I_ACTMSG_ACTIVATION_OP(act_op), .I_ACTMSG_PROPERTYREQ(1'b0), .I_ACTMSG_VALID(act_valid), .I_ACTMSG_PROFILE('0),
        .O_PROFILE_RMT(), .O_PROFILE_RMT_WE(),
        .O_ACTMSG_ACTIVATION_OP(ao), .O_ACTMSG_PROPERTYREQ(ap), .O_ACTMSG_VALID(av), .I_ACTMSG_READY(ar),
        .I_DEACTIVATE_TIME_OUT_VALUE(3'd0), .I_DEACTIVATE_START(stop), .I_DEACTIVATE_FORCE(1'b0),
        .I_TX_PENDING(1'b0), .I_TX_AXI_TR_PENDING(1'b0),
        .I_SLV_BUS_CLEANY_COMPLETE(BASE || clean), .I_SLV_REQ_ACCEPT(!BASE && accept),
        .I_AOU_RX_FIFO_PENDING(pending), .I_CRDTGRANT_VALID(grant_valid),
        .I_ACK_TIME_OUT_VALUE(3'd0), .I_MSGCREDIT_TIME_OUT_VALUE(3'd0),
        .O_ACT_ACK_ERR(), .O_DEACT_ACK_ERR(), .O_INVALID_ACTMSG_INFO(), .O_INVALID_ACTMSG_ERR(error), .O_MSGCREDIT_ERR(),
        .O_CRD_COUNT_EN(count), .O_REQ_CRD_ADVERTISE_EN(req_on), .O_TX_REQ_CREDITED_MESSAGE_EN(req_go), .O_RSP_CRD_ADVERTISE_EN(rsp_on),
        .O_TX_RSP_CREDITED_MESSAGE_EN(rsp_go), .O_STATUS_DISABLED(disabled), .O_RP_MAP_LOCK(), .O_STATUS_ENABLED(enabled),
        .O_STATUS_DEACTIVATE(leaving), .O_INT_ACTIVATE_START(), .O_INT_DEACTIVATE_START(), .O_INT_FDI_LINK_DOWN(), .O_DEACTIVATE_PROPERTY());

    // the CrdtGrant, once a session: hbf_link_give, npu_host_give
    assign on    = BASE ? req_on : rsp_on;
    assign go    = BASE ? rsp_go : req_go;
    assign gv    = on && !was;
    assign crd_m = 80'h08;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) was <= 1'b0;
        else        was <= on;
    if (BASE) begin : base
`include "waits_base.svh"
    end else begin : npu
`include "waits_npu.svh"
    end
    // as the other end reads it
    assign misc_kind = misc[7:4] == 4'd0 && misc[3:1] == 3'b010 ? kind_t'({1'b1, misc[14:13]}) : misc[7:4] == 4'd0 && misc[3:1] == 3'b100 ? GRANT : EMPTY;

    // the receiver: one register, one cycle to cancel, then the messages
    logic fv, a_data;
    assign commit = fv && !pl_flit_cancel && f.kind != EMPTY;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {fv, act_valid, grant_valid, rest, a_data} <= '0;
        else begin
            fv          <= pl_valid;
            act_valid   <= commit && f.kind[2];
            grant_valid <= commit && f.kind == GRANT;
            a_data      <= commit && f.kind == DATA && !f.runs;
            if (commit) rest <= f.runs;
        end
    always_ff @(posedge clk) begin
        if (pl_valid) f      <= pl_flit;
        if (fv)       act_op <= {2'b00, f.kind[1:0]};
    end
    if (BASE) begin : wait_base
        wire [3:0] run    = {4{rest}};
        wire [1:0] k_s    = {2{rest}};
        wire       late   = rest;
        wire       q_pend = waits;
        wire       w_pend = waits;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) pending <= 1'b0;
            else        pending <=
`include "pending_base.svh"
            ;
    end else begin : wait_npu
        wire [5:0] a_over = {6{rest}};
        wire [2:0] a_v    = {3{a_data}};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) pending <= 1'b0;
            else        pending <=
`include "pending_npu.svh"
            ;
    end
endmodule

// ------------------------------------------------------------------------------------------------ one direction
module link_way
    import link_start_pkg::*;
#(
    parameter int N = 3,
    parameter int D = 4                         // 0: any delay
) (
    input  wire          clk, rst_n,
    input  wire          run,                   // both FDIs are Active: from now on the flits age
    input  wire          push,
    input  flit_t        in,
    output logic         room, none,
    input  wire          move,                  // open: the oldest one arrives
    output logic         pop,
    output flit_t        out
);
    flit_t [N-1:0]      q;                      // the oldest one at 0
    logic  [N-1:0][3:0] age;
    logic  [2:0]        n;
    wire   [2:0]        at = n - 3'(pop);
    assign none = n == '0;
    assign room = n != 3'(N);
    assign pop  = !none && move;
    assign out  = q[0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) n <= '0;
        else        n <= at + 3'(push);
    always_ff @(posedge clk) for (int i = 0; i < N; i++)
        if (push && at == 3'(i))  {q[i], age[i]} <= {in, 4'd0};
        else begin
            if (pop && i < N - 1) q[i]   <= q[i + 1 < N ? i + 1 : i];
            if (D != 0)           age[i] <= (pop && i < N - 1 ? age[i + 1 < N ? i + 1 : i] : age[i]) + 4'(run);
        end
`ifdef ONCE
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    for (genvar i = 0; i < N; i++) begin : each
        always @(posedge clk) if (seen && rst_n) begin
            h_place: assert (n <= 3'(N));
            h_plain: assert (3'(i) >= n || (q[i].kind != DATA && !q[i].runs));
        end
    end
`endif
    if (D != 0) begin : bound
        always @(posedge clk) begin
            r_delay: assume (none || !run || age[0] < 4'(D - 1) || move);
            if (rst_n) h_room: assert (n <= 3'(N));
        end
    end
endmodule

// ------------------------------------------------------------------------------------------------ both ends
module link_start
    import link_start_pkg::*;
#(
    parameter int N = 3,
    parameter int D = 4,
    parameter int T = 1,
    parameter int K = 2 * (D + T) + 8,          // cycles from "both may" to "both are"; without D rounds, see below
    parameter int G = 2 * (D + T) + 8,          // cycles of a wait that has a time-out: from a request to its answer, from there to the first CrdtGrant
    parameter bit EMPTIES = 1'b1                // the NPU has the open core: it sends empty flits, in any cycle
) (
    // everything is open; index 0: the base die, 1: the NPU
    input wire             clk, rst_n,
    input wire  [1:0]      active, sw_we, take, move, broken, give, runs,
    input wire             new_req, serve, gap,
    input wire  [1:0][1:0] sw_wd, pick
);
    logic  [1:0]           misc_valid, misc_ready, commit, enabled, disabled, leaving, start, stop, go, count, on, was, pending, act_valid, grant_valid, error, rest;
    logic  [1:0]           push, room, none, pop, tail, tx_en, mcv, has, cancel, dis_q, tag, now;
    logic  [1:0][1:0]      there, to_go;        // base: requests in the receiver, answers that wait; NPU: requests on their way, not yet sent
    kind_t [1:0]           misc_kind;
    flit_t [1:0]           f, in, out;
    logic                  clean, accept, run;
    assign run = &active;

    link_end #(.BASE(1'b1)) base (.clk, .rst_n, .active(active[0]), .sw_we(sw_we[0]), .sw_wd(sw_wd[0]), .clean(1'b1), .accept(1'b0),
        .waits(there[0] != '0 && !gap), .pl_valid(pop[1] || (broken[0] && !pop[1])), .pl_flit_cancel(cancel[0]), .pl_flit(out[1]), .misc_valid(misc_valid[0]), .misc_kind(misc_kind[0]),
        .misc_ready(misc_ready[0]), .commit(commit[0]), .f(f[0]), .enabled(enabled[0]), .disabled(disabled[0]), .leaving(leaving[0]), .start(start[0]),
        .stop(stop[0]), .go(go[0]), .count(count[0]), .on(on[0]), .was(was[0]), .pending(pending[0]), .act_valid(act_valid[0]), .grant_valid(grant_valid[0]),
        .error(error[0]), .rest(rest[0]));
    link_end #(.BASE(1'b0)) npu (.clk, .rst_n, .active(active[1]), .sw_we(sw_we[1]), .sw_wd(sw_wd[1]), .clean, .accept,
        .waits(1'b0), .pl_valid(pop[0] || (broken[1] && !pop[0])), .pl_flit_cancel(cancel[1]), .pl_flit(out[0]), .misc_valid(misc_valid[1]), .misc_kind(misc_kind[1]),
        .misc_ready(misc_ready[1]), .commit(commit[1]), .f(f[1]), .enabled(enabled[1]), .disabled(disabled[1]), .leaving(leaving[1]), .start(start[1]),
        .stop(stop[1]), .go(go[1]), .count(count[1]), .on(on[1]), .was(was[1]), .pending(pending[1]), .act_valid(act_valid[1]), .grant_valid(grant_valid[1]),
        .error(error[1]), .rest(rest[1]));

    for (genvar e = 0; e < 2; e++) begin : way
        link_way #(.N(N), .D(D)) u_way (.clk, .rst_n, .run, .push(push[e]), .in(in[e]), .room(room[e]), .none(none[e]), .move(move[e]), .pop(pop[e]), .out(out[e]));
        // the transmitter: the rest of a message first, then a message that waits, then data, credits, or an empty flit
        wire data = tail[e] || (has[e] && tx_en[e] && !misc_valid[e] && pick[e] == 2'd1);
        wire cred = mcv[e] && !misc_valid[e] && !data && pick[e] == 2'd2;
        wire none_of = !data && !cred && !misc_ready[e] && pick[e] == 2'd3;
        assign misc_ready[e] = misc_valid[e] && !tail[e] && room[e] && take[e];
        assign push[e]       = room[e] && (data || cred || misc_ready[e] || (none_of && e == 1 && EMPTIES));
        assign in[e]         = '{tag: now[e], runs: data && !tail[e] && runs[e], kind: misc_ready[e] ? misc_kind[e] : data ? DATA : cred ? CREDITS : EMPTY};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {tail[e], tx_en[e], mcv[e], cancel[e]} <= '0;
            else begin
                if (push[e] && in[e].kind != EMPTY) tail[e] <= in[e].runs;
                tx_en[e]  <= go[e];
                mcv[e]    <= !disabled[e] && ((mcv[e] && !(push[e] && in[e].kind == CREDITS)) || (on[e] && was[e] && give[e]));
                cancel[e] <= broken[e] && !pop[!e];
            end
        // sessions
        assign now[e] = tag[e] ^ (disabled[e] && !dis_q[e]);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {tag[e], dis_q[e]} <= 2'b01;
            else        {tag[e], dis_q[e]} <= {now[e], disabled[e]};
    end

    // --------------------------------------------------------- requests and answers, up to three on their way
    wire sent_q = push[1] && in[1].kind == DATA && !in[1].runs;         // a request has left the NPU, has come to the base die, was served, ...
    wire came_q = commit[0] && f[0].kind == DATA && !f[0].runs;
    wire done_q = there[0] != '0 && serve;
    wire sent_a = push[0] && in[0].kind == DATA && !in[0].runs;
    wire came_a = commit[1] && f[1].kind == DATA && !f[1].runs;
    wire new_q  = new_req && there[1] != 2'd3;
    assign has  = {to_go[1] != '0, to_go[0] != '0};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {there, to_go, clean, accept} <= '0;
        else begin
            there[0] <= there[0] + 2'(came_q) - 2'(done_q);
            to_go[0]  <= to_go[0] + 2'(done_q) - 2'(sent_a);
            there[1] <= there[1] + 2'(new_q) - 2'(came_a);
            to_go[1]  <= to_go[1] + 2'(new_q) - 2'(sent_q);
            clean     <= there[1] == '0;                               // as in npu_host
            accept    <= new_q;
        end

    // --------------------------------------------------------- the time it takes
    logic [1:0]  able;                          // the own FDI is Active and the start is asked for, or the end is ENABLED
    logic        waiting, all;
    logic [3:0]  met;
    logic [6:0]  cnt;
    logic [1:0]      owed;                      // an answer or the first CrdtGrant is waited for, with a time-out
    logic [1:0][5:0] cr;                        // for so many cycles
    logic [1:0][2:0] held;
    assign able    = active & ((start & ~leaving) | enabled);
    assign waiting = &able && !(&enabled);
    // without a bound for the delays: rounds. In a round every direction has moved, and every message that waited in it was chosen, at least once
    wire [3:0] did = {none | pop, ~misc_valid | misc_ready};
    assign all = &(met | did);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {met, cnt, cr, held} <= '0;
        else begin
            met <= !waiting || all ? '0 : met | did;
            cnt <= !waiting ? '0 : cnt + 7'(D != 0 || all);
            for (int e = 0; e < 2; e++) begin
                cr[e]   <= run && owed[e] ? cr[e] + 6'(D != 0) : '0;
                held[e] <= run && misc_valid[e] && !misc_ready[e] ? held[e] + 3'(D != 0) : '0;
            end
        end
    assign owed = {npu.u_act.r_act_req_send || npu.u_act.r_deact_req_send || npu.u_act.r_act_ack_receive,
                   base.u_act.r_act_req_send || base.u_act.r_deact_req_send || base.u_act.r_act_ack_receive};

    logic [6:0] last;
    always_ff @(posedge clk) last <= cnt;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    logic [1:0] act_q;
    always_ff @(posedge clk) act_q <= active;
    logic [1:0] tag_q;                          // session of the message that is looked at
    logic [1:0] cred_q, data_q;                 // the flit of the cycle before held credits, data
    always_ff @(posedge clk) for (int e = 0; e < 2; e++) {tag_q[e], cred_q[e], data_q[e]} <= {f[e].tag, commit[e] && f[e].kind == CREDITS, commit[e] && f[e].kind == DATA};
    logic [1:0] fresh;                          // the deactivation ends in this cycle: what comes now belongs to the next session
    assign fresh = {npu.u_act.w_deact_done, base.u_act.w_deact_done};
    logic [1:0] asked;                          // it has been chosen in this session
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) asked <= '0;
        else for (int e = 0; e < 2; e++) asked[e] <= (asked[e] && !(leaving[e])) || (misc_ready[e] && misc_kind[e] == ACT_REQ);

    logic [1:0] plain;                          // the receiver has looked at a flit in the cycle before
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) plain <= '0;
        else        plain <= {pop[0] || broken[1], pop[1] || broken[0]};
    for (genvar e = 0; e < 2; e++) begin : each_end     // one block per end: in a loop of statements only one of them would stay in the model
        always @(posedge clk) begin
            r_stays:  assume (!seen || !act_q[e] || active[e]);                                 // once Active, always Active
            r_start:  assume (!sw_we[e] || !start[e] || enabled[e] || sw_wd[e][0]);             // a start is not taken back
            r_stop:   assume (!sw_we[e] || !sw_wd[e][1] || enabled[e] || leaving[e]);           // a stop is for a session
            r_choose: assume (D == 0 || !run || held[e] < 3'(T) || misc_ready[e] || tail[e]);
`ifdef ONCE
            r_once:   assume (!sw_we[e] || !sw_wd[e][1]);                                       // no deactivation at all
`endif
            if (seen && rst_n) begin
                a_wait: assert (cr[e] <= 6'(G));
                // no message is refused, so neither end asks for a new link without a cause
                a_valid: assert (!error[e]);
                // one ActivateReq per session
                a_once: assert (!(misc_ready[e] && misc_kind[e] == ACT_REQ && asked[e]));
                // whatever is taken belongs to the session in which it was sent
                a_act:  assert (!act_valid[e] || tag_q[e] == (now[e] ^ fresh[e]));
                a_cred: assert (!((grant_valid[e] || cred_q[e]) && count[e]) || tag_q[e] == now[e]);
                a_data: assert (!(commit[e] && f[e].kind == DATA) || (f[e].tag == now[e] && !disabled[e]));
                a_kind: assert (!misc_valid[e] || misc_kind[e] != EMPTY);
`ifdef ONCE
                // nothing that comes before the first request holds up the own start: no empty flit, no broken one, no message of the start
                a_quiet: assert (!pending[e]);
                h_none:  assert (there[e] == '0 && to_go[e] == '0 && !tail[e] && !rest[e]);
                h_flit:  assert (!plain[e] || cancel[e] || (f[e].kind != DATA && !f[e].runs));
`endif
            end
        end
    end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        r_run:  assume (!seen || rst_n);
        r_long: assume (!npu.u_act.w_lp_linkerror_start && !base.u_act.w_lp_linkerror_start || error != '0);
`ifdef ONCE
        r_none: assume (!new_req);
`endif
`ifdef UNBROKEN
        r_good: assume (broken == '0);                                                          // no flit is cancelled
`endif
`ifdef EVERY
        r_every: assume (pick[1] == 2'd3 && take == '1 && move == '1);                          // the NPU sends a flit in every cycle, an empty one when it has nothing to say; no wait anywhere
`endif
        if (seen && rst_n) begin
            // both may, so both will be, soon
            a_start:  assert (cnt <= 7'(K));
            // no start while something of an older session waits: at the end of a session there is nothing left, at either end
            a_left:   assert ((!disabled[0] || (there[0] == '0 && !rest[0] && to_go[0] == '0 && !tail[0])) && (!disabled[1] || (there[1] == to_go[1] && !rest[1] && !tail[1])));

            c_both:   cover (&enabled);
            c_late:   cover (&enabled && cnt == '0 && last == 7'(K));           // the bound is reached
            c_first:  cover (act_valid[0] && !active[0] && start[0]);           // the ActivateReq is there before the own FDI
            c_empty:  cover (f[0].kind == EMPTY && base.fv && !active[0]);      // so is an empty flit
`ifndef ONCE
            c_second: cover (&enabled && &tag);                                 // a second session
            c_next:   cover (act_valid[0] && fresh[0]);                         // an ActivateReq right behind the DeactivateAck
            c_tail:   cover (commit[1] && f[1].kind == DEACT_REQ && data_q[1]);            // data right before a DeactivateReq
`endif
        end
    end
endmodule
`default_nettype wire
