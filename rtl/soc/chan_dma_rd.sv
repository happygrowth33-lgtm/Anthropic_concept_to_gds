// chan_dma_rd: copies from flash to HBM: orders of up to 8 groups of four pages, the words that come back for them, and the pages that were lost.
//
//   order    page, groups --> npu_mid_copy, between the parts of the experts. Up to 8 orders are under way; what they are for stands in the table here.
//   words    come in the order of the orders, a beat of all four lanes in each. A page of 4 KiB wants its beats behind each other, so four words
//            (a set) are turned in a memory of four banks: beat r of lane q stands in bank q + r. Groups for the experts in HBM stay as they come.
//   lost     A lane gives a lost page up with an event before its words leave. The table says for whom it was. After the last word of an order a
//            question goes to the flash end; when its reply is here no event of this order can be on the way any more, and the order is closed.
// Beside the weights (win = 0) `share` limits both the groups under way, share / 4 of 64, and the words, share / 256 of what the wires carry.
`default_nettype none
module chan_dma_rd #(
    parameter int A_W = 25
) (
    input  wire              clk,
    input  wire              rst_n,
    input  wire  [7:0]       share,
    input  wire              win_ok,            // an order may start that waits for a window
    // runs of the two contexts, [1] in the window
    input  wire  [1:0]       ru_v,
    input  wire  [1:0][21:0] ru_page,
    input  wire  [1:0][1:0]  ru_lane,
    input  wire  [1:0][15:0] ru_left,
    input  wire  [1:0][A_W-1:0] ru_gb,
    input  wire  [1:0]       ru_grp,
    output logic [1:0]       ad_v,
    output logic [3:0]       ad_g,
    output logic [1:0]       dec, bad,
    // up the strip
    output logic             co_v,              // order {groups - 1, page}
    input  wire              co_r,
    output logic [24:0]      co_d,
    output logic             qu_v,              // question
    input  wire              qu_r,
    input  wire              re_v,              // reply; not before the last event has been looked at
    // lost pages, at most one in 8 cycles; over: more than could be told
    input  wire              ev_v,
    input  wire  [1:0]       ev_lane,
    input  wire  [3:0]       ev_code,
    input  wire  [21:0]      ev_page,
    input  wire              over,
    output logic             er_v,              // is always taken
    output logic [21:0]      er_page,
    output logic [1:0]       er_lane,
    output logic [3:0]       er_code,
    // words of the copies
    input  wire              fw_valid,
    output logic             fw_ready,
    input  wire  [2047:0]    fw_data,
    // memory for the sets, four banks of 16 x 512
    output logic             t_we,
    output logic [3:0][3:0]  t_wa,
    output logic [3:0][511:0] t_wd,
    output logic             t_re,
    output logic [3:0]       t_ra,
    input  wire  [3:0][511:0] t_rd,
    // to HBM
    output logic             cw_valid,
    input  wire              cw_ready,
    output logic [A_W-1:0]   cw_addr,
    output logic [2047:0]    cw_data
);
    // ------------------------------------------------------------- orders
    typedef struct packed {
        logic [21:0]    page;                   // of a lane, of the first group
        logic [2:0]     n;                      // groups - 1
        logic [A_W-1:0] gb;                     // see chan_dma_ctx
        logic [1:0]     lo, hi;                 // first wanted lane of the first group, last one of the last group
        logic           grp;
    } ord_t;
    ord_t [7:0]       tab;
    logic [7:0]       open, own;                // ordered and not closed; by which context
    logic [3:0]       wp, dp, ep, qp, cp;       // next: order, order whose words come, that HBM has taken, that is asked for, to close
    logic [6:0]       lim, fly;                 // groups beside the weights: allowed, under way
    logic [17:0]      tk;                       // words that may be asked for, in 1/256; negative: nothing may start
    logic [1:0]       ok;
    logic             sel, go, all;
    logic [16:0]      reach;                    // pages from lane 0 of the first group on
    logic [14:0]      grps;
    logic [3:0]       most, n;                  // groups
    ord_t             o;
    logic             d_done;
    logic [3:0]       d_n;                      // groups of the order that has got all its words
    typedef enum logic [2:0] {PICK, LOOK, SIZE, SEND, REST} os_t;
    os_t              os;
    assign grps = 15'((reach + 17'd3) >> 2);
    assign co_v = os == SEND && (!sel || win_ok);
    assign go   = co_v && co_r;
    assign co_d = {o.n, o.page};
    assign ad_g = n;
    assign ad_v = {go && sel, go && !sel};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            os   <= PICK;
            wp   <= '0;
            sel  <= 1'b0;
            lim  <= '0;
            fly  <= '0;
            tk   <= '0;
            ok   <= '0;
            open <= '0;
            own  <= '0;
        end else begin
            lim   <= 7'((9'(share) + 9'd3) >> 2);
            ok[0] <= ru_v[0] && (wp - cp) != 4'd8 && fly < lim && !tk[17];
            ok[1] <= ru_v[1] && (wp - cp) != 4'd8 && win_ok;
            unique case (os)
                PICK:    if (ok != '0) begin sel <= ok[1]; os <= LOOK; end
                LOOK:    os <= !sel && fly >= lim ? PICK : SIZE;        // share may have become smaller since ok was taken
                SIZE:    os <= SEND;
                SEND:    if (co_r || (sel && !win_ok)) os <= REST;      // the window may be shut at any time
                default: os <= PICK;                                    // until ok knows of this order
            endcase
            fly <= fly + (go && !sel ? 7'(n) : 7'd0) - (d_done && !own[dp[2:0]] ? 7'(d_n) : 7'd0);
            tk  <= (tk[17] ? tk + 18'(share) : tk) - (go && !sel ? {n, 14'd0} : 18'd0);
            wp  <= wp + 4'(go);
            if (re_v) open[cp[2:0]] <= 1'b0;
            if (go) begin
                open[wp[2:0]] <= 1'b1;
                own[wp[2:0]]  <= sel;
            end
        end
    assign all = grps <= 15'(most);
    always_ff @(posedge clk) begin
        if (os == LOOK) begin
            {o.page, o.gb, o.lo, o.grp} <= {ru_page[sel], ru_gb[sel], ru_lane[sel], ru_grp[sel]};
            reach <= 17'(ru_lane[sel]) + 17'(ru_left[sel]);
            most  <= sel || lim - fly >= 7'd8 ? 4'd8 : 4'(lim - fly);
        end
        if (os == SIZE) begin
            n    <= all ? grps[3:0] : most;
            o.n  <= all ? 3'(grps[3:0] - 4'd1) : 3'(most - 4'd1);
            o.hi <= all ? 2'(reach[1:0] - 2'd1) : 2'd3;
        end
        if (go) tab[wp[2:0]] <= o;
    end

    // ------------------------------------------------------------- words into the memory of the sets
    logic             d_on, d_first, d_last, take;
    logic [A_W-1:0]   d_gb;
    logic [2:0]       d_left;                   // groups behind this one
    ord_t             d;
    logic [5:0]       beat;
    logic [1:0]       ws, rs;                   // set that is filled, set that is read
    logic [2:0]       sets;                     // full ones
    typedef struct packed {logic [A_W-1:0] a; logic [1:0] lo, hi; logic grp, stop;} set_t;
    set_t [3:0]       sq;
    logic             s_put, s_get;
    logic [3:0][511:0] fw;                      // beat of each lane
    assign fw       = fw_data;
    assign fw_ready = d_on && !sets[2];
    assign take     = fw_valid && fw_ready;
    assign d_last   = d_left == '0;
    assign d_done   = take && beat == '1 && d_last;
    assign s_put    = take && beat[1:0] == '1;
    assign t_we     = take;
    always_comb
        for (int k = 0; k < 4; k++) begin
            t_wa[k] = {ws, d.grp ? beat[1:0] : 2'(k) - beat[1:0]};
            t_wd[k] = fw[d.grp ? 2'(k) : 2'(k) - beat[1:0]];
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            d_on <= 1'b0;
            dp   <= '0;
            beat <= '0;
            ws   <= '0;
            rs   <= '0;
            sets <= '0;
        end else begin
            if (!d_on)       d_on <= dp != wp;
            else if (d_done) d_on <= 1'b0;
            dp   <= dp + 4'(d_done);
            beat <= beat + 6'(take);
            ws   <= ws + 2'(s_put);
            rs   <= rs + 2'(s_get);
            sets <= sets + 3'(s_put) - 3'(s_get);
        end
    always_ff @(posedge clk) begin
        if (!d_on) begin
            d       <= tab[dp[2:0]];
            d_gb    <= tab[dp[2:0]].gb;
            d_left  <= tab[dp[2:0]].n;
            d_n     <= 4'(tab[dp[2:0]].n) + 4'd1;
            d_first <= 1'b1;
        end else if (take && beat == '1) begin
            d_gb    <= d_gb + A_W'(64);
            d_left  <= d_left - 1'b1;
            d_first <= 1'b0;
        end
        if (s_put) sq[ws] <= '{a: d_gb + (d.grp ? A_W'({beat[5:2], 2'b00}) : A_W'(beat[5:2])), lo: d_first && !d.grp ? d.lo : 2'd0, hi: d_last && !d.grp ? d.hi : 2'd3,
                               grp: d.grp, stop: d_last && beat == '1};
    end

    // ------------------------------------------------------------- and out of it to HBM
    logic       q_on, c_stop;                   // in the middle of a set; the word at the port is the last one of its order
    logic [1:0] q_n, q, rot;
    set_t       s;
    assign s     = sq[rs];
    assign q     = q_on ? q_n : s.lo;
    assign t_re  = sets != '0 && (!cw_valid || cw_ready);
    assign t_ra  = {rs, q};
    assign s_get = t_re && q == s.hi;
    always_comb for (int r = 0; r < 4; r++) cw_data[512*r +: 512] = t_rd[2'(r) + rot];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cw_valid <= 1'b0;
            q_on     <= 1'b0;
            ep       <= '0;
            qp       <= '0;
            cp       <= '0;
        end else begin
            if (!cw_valid || cw_ready) cw_valid <= t_re;
            if (t_re) q_on <= !s_get;
            ep <= ep + 4'(cw_valid && cw_ready && c_stop);
            qp <= qp + 4'(qu_v && qu_r);
            cp <= cp + 4'(re_v);
        end
    always_ff @(posedge clk) if (t_re) begin
        q_n     <= q + 1'b1;
        rot     <= s.grp ? 2'd0 : q;
        cw_addr <= s.a + (s.grp ? A_W'(q) : A_W'({q, 4'd0}));
        c_stop  <= s.stop && s_get;
    end
    assign qu_v = qp != ep;
    assign dec  = {re_v && own[cp[2:0]], re_v && !own[cp[2:0]]};

    // ------------------------------------------------------------- lost pages: one order of the table after the other
    logic             x_on, y_v, y_win, hit;
    logic [2:0]       x_i, y_i;
    logic [1:0]       x_lane;
    logic [3:0]       x_code;
    logic [21:0]      x_page, y_d;
    ord_t             x_o;
    logic [2:0]       y_n;
    logic [1:0]       y_lo, y_hi;
    logic [7:0][7:0][3:0] told;                 // by order, group, lane: once is enough
    assign x_o = tab[x_i];
    assign hit = y_v && y_d <= 22'(y_n) && !(y_d == '0 && er_lane < y_lo) && !(y_d == 22'(y_n) && er_lane > y_hi) && !told[y_i][y_d[2:0]][er_lane];
    assign er_v = hit;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            x_on <= 1'b0;
            x_i  <= '0;
            y_v  <= 1'b0;
            told <= '0;
        end else begin
            if (ev_v)            x_on <= 1'b1;
            else if (x_i == '1)  x_on <= 1'b0;
            x_i <= x_on ? x_i + 1'b1 : '0;
            y_v <= x_on && open[x_i];
            if (hit) told[y_i][y_d[2:0]][er_lane] <= 1'b1;
            if (go)  told[wp[2:0]] <= '0;
        end
    always_ff @(posedge clk) begin
        if (ev_v) {x_lane, x_code, x_page} <= {ev_lane, ev_code, ev_page};
        {er_lane, er_code, er_page} <= {x_lane, x_code, x_page};
        y_i   <= x_i;
        y_d   <= x_page - x_o.page;
        y_n   <= x_o.n;
        y_lo  <= x_o.grp ? 2'd0 : x_o.lo;
        y_hi  <= x_o.grp ? 2'd3 : x_o.hi;
        y_win <= own[x_i];
    end
    assign bad = over ? 2'b11 : {hit && y_win, hit && !y_win};
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_event: assert property (@(posedge clk) disable iff (!rst_n) ev_v |-> !x_on || x_i == '1);
    a_word:  assert property (@(posedge clk) disable iff (!rst_n) fw_valid |-> dp != wp);           // nobody else gives these words
    a_reply: assert property (@(posedge clk) disable iff (!rst_n) re_v |-> cp != qp);              // a question was asked
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
