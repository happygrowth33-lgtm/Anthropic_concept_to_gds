// router_top4: which four experts a token goes to, and with what weight.
//
//   s = sigmoid(logit),  choice = four largest of s + bias,  gate = s / (sum of the four s)
//
// The logits of a token come eight per beat, expert 0 first; tokens follow one another. The
// result is one entry per choice, best first, with the gate in BF16.
//
//   logits --> sigmoid --> + bias --> best 4 of 8 --> best 4 so far --> sum --> divide --> queue
//
// Numbers: s as {w, n} = w * 2**(-13-n) for the gates and with 24 fraction bits for the choice;
// biases with 22 fraction bits. Of equal sums the expert with the lower number wins. The gate
// is the BF16 number nearest to w * 2**-n over the sum of the four, 0 below 2**-126; for that
// sum every term is brought to the unit of the largest and cut 10 bits below its last place.
`default_nettype none
module router_top4 #(
    parameter int EXPERTS = 384,                // a multiple of 8, 40 or more
    parameter int TOK_W   = 10,                 // number of the token in its batch
    parameter int Q_LG    = 4,                  // entries on their way, four per token
    localparam int E_W    = $clog2(EXPERTS)
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,  // constants: fixed-point sums count times 2**cfg_exp_i;
    input  wire                     cfg_bf16,   // or the logits are BF16, in the low bits, subnormals count as zero
    input  wire                     l_valid,
    output logic                    l_ready,
    input  wire  [7:0][51:0]        l_data,     // 18 fraction bits
    input  wire                     l_last,     // last token of the batch
    // biases, two's complement, one word per beat
    output logic                    b_re,
    output logic [E_W-4:0]          b_raddr,
    input  wire  [7:0][23:0]        b_rdata,
    // choices
    output logic                    r_valid,
    input  wire                     r_ready,
    output logic [TOK_W-1:0]        r_token,
    output logic [1:0]              r_slot,     // 0: largest sum
    output logic [E_W-1:0]          r_expert,
    output logic [15:0]             r_gate,
    output logic                    r_last      // last entry of the batch
);
    localparam int B_W = E_W - 3;
    localparam logic [B_W-1:0] B_END = B_W'(EXPERTS/8 - 1);
    typedef struct packed {
        logic [26:0]    sum;                    // s + bias, 24 fraction bits, sign bit inverted
        logic [E_W-1:0] not_e;                  // inverted: the lower number is the larger key
        logic [13:0]    w;
        logic [7:0]     n;
    } cand_t;
    typedef logic [26+E_W:0] key_t;             // the first two fields

    // ------------------------------------------------------------ scores of a beat
    // The four entries of a token take their places in the queue with its first four beats.
    localparam int GATES = 45;                  // cycles between the last beats of two tokens, for the divider
    localparam int WAIT  = EXPERTS/8 < GATES ? GATES - EXPERTS/8 : 0;
    localparam int T     = 14;                  // from the edge that accepts a beat to the best four so far
    logic                   take, room;
    logic [B_W-1:0]         beat;
    logic [TOK_W-1:0]       token;
    logic [T:1]             v, first, last, fin;
    logic [9:1][B_W-1:0]    bn;
    logic [T:1][TOK_W-1:0]  tn;
    logic [7:0][51:0]       x1;
    logic [5:0]             pace;               // cycles before the next token may start
    assign l_ready = beat >= B_W'(4) || (room && (beat != '0 || pace == '0));
    assign take    = l_valid && l_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            beat  <= '0;
            token <= '0;
            pace  <= '0;
            v     <= '0;
        end else begin
            v <= {v[T-1:1], take};
            if (take && beat == B_END) pace <= 6'(WAIT);
            else if (pace != '0)       pace <= pace - 1'b1;
            if (take) begin
                beat <= beat == B_END ? '0 : beat + 1'b1;
                if (beat == B_END) token <= l_last ? '0 : token + 1'b1;
            end
        end
    always_ff @(posedge clk) begin
        if (take) x1 <= l_data;
        first <= {first[T-1:1], beat == '0};
        last  <= {last[T-1:1], beat == B_END};
        fin   <= {fin[T-1:1], l_last};
        bn    <= {bn[8:1], beat};
        tn    <= {tn[T-1:1], token};
    end
    assign b_re    = v[7];
    assign b_raddr = bn[7];

    cand_t [7:0]            c10, c11, c12;
    for (genvar i = 0; i < 8; i++) begin : score
        logic [19:0]        f3, f4;
        logic [3:2][15:0]   b;
        logic               neg, neg9;
        logic [7:0]         n, n9;
        logic [12:0]        q, q9;
        logic [23:0]        d9;                 // sigmoid(-|x|), 24 fraction bits
        logic [26:0]        bias9, sum;         // bias, and one more for x >= 0
        vec_fix2f #(.IW(52), .FR(18), .MW(12)) u_f (.clk, .exp_i(cfg_exp_i), .a(x1[i]), .y(f3));
        vec_sigmoid #(.MW(12)) u_s (.clk, .x(f4), .neg, .n, .q);
        assign sum = bias9 + (neg9 ? 27'(d9) : -27'(d9));
        always_ff @(posedge clk) begin
            b      <= {b[2], x1[i][15:0]};
            f4     <= !cfg_bf16 ? f3 : b[3][14:7] == '0 ? '0 : {b[3], 4'd0};
            neg9   <= neg;
            n9     <= n;
            q9     <= q;
            d9     <= {q, 11'd0} >> n;
            bias9  <= {{b_rdata[i][23], b_rdata[i][23:22]} + 3'(!neg), b_rdata[i][21:0], 2'b00};
            c10[i] <= '{sum: {!sum[26], sum[25:0]}, not_e: ~{bn[9], 3'(i)},
                        w: neg9 ? 14'(q9) : 14'd8192 - 14'(d9[23:11]), n: neg9 ? n9 : 8'd0};
        end
    end

    // ------------------------------------------------------- best four of a beat
    // Everybody against everybody, then the rank, then the first four ranks are picked.
    logic [7:0][7:0]        win;                // [i][j]: i beats j, for i < j
    logic [3:0][7:0]        sel;
    cand_t [3:0]            nw, best;
    function automatic key_t key(input cand_t c);
        return {c.sum, c.not_e};
    endfunction
    always_ff @(posedge clk) begin
        for (int i = 0; i < 8; i++) begin
            automatic logic [2:0] rank = '0;
            for (int j = 0; j < 8; j++) begin
                win[i][j] <= i < j && key(c10[i]) > key(c10[j]);
                rank += 3'(j < i ? win[j][i] : j > i && !win[i][j]);
            end
            for (int r = 0; r < 4; r++) sel[r][i] <= rank == 3'(r);
        end
        c11 <= c10;
        c12 <= c11;
        for (int r = 0; r < 4; r++) begin
            automatic cand_t c = '0;
            for (int i = 0; i < 8; i++) if (sel[r][i]) c |= c12[i];
            nw[r] <= c;
        end
    end

    // ---------------------------------------------- best four of the token so far
    // Both rows are in falling order. Place p goes to the old number i if exactly p-i of the
    // new ones are larger, and to the new number j if exactly p-j of the old ones are.
    cand_t [3:0]            old;
    logic [3:0][3:0]        gt;                 // [i][j]: old i above new j
    always_comb begin
        old = first[13] ? '0 : best;
        for (int i = 0; i < 4; i++)
            for (int j = 0; j < 4; j++) gt[i][j] = key(old[i]) > key(nw[j]);
    end
    always_ff @(posedge clk)
        if (v[13])
            for (int p = 0; p < 4; p++) begin
                automatic cand_t c = '0;
                for (int i = 0; i <= p; i++) begin
                    if (gt[i][p-i] && (p == i || !gt[i][p-i-1]))  c |= old[i];
                    if (!gt[p-i][i] && (p == i || gt[p-i-1][i]))  c |= nw[i];
                end
                best[p] <= c;
            end

    // --------------------------------------------------------- sum of the four s
    // One term after the other. The four go round in a ring and are back in place at the end;
    // on the way their n becomes the distance to the largest term.
    typedef struct packed {
        logic [E_W-1:0] e;
        logic [13:0]    w;
        logic [7:0]     n;
    } term_t;
    term_t [3:0]            at;
    logic                   a_go, a_run, a_done, a_fin;
    logic [3:0]             a_step;
    logic [TOK_W-1:0]       a_token;
    logic [7:0]             n01, n23, n_min;
    logic [23:0]            term;
    logic [25:0]            total, den;
    logic [2:0]             zs, zs_n;
    assign a_go   = v[T] && last[T];
    assign a_done = a_run && a_step == 4'd9;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_run  <= 1'b0;
            a_step <= '0;
        end else if (a_go || a_done) begin
            a_run  <= a_go;
            a_step <= '0;
        end else if (a_run)
            a_step <= a_step + 1'b1;
    always_comb begin
        zs_n = 3'd4;
        for (int i = 1; i < 5; i++) if (total[21+i]) zs_n = 3'(4 - i);
    end
    always_ff @(posedge clk) begin
        if (a_go) begin
            a_token <= tn[T];
            a_fin   <= fin[T];
            for (int i = 0; i < 4; i++) at[i] <= '{e: ~best[i].not_e, w: best[i].w, n: best[i].n};
        end else if (a_step >= 4'd2 && a_step < 4'd6)
            at <= {at[0].e, at[0].w, 8'(at[0].n - n_min), at[3:1]};
        if (a_step == 4'd0) begin
            n01 <= at[0].n < at[1].n ? at[0].n : at[1].n;
            n23 <= at[2].n < at[3].n ? at[2].n : at[3].n;
        end
        if (a_step == 4'd1) n_min <= n01 < n23 ? n01 : n23;
        if (a_step >= 4'd3) term  <= {at[3].w, 10'd0} >> at[3].n;       // steps 3 to 6 count
        if (a_step == 4'd4)      total <= 26'(term);
        else if (a_step < 4'd8)  total <= total + 26'(term);            // steps 5 to 7 count
        if (a_step == 4'd8) begin
            den <= total << zs_n;                       // 2**25 .. 2**26
            zs  <= zs_n;
        end
    end

    // ----------------------------------- gates by long division, 11 cycles for each of the four
    term_t [3:0]            bt;
    logic                   b_run, b_fin, b_end, g_v, p_v;
    logic [3:0]             b_step;             // 0: load, 1 .. 10: one bit of the quotient each
    logic [1:0]             b_k, g_k;
    logic [TOK_W-1:0]       b_token, g_token;
    logic [E_W-1:0]         g_e;
    logic                   g_fin;
    logic [26:0]            rem;                // below 2 * den at the start of every step
    logic [27:0]            diff;
    logic [9:0]             quo;                // 1/2 .. 2, nine bits after the point
    logic signed [9:0]      ex, ex_g;
    logic [1:0]             zw;
    logic [7:0]             m8;
    logic                   up;
    logic [15:0]            gate;
    logic [TOK_W+E_W+18:0]  p_d;
    assign b_end = b_step == 4'd10;
    assign zw    = bt[0].w[13] ? 2'd0 : bt[0].w[12] ? 2'd1 : 2'd2;
    assign diff  = 28'(rem) - 28'(den);
    assign ex_g  = ex - 10'(!quo[9]);
    assign m8    = quo[9] ? quo[9:2] : quo[8:1];
    assign up    = quo[9] ? quo[1] && (quo[2] || quo[0] || rem != '0) : quo[0] && (quo[1] || rem != '0);
    assign gate  = ex_g > 0 ? {1'b0, ex_g[7:0], m8[6:0]} + 16'(up) : '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            b_run  <= 1'b0;
            b_step <= '0;
            b_k    <= '0;
            g_v    <= 1'b0;
            p_v    <= 1'b0;
        end else begin
            if (a_done) b_run <= 1'b1;
            else if (b_end && b_k == 2'd3) b_run <= 1'b0;
            if (b_run) begin
                b_step <= b_end ? '0 : b_step + 1'b1;
                b_k    <= b_k + 2'(b_end);
            end
            g_v <= b_run && b_end;
            p_v <= g_v;
        end
    always_ff @(posedge clk) begin
        if (a_done) begin
            bt      <= at;
            b_token <= a_token;
            b_fin   <= a_fin;
        end else if (b_run && b_step == '0)
            bt      <= {bt[0], bt[3:1]};
        if (b_run && b_step == '0) begin
            rem     <= {1'b0, bt[0].w << zw, 12'd0};
            ex      <= 10'sd125 + 10'(zs) - 10'(zw) - 10'(bt[0].n);
            g_e     <= bt[0].e;
        end else if (b_run) begin
            rem     <= {diff[27] ? rem[25:0] : diff[25:0], 1'b0};
            quo     <= {quo[8:0], !diff[27]};
        end
        {g_k, g_token, g_fin} <= {b_k, b_token, b_fin && b_k == 2'd3};
        p_d <= {g_token, g_k, g_e, gate, g_fin};
    end
    vec_queue #(.W(TOK_W+E_W+19), .LG(Q_LG)) u_q (.clk, .rst_n, .room, .take(take && beat < B_W'(4)), .put(p_v), .d(p_d),
        .valid(r_valid), .ready(r_ready), .q({r_token, r_slot, r_expert, r_gate, r_last}));

    if (EXPERTS < 40 || EXPERTS % 8 != 0 || Q_LG < 2) begin : g_size
        $error("size not supported");
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) l_valid && !l_ready |=> l_valid && $stable({l_data, l_last}));
    a_cfg:  assert property (@(posedge clk) disable iff (!rst_n) v != '0 |-> $stable({cfg_exp_i, cfg_bf16}));
    a_sum:  assert property (@(posedge clk) disable iff (!rst_n) a_go |-> !a_run || a_done);
    a_div:  assert property (@(posedge clk) disable iff (!rst_n) a_done |-> !b_run || (b_end && b_k == 2'd3));
    a_den:  assert property (@(posedge clk) disable iff (!rst_n) b_run && b_step != '0 |-> den[25] && rem < {den, 1'b0});
    for (genvar i = 0; i < 8; i++) begin : no_nan
        a_in: assert property (@(posedge clk) disable iff (!rst_n) take && cfg_bf16 |-> l_data[i][14:7] != '1);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
