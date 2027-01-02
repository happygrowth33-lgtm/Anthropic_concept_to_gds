// chan_store: the results of the down matrices of one channel, kept in HBM between the tiles and the sum over the experts (docs/design/soc.md, 11.2).
//
// The strip writes and reads groups of 64 bytes, {layer, row, group}; HBM takes words of 256 bytes and cannot mask a part of one. Four groups of a row are one word:
// word = base + {layer, row, group / 4}. This block is a client of a chan_mem behind chan_port.
//
//   pw, pr -> two places -- write --> lines (RAM) ------ word complete -------------------> cw
//                       |                   ^------ rest of the word from HBM <-- cd
//                       +-- read ---> is the word still in the lines? -> cr ...  cd -> read lines (RAM) -> pd, in the order of the requests
//
// Lines. A word is collected in one of 2**LG lines: two ways, the index is the row modulo 2**(LG-1). A tile writes the rows of a lot one after the other, group after group,
// and the rows of a layer are numbered on from lot to lot, so the lots of both tiles find their places side by side. The groups of a lot can lie far apart, however: some come
// from flash, others by way of the ring, and eight lots may be in work. Nobody may wait for a group that stands behind him, so a word that has to leave before it is
// complete (its place is needed, or somebody wants to read it) is filled up from HBM first. ev_fill counts these; they cost a read, and the writes behind them wait.
//
// Reads. eng_reduce asks for each group of a row once, for group g of all terms of a token before group g + 1. So a word stays in a read line until the last of its
// groups has been given out, and one read of HBM serves four of the strip. A row is read only when all its groups have been written (ev_down).
//   Lines are given out in a circle: 2**LG must be at least twice the choices of a token.
//
// A read of HBM returns every write that was taken before it. So a word is asked for only when no line holds it any more, and a line is free only when HBM has taken it.
`default_nettype none
module chan_store import eng_pkg::*; #(
    parameter int A_W   = 25,
    parameter int LG    = 6,                    // log2 of the lines of each RAM
    parameter int RC_LG = 5,                    // log2 of the reads under way, as in chan_mem
    parameter int DQ_LG = 5                     // log2 of the groups that are asked for and not given out: BUF_LG of eng_reduce
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [GD_W:0]       cfg_gd,         // groups of a row on this channel; constant while a layer is in work
    input  wire  [A_W-1:0]      base,           // first of 2**(PS_W-2) words, constant
    // strip
    input  wire                 pw_valid,
    output logic                pw_ready,       // register
    input  wire  [PS_W-1:0]     pw_addr,
    input  wire  [511:0]        pw_data,
    input  wire                 pr_valid,
    output logic                pr_ready,       // register
    input  wire  [PS_W-1:0]     pr_addr,
    output logic                pd_valid,       // cannot be stopped
    output logic [511:0]        pd_data,
    // HBM, by way of chan_mem
    output logic                cw_valid,
    input  wire                 cw_ready,
    output logic [A_W-1:0]      cw_addr,
    output logic [2047:0]       cw_data,
    output logic                cr_valid,
    input  wire                 cr_ready,
    output logic [A_W-1:0]      cr_addr,
    input  wire                 cd_valid,
    input  wire  [2047:0]       cd_data,
    output logic                ev_fill         // a word had to be filled up
);
    localparam int QD_W = GD_W - 2;             // word of a row
    localparam int W_W  = PS_W - 2;             // word of the store
    localparam int IX_W = LG - 1;
    localparam int TG_W = W_W - IX_W;
    localparam int N    = 1 << LG;
    function automatic logic [3:0] need_of(input logic [QD_W-1:0] qd, input logic [GD_W:0] gd);    // the groups that this word of a row has
        return (GD_W+1)'({qd, 2'b11}) < gd ? 4'hF : 4'((5'd1 << gd[1:0]) - 5'd1);
    endfunction

    // ---------------------------------------------------------------- what the strip wants: two places, in the order in which it comes (it never offers both at once)
    // The order must stay: a read may stand right behind the last write of its row, and that write may have to wait for a line. A write never waits for a read, a read never
    // for something behind it, so nobody waits in a circle.
    // The first one looks into the tables and acts in the cycle after that. In the cycle in which it is through, the second one may look already, if it wants other lines.
    typedef struct packed {
        logic                rd;
        logic [W_W-1:0]      w;                 // word
        logic [1:0]          q;                 // group of it
    } req_t;
    req_t [1:0]        m;
    logic [1:0][511:0] m_d;
    logic              wp, rp, put, y_v;
    logic [1:0]        m_n;                     // places in use
    req_t              x, y;                    // the one that acts, the one that looks
    logic              act, look, done, retry;
    logic [W_W-1:0]    x_w, y_w;
    logic [3:0]        x_bit, x_need;
    assign pw_ready = !m_n[1];
    assign pr_ready = !m_n[1] && !pw_valid;
    assign put    = (pw_valid || pr_valid) && !m_n[1];
    assign x      = m[rp];
    assign y      = act ? m[!rp] : x;
    assign y_v    = act ? m_n[1] : m_n != '0;
    assign x_w    = x.w;
    assign y_w    = y.w;
    assign x_bit  = 4'd1 << x.q;
    assign x_need = need_of(x_w[QD_W-1:0], cfg_gd);
    assign look   = y_v && (!act || done && y_w[QD_W +: IX_W] != x_w[QD_W +: IX_W]);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {act, wp, rp, m_n} <= '0;
        else begin
            act <= look || act && !done && !retry;
            if (put)  wp <= !wp;
            if (done) rp <= !rp;
            m_n <= m_n + 2'(put) - 2'(done);
        end
    always_ff @(posedge clk) if (put) begin
        m[wp] <= '{rd: !pw_valid, w: pw_valid ? pw_addr[PS_W-1:2] : pr_addr[PS_W-1:2], q: pw_valid ? pw_addr[1:0] : pr_addr[1:0]};
        if (pw_valid) m_d[wp] <= pw_data;
    end

    // ---------------------------------------------------------------- lines in which words are collected
    // free -> open (allocated, groups come) -> closed (goes out, perhaps filled up first) -> free. Only the request that acts opens and closes lines, so what it has seen of an
    // open or a free line in the cycle before still holds; a closed line may have become free meanwhile, then it looks again.
    logic [N-1:0]      l_used, l_open;
    logic [N-1:0][TG_W-1:0] l_tag;
    logic [N-1:0][3:0] l_have;
    logic [N/2-1:0]    l_last;                  // the way that was written last
    logic [IX_W-1:0]   x_ix, y_ix;
    logic [TG_W-1:0]   x_tag, y_tag;
    assign x_ix  = x_w[QD_W +: IX_W];
    assign y_ix  = y_w[QD_W +: IX_W];
    assign x_tag = {x_w[W_W-1:QD_W+IX_W], x_w[QD_W-1:0]};
    assign y_tag = {y_w[W_W-1:QD_W+IX_W], y_w[QD_W-1:0]};
    logic [1:0]        s_hit, s_open, s_free;   // of the two ways, a cycle old
    logic [1:0][3:0]   s_have;
    logic              s_last;
    always_ff @(posedge clk) if (look) begin
        for (int w = 0; w < 2; w++) begin
            s_hit[w]  <= l_used[{1'(w), y_ix}] && l_tag[{1'(w), y_ix}] == y_tag;
            s_open[w] <= l_open[{1'(w), y_ix}];
            s_free[w] <= !l_used[{1'(w), y_ix}];
            s_have[w] <= l_have[{1'(w), y_ix}];
        end
        s_last <= l_last[y_ix];
    end
    // ---------------------------------------------------------------- lines that were read
    logic [N-1:0]      r_used, r_here;          // given to a word; its data have come
    logic [N-1:0][W_W-1:0] r_word;
    logic [N-1:0][3:0] r_left;                  // groups that have not been asked for
    logic [N-1:0]      s_r;                     // the word stands in this line
    logic [LG-1:0]     r_al, r_ln;              // the line that is given out next; the line that has it
    logic [3:0]        r_lf;
    always_ff @(posedge clk) if (look) for (int n = 0; n < N; n++) s_r[n] <= r_used[n] && r_left[n] != '0 && r_word[n] == y_w;
    always_comb begin
        r_ln = '0;
        r_lf = '0;
        for (int n = 0; n < N; n++) if (s_r[n]) begin
            r_ln |= LG'(n);
            r_lf |= r_left[n];
        end
    end

    // ---------------------------------------------------------------- the decision
    logic              fill, w_put, w_new, shut, full, ask, r_new, dq_rdy, rq_rdy, w_way;
    logic              hit, hit_open;
    logic [3:0]        have;
    logic [LG-1:0]     w_ln, shut_ln;
    assign hit      = s_hit != '0;
    assign hit_open = (s_hit & s_open) != '0;
    assign w_way    = hit ? s_hit[1] : !s_free[0];
    assign w_ln     = {w_way, x_ix};
    assign have     = (hit ? s_have[w_way] : 4'd0) | x_bit;
    // a write: into its word, or into a free line, not while HBM data come into the same RAM
    assign w_new    = !hit && s_free != '0;
    assign w_put    = act && !x.rd && !fill && (hit_open || w_new);
    assign full     = have == x_need;
    // a word that has to leave: the older one of two open ones when a write finds no place, the word that a read asks for
    assign shut     = act && rq_rdy && (x.rd ? hit_open : !hit && s_free == '0 && s_open == '1);
    assign shut_ln  = {x.rd ? s_hit[1] : !s_last, x_ix};
    // a read: out of a line that has the word, or out of HBM
    assign r_new    = act && x.rd && !hit && s_r == '0 && !r_used[r_al] && rq_rdy && dq_rdy;
    assign ask      = r_new || act && x.rd && !hit && s_r != '0 && dq_rdy;
    assign done     = w_put || ask;
    assign retry    = act && !done && !(!x.rd && fill && (hit_open || w_new));     // look again; a write that only waits for the RAM stays as it is

    // ---------------------------------------------------------------- reads of HBM: words to fill up a line {1, line}, words for the strip {0, line}
    logic              rq_v, rt_rdy, rt_v, rt_fill;
    logic [W_W-1:0]    rq_w;
    logic [LG:0]       rq_l;
    logic [LG-1:0]     rt_l;
    eng_fifo #(.W(W_W + 1 + LG), .LG(3)) u_rq (.clk, .rst_n, .i_valid(shut || r_new), .i_ready(rq_rdy), .i_data({x_out, shut, shut ? shut_ln : r_al}),
                                               .o_valid(rq_v), .o_ready(cr_valid && cr_ready), .o_data({rq_w, rq_l}));
    logic [W_W-1:0]    x_out;                   // the word that is asked for: of the line that leaves, or of the request
    logic [TG_W-1:0]   shut_tag;
    assign shut_tag = l_tag[shut_ln];
    assign x_out    = shut ? {shut_tag[TG_W-1:QD_W], x_ix, shut_tag[QD_W-1:0]} : x_w;
    assign cr_valid = rq_v && rt_rdy;
    assign cr_addr  = base + A_W'(rq_w);
    eng_fifo #(.W(1 + LG), .LG(RC_LG)) u_rt (.clk, .rst_n, .i_valid(cr_valid && cr_ready), .i_ready(rt_rdy), .i_data(rq_l), .o_valid(rt_v), .o_ready(cd_valid), .o_data({rt_fill, rt_l}));
    assign fill     = cd_valid && rt_fill;

    // ---------------------------------------------------------------- words that go out
    logic              oq_v, o_go, oq_rdy;
    logic [LG-1:0]     oq_l, o_ln;
    logic [W_W-1:0]    o_w;
    logic [3:0]        g_we;
    logic [LG-1:0]     g_wa;
    logic [2047:0]     g_wd;
    eng_fifo #(.W(LG), .LG(LG)) u_oq (.clk, .rst_n, .i_valid(fill || w_put && full), .i_ready(oq_rdy), .i_data(fill ? rt_l : w_ln), .o_valid(oq_v), .o_ready(o_go), .o_data(oq_l));
    assign o_go    = oq_v && (!cw_valid || cw_ready);
    assign cw_addr = base + A_W'(o_w);
    assign g_we    = fill ? ~l_have[rt_l] : w_put ? x_bit : 4'd0;
    assign g_wa    = fill ? rt_l : w_ln;
    assign g_wd    = fill ? cd_data : {4{m_d[rp]}};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            l_used   <= '0;
            l_open   <= '0;
            cw_valid <= 1'b0;
            ev_fill  <= 1'b0;
        end else begin
            ev_fill <= shut;
            if (cw_valid && cw_ready) l_used[o_ln] <= 1'b0;
            if (w_put) begin
                l_used[w_ln] <= 1'b1;
                l_open[w_ln] <= !full;
            end
            if (shut) l_open[shut_ln] <= 1'b0;
            if (!cw_valid || cw_ready) cw_valid <= oq_v;
        end
    always_ff @(posedge clk) begin
        if (w_put) begin
            l_tag[w_ln]  <= x_tag;
            l_have[w_ln] <= have;
            l_last[x_ix] <= w_way;
        end
        if (o_go) begin
            o_ln <= oq_l;
            o_w  <= {l_tag[oq_l][TG_W-1:QD_W], oq_l[IX_W-1:0], l_tag[oq_l][QD_W-1:0]};
        end
    end

    // ---------------------------------------------------------------- groups for the strip, in the order in which it has asked
    logic              dq_v, dq_go, dq_last;
    logic [LG-1:0]     dq_l;
    logic [1:0]        dq_q, pd_q;
    logic [3:0]        left;                    // of the word, after this request
    logic [3:0][511:0] rd;
    assign left  = (r_new ? x_need : r_lf) & ~x_bit;
    eng_fifo #(.W(LG + 3), .LG(DQ_LG)) u_dq (.clk, .rst_n, .i_valid(ask), .i_ready(dq_rdy), .i_data({r_new ? r_al : r_ln, x.q, left == '0}), .o_valid(dq_v), .o_ready(dq_go), .o_data({dq_l, dq_q, dq_last}));
    assign dq_go   = dq_v && r_here[dq_l];
    assign pd_data = rd[pd_q];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            r_used   <= '0;
            r_here   <= '0;
            r_al     <= '0;
            pd_valid <= 1'b0;
        end else begin
            pd_valid <= dq_go;
            if (dq_go && dq_last) begin
                r_used[dq_l] <= 1'b0;
                r_here[dq_l] <= 1'b0;
            end
            if (cd_valid && !rt_fill) r_here[rt_l] <= 1'b1;
            if (r_new) begin
                r_used[r_al] <= 1'b1;
                r_al         <= r_al + 1'b1;
            end
        end
    always_ff @(posedge clk) begin
        if (dq_go) pd_q <= dq_q;
        if (r_new) begin
            r_word[r_al] <= x_w;
            r_left[r_al] <= left;
        end else if (ask) r_left[r_ln] <= left;
    end

    for (genvar b = 0; b < 4; b++) begin : bank // 32 memories of 64 x 128 bits in all
        ram_1r1w #(.AW(LG), .DW(512)) u_g (.clk, .we(g_we[b]), .waddr(g_wa), .wdata(g_wd[512*b +: 512]), .re(o_go), .raddr(oq_l), .rdata(cw_data[512*b +: 512]));
        ram_1r1w #(.AW(LG), .DW(512)) u_r (.clk, .we(cd_valid && !rt_fill), .waddr(rt_l), .wdata(cd_data[512*b +: 512]), .re(dq_go && dq_q == 2'(b)), .raddr(dq_l), .rdata(rd[b]));
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_both: assert property (@(posedge clk) disable iff (!rst_n) !(pw_valid && pr_valid)) else $error("chan_store: a write and a read at the same time have no order");
    a_cw:   assert property (@(posedge clk) disable iff (!rst_n) cw_valid && !cw_ready |=> cw_valid && $stable({cw_addr, cw_data})) else $error("chan_store: a word changes while it waits");
    a_cr:   assert property (@(posedge clk) disable iff (!rst_n) cr_valid && !cr_ready |=> cr_valid && $stable(cr_addr));
    a_cd:   assert property (@(posedge clk) disable iff (!rst_n) cd_valid |-> rt_v) else $error("chan_store: a word that nobody asked for");
    a_oq:   assert property (@(posedge clk) disable iff (!rst_n) fill || w_put && full |-> oq_rdy);
    a_one:  assert property (@(posedge clk) disable iff (!rst_n) act |-> $onehot0(s_hit) && $onehot0(s_r)) else $error("chan_store: a word stands in two lines");
    a_once: assert property (@(posedge clk) disable iff (!rst_n) w_put && hit |-> (s_have[w_way] & x_bit) == '0) else $error("chan_store: a group is written twice");
    a_grp:  assert property (@(posedge clk) disable iff (!rst_n) act |-> (x_bit & x_need) != '0) else $error("chan_store: a group beyond cfg_gd");
    a_asks: assert property (@(posedge clk) disable iff (!rst_n) ask && !r_new |-> (r_lf & x_bit) != '0) else $error("chan_store: a group is read twice");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
