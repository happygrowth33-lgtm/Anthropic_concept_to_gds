// eng_lots: the lots of tokens in work, from the first copied word to the last stored result.
//
//   FREE -> COPY -> GU_RUN -> D_WAIT -> D_RUN -> RETIRE -> FREE
//
// COPY    the inputs of gate and up travel to the channels. Everything the channels receive passes
//         the dispatcher's end of the chain, so counting there tells when a lot is complete; a
//         command that is sent afterwards arrives after the last word.
// GU_RUN  the channels work on the gate+up part. Their results, the inputs of the down part, pass here
//         as well and are counted in the same way. Then the space of the gate+up inputs is free again.
// D_RUN   the channels work on the down part; EV_DOWN says that all of them have stored its results.
// RETIRE  the tokens of the lot are ticked off (eng_retire).
//
// Lots of one expert run one after the other: the weights of a part stay in the ring until its last lot is through.
// The table is walked round and round, one lot per cycle; a step takes four cycles, a round eight.
`default_nettype none
module eng_lots import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [1:0][LN_W:0]  cfg_lines,      // inputs / 64 of a gate+up and of a down part
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,     // where the spaces for them start
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [HM_W-1:0]     cfg_rdown,      // HBM words of the gate+up part of a resident expert
    // new lot
    input  wire                 op_valid,
    input  wire  [Q_W-1:0]      op_q,
    input  wire  [S_W-1:0]      op_s,
    input  wire  [E_W-1:0]      op_e,
    input  wire                 op_res,
    input  wire  [ROW_W:0]      op_tok,
    input  wire                 op_last,
    input  wire  [ID_W:0]       op_row,
    input  wire  [1:0][PN_W-1:0] op_part,
    input  wire  [HM_W-1:0]     op_addr,
    output logic [NQ-1:0]       q_free,
    output logic [NS-1:0]       s_free,
    input  wire  [1:0]          layer,          // modulo 4
    // what passes at the start of the chain, and what the channels report
    input  wire  [3:0]          w_valid,
    input  wire  [3:0][Q_W-1:0] w_q,
    input  wire  [PN_W-1:0]     n_part,         // parts known to all channels
    input  wire  [NQ-1:0]       ev_down,
    // commands
    output logic                lc_valid,
    input  wire                 lc_ready,
    output logic                lc_job,         // for a resident expert
    output tk_t                 lc_tk,
    output rj_t                 lc_rj,
    // lots whose results are complete
    output logic [NQ-1:0]       rt_valid,
    output logic [NQ-1:0][ROW_W:0] rt_tok,
    input  wire                 rt_done,
    input  wire  [Q_W-1:0]      rt_q
);
    localparam int C_W = ROW_W + 1 + LN_W + 1 + 2;                  // words of a lot
    typedef enum logic [2:0] {FREE, COPY, GU_RUN, D_WAIT, D_RUN, RETIRE} st_t;
    typedef struct packed {
        logic [E_W-1:0]       e;
        logic                 res, last;
        logic [ROW_W:0]       tok;
        logic [S_W-1:0]       s;
        logic [ID_W:0]        row;
        logic [1:0][PN_W-1:0] part;
        logic [HM_W-1:0]      addr;
        logic [Q_W-1:0]       pred;                                 // the expert's lot before this one
    } lot_t;
    st_t  [NQ-1:0]           st;
    lot_t [NQ-1:0]           lot;
    logic [NQ-1:0]           pv, newest;                            // the lot before is still in work; no later one yet
    logic [NQ-1:0][C_W-1:0]  cnt;                                   // words of this phase that have passed
    always_comb
        for (int i = 0; i < NQ; i++) begin
            q_free[i]   = st[i] == FREE;
            rt_valid[i] = st[i] == RETIRE;
            rt_tok[i]   = lot[i].tok;
        end

    // --------------------------------------------------------------- the round
    // 0: read a lot   1: how many words, which part   2: compare   3: act, on the state seen in 0
    logic [Q_W-1:0]     n0, n1, n2, n3;
    lot_t               l1, l2, l3;
    st_t                s1, s2, s3;
    logic               d2, d3;                                     // it is about the down part
    logic               ok1, ok2, ok3;                              // the lot before is far enough
    logic [C_W-1:0]     want2;
    logic               full3, known3;
    logic [HM_W-1:0]    addr2, addr3;
    logic               go, ahead;
    logic [PN_W-1:0]    apart;
    st_t                pst;
    assign pst   = st[lot[n0].pred];
    assign apart  = l2.part[d2] - n_part;
    assign go    = ok3 && (l3.res || known3) && (!lc_valid || lc_ready);
    assign ahead = (s3 == COPY && full3 && go) || (s3 == D_WAIT && go);
    assign d3    = s3 != COPY;
    assign d2    = s2 != COPY;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) n0 <= '0;
        else        n0 <= n0 + 1'b1;
    always_ff @(posedge clk) begin
        n1     <= n0;
        l1     <= lot[n0];
        s1     <= st[n0];
        ok1    <= !pv[n0] || pst == RETIRE || (st[n0] == COPY && (pst == D_WAIT || pst == D_RUN));
        n2     <= n1;
        l2     <= l1;
        s2     <= s1;
        ok2    <= ok1;
        want2  <= {(ROW_W+LN_W+2)'(l1.tok) * (ROW_W+LN_W+2)'(cfg_lines[s1 == GU_RUN]), 2'b00};
        addr2  <= l1.addr + (s1 != COPY ? cfg_rdown : '0);
        n3     <= n2;
        l3     <= l2;
        s3     <= s2;
        ok3    <= ok2;
        full3  <= cnt[n2] == want2;
        known3 <= apart[PN_W-1];                                     // the part's number is below n_part
        addr3  <= addr2;
    end

    logic [NQ-1:0][2:0] pass;                                       // words of a lot that pass in this cycle
    always_ff @(posedge clk)
        for (int i = 0; i < NQ; i++) begin
            automatic logic [2:0] k = '0;
            for (int l = 0; l < 4; l++) k += 3'(w_valid[l] && w_q[l] == Q_W'(i));
            pass[i] <= k;
        end

    logic [NQ-1:0] same;
    always_comb for (int i = 0; i < NQ; i++) same[i] = st[i] != FREE && !lot[i].res && !op_res && lot[i].e == op_e && newest[i];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= {NQ{FREE}};
            s_free   <= '1;
            pv       <= '0;
            lc_valid <= 1'b0;
        end else begin
            if (lc_ready) lc_valid <= 1'b0;
            if (ahead) begin
                lc_valid <= 1'b1;
                st[n3]   <= s3 == COPY ? GU_RUN : D_RUN;
            end
            if (s3 == GU_RUN && full3) begin
                st[n3]       <= D_WAIT;
                s_free[l3.s] <= 1'b1;
            end
            for (int i = 0; i < NQ; i++) if (ev_down[i]) st[i] <= RETIRE;
            if (rt_done) begin
                st[rt_q] <= FREE;
                for (int i = 0; i < NQ; i++) if (lot[i].pred == rt_q) pv[i] <= 1'b0;
            end
            if (op_valid) begin
                st[op_q]     <= COPY;
                s_free[op_s] <= 1'b0;
                pv[op_q]     <= 1'b0;
                for (int i = 0; i < NQ; i++) if (same[i] && !(rt_done && rt_q == Q_W'(i))) pv[op_q] <= 1'b1;
            end
        end
    always_ff @(posedge clk) begin
        for (int i = 0; i < NQ; i++) cnt[i] <= cnt[i] + C_W'(pass[i]);
        if ((s3 == GU_RUN && full3) || (s3 == COPY && ahead)) cnt[n3] <= '0;
        if (ahead) begin
            lc_job <= l3.res;
            lc_tk  <= '{kind: d3, q: n3, tok: l3.tok, last: l3.last, x: d3 ? cfg_qa[n3] : cfg_sa[l3.s], row: l3.row, part: l3.part[d3]};
            lc_rj  <= '{kind: d3, q: n3, tok: l3.tok, layer: layer, x: d3 ? cfg_qa[n3] : cfg_sa[l3.s], row: l3.row, addr: addr3};
        end
        if (op_valid) begin
            cnt[op_q]      <= '0;
            lot[op_q]      <= '{e: op_e, res: op_res, last: op_last, tok: op_tok, s: op_s, row: op_row, part: op_part, addr: op_addr, pred: '0};
            newest[op_q]   <= 1'b1;
            for (int i = 0; i < NQ; i++)
                if (same[i]) begin
                    lot[op_q].pred <= Q_W'(i);
                    newest[i]      <= 1'b0;
                end
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_open: assert property (@(posedge clk) disable iff (!rst_n) op_valid |-> st[op_q] == FREE && s_free[op_s] && op_tok != '0);
    a_one:  assert property (@(posedge clk) disable iff (!rst_n) op_valid |-> $onehot0(same));
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) lc_valid && !lc_ready |=> lc_valid && $stable({lc_job, lc_tk, lc_rj}));
    for (genvar i = 0; i < NQ; i++) begin : chk
        a_down: assert property (@(posedge clk) disable iff (!rst_n) ev_down[i] |-> st[i] == D_RUN);
        a_word: assert property (@(posedge clk) disable iff (!rst_n) pass[i] != '0 |-> st[i] == COPY || st[i] == GU_RUN);
        a_many: assert property (@(posedge clk) disable iff (!rst_n) cnt[i] <= C_W'({lot[i].tok, 2'b00}) * C_W'(cfg_lines[st[i] == GU_RUN]) || st[i] == FREE);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
