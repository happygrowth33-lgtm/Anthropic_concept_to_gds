// norm_rope_q8: RMSNorm with gain, rotary embedding and rounding, eight numbers per cycle.
//
//   y = x * G / sqrt(sum(x^2) + d*eps),   G = (1 + g) * sqrt(d), stored ready to use as FP16
//   the first 64 numbers of a vector, taken in pairs (0,1) (2,3) ..., are then turned by
//   position * frequency[pair]; the result is rounded once, to E4M3, to FP4 blocks, or both
//
// One command covers a run of vectors with the same position: the 128 query heads of a token
// (32 beats each), its key/value vector, its index heads (16 beats), or one layer input (896
// beats). A "plain" command skips norm and gain and only rounds, for numbers that come as BF16.
//
//        +--> buffer (RAM) ----------------------> x r --> x G --> turn --> round --> queue
//   in --+                                          ^       ^        ^
//        +--> squares --> sum --> 1/sqrt --> queue -+    gains    angles <-- position, frequency
//                                                        (RAM)     (RAM)       (RAM)
//
// Both pipelines run freely; a beat enters only when its place at the far end is certain.
// Inside a number has 12 bits of significand, 24 for the squares and 13 for the rotation.
`default_nettype none
module norm_rope_q8 #(
    parameter int AW      = 10,                 // buffer: 2**AW beats, at least the longest vector and 40 more
    parameter int GAW     = 12,                 // gain memory
    parameter int VW      = 8,                  // a command has at most 2**VW vectors
    parameter int TAG_W   = 8,
    parameter int POS_W   = 20,
    parameter int FW      = 36,                 // bits of a frequency, as a fraction of a turn
    parameter int BANK_LG = 3,                  // angles of 2**BANK_LG commands
    parameter int Q_LG    = 4
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,  // constant: fixed-point sums count times 2**cfg_exp_i
    // commands
    input  wire                     cmd_valid,
    output logic                    cmd_ready,
    input  wire  [TAG_W-1:0]        cmd_tag,
    input  wire  [AW-1:0]           cmd_beats,  // beats of a vector, less one
    input  wire  [VW-1:0]           cmd_vecs,   // vectors, less one
    input  wire                     cmd_bf16,   // input numbers are BF16, in the low bits, subnormals count as zero
    input  wire                     cmd_plain,
    input  wire                     cmd_rope,
    input  wire  [POS_W-1:0]        cmd_pos,
    input  wire                     cmd_e4m3,   // formats wanted
    input  wire                     cmd_fp4,    // needs an even number of beats
    input  wire  [GAW-1:0]          cmd_gain,   // first gain word
    input  wire                     cmd_gain_same,  // every vector starts there again
    input  wire  [15:0]             cmd_deps,   // d*eps = m * 2**(16+2*(e-138)), {e, m}
    // numbers: sums with 18 fraction bits, or BF16
    input  wire                     x_valid,
    output logic                    x_ready,
    input  wire  [7:0][51:0]        x_data,
    // results
    output logic                    y8_valid,
    input  wire                     y8_ready,
    output logic [TAG_W-1:0]        y8_tag,
    output logic                    y8_last,    // last beat of a vector
    output logic [63:0]             y8_data,
    output logic                    y4_valid,
    input  wire                     y4_ready,
    output logic [TAG_W-1:0]        y4_tag,
    output logic                    y4_last,
    output logic [71:0]             y4_data,    // {scale, 16 codes}
    // buffer
    output logic                    b_we,
    output logic [AW-1:0]           b_waddr,
    output logic [159:0]            b_wdata,
    output logic                    b_re,
    output logic [AW-1:0]           b_raddr,
    input  wire  [159:0]            b_rdata,
    // gains, eight FP16 per word
    output logic                    g_re,
    output logic [GAW-1:0]          g_raddr,
    input  wire  [127:0]            g_rdata,
    // frequencies, two per word
    output logic                    f_re,
    output logic [3:0]              f_addr,
    input  wire  [1:0][FW-1:0]      f_data,
    // cosines and sines
    output logic                    a_we,
    output logic [BANK_LG+2:0]      a_waddr,
    output logic [3:0][27:0]        a_wdata,
    output logic                    a_re,
    output logic [BANK_LG+2:0]      a_raddr,
    input  wire  [3:0][27:0]        a_rdata
);
    localparam int S_W  = 27;                   // eight squares of 24 bits
    localparam int A_W  = S_W + AW + 1;         // a whole vector of them and the start value
    localparam int H_W  = $clog2(A_W);
    localparam int N_LG = 3;                    // norms that wait for their vector

    // ------------------------------------------------------------------ commands
    // A command starts its angles and queues up for the output side at once; for the input
    // side one can wait behind the one that runs.
    localparam int OC_W = TAG_W + AW + VW + GAW + 5;
    logic                   cmd_take, oc_room, oc_valid, oc_pop, ang_ready, ang_done, bank_back;
    logic [BANK_LG:0]       banks_free;
    logic [BANK_LG-1:0]     bank_w;
    logic [TAG_W-1:0]       o_tag;
    logic [AW-1:0]          o_beats;
    logic [VW-1:0]          o_vecs;
    logic [GAW-1:0]         o_gain;
    logic                   o_plain, o_rope, o_e4m3, o_fp4, o_same;
    logic                   nxt_v, run, nxt_bf16, bf16;
    logic [AW-1:0]          nxt_beats, beats, n_beat;
    logic [VW-1:0]          nxt_vecs, n_vec;
    logic [15:0]            nxt_deps, deps;
    logic                   x_take, x_end, x_done;
    assign cmd_ready = !nxt_v && oc_room && ang_ready && banks_free != '0;
    assign cmd_take  = cmd_valid && cmd_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            nxt_v      <= 1'b0;
            run        <= 1'b0;
            banks_free <= (BANK_LG+1)'(1 << BANK_LG);
            bank_w     <= '0;
        end else begin
            if (cmd_take) nxt_v <= 1'b1;
            else if (!run || x_done) nxt_v <= 1'b0;
            if (!run || x_done) run <= nxt_v;
            banks_free <= banks_free - (BANK_LG+1)'(cmd_take && cmd_rope) + (BANK_LG+1)'(bank_back);
            if (cmd_take && cmd_rope) bank_w <= bank_w + 1'b1;
        end
    vec_queue #(.W(OC_W), .LG(2)) u_oc (.clk, .rst_n, .room(oc_room), .take(cmd_take), .put(cmd_take),
        .d({cmd_tag, cmd_beats, cmd_vecs, cmd_gain, cmd_plain, cmd_rope, cmd_e4m3, cmd_fp4, cmd_gain_same}),
        .valid(oc_valid), .ready(oc_pop), .q({o_tag, o_beats, o_vecs, o_gain, o_plain, o_rope, o_e4m3, o_fp4, o_same}));
    rope_angles #(.FW(FW), .POS_W(POS_W), .BANK_LG(BANK_LG)) u_ang (.clk, .rst_n,
        .start(cmd_take && cmd_rope), .ready(ang_ready), .pos(cmd_pos), .bank(bank_w),
        .f_re, .f_addr, .f_data, .we(a_we), .waddr(a_waddr), .wdata(a_wdata), .done(ang_done));

    // --------------------------------------------------------------- input side
    logic [AW:0]            space;              // free words of the buffer
    logic                   nq_room, go;
    assign x_ready = run && space != '0 && nq_room;
    assign x_take  = x_valid && x_ready;
    assign x_end   = x_take && n_beat == beats;
    assign x_done  = x_end && n_vec == '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            space  <= (AW+1)'(1 << AW);
            n_beat <= '0;
        end else begin
            space <= space - (AW+1)'(x_take) + (AW+1)'(go);
            if (x_take) n_beat <= x_end ? '0 : n_beat + 1'b1;
        end
    always_ff @(posedge clk) begin
        if (cmd_take) begin
            nxt_bf16  <= cmd_bf16;
            nxt_beats <= cmd_beats;
            nxt_vecs  <= cmd_vecs;
            nxt_deps  <= cmd_deps;
        end
        if (!run || x_done) begin
            bf16  <= nxt_bf16;
            beats <= nxt_beats;
            deps  <= nxt_deps;
            n_vec <= nxt_vecs;
        end else if (x_end) n_vec <= n_vec - 1'b1;
    end

    // To 12 bits of significand. Cycle numbers count from the edge that accepts the beat.
    logic [12:1]            v, last;            // a beat, and the last one of its vector
    logic [7:1]             first;
    logic [7:1][15:0]       dp;                 // d*eps of the vector under way
    logic [3:1]             short_i;
    logic [7:0][51:0]       x1;
    logic [7:0][19:0]       f4;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[11:1], x_take};
    always_ff @(posedge clk) begin
        if (x_take) x1 <= x_data;
        last    <= {last[11:1], n_beat == beats};
        first   <= {first[6:1], n_beat == '0};
        dp      <= {dp[6:1], deps};
        short_i <= {short_i[2:1], bf16};
    end
    for (genvar i = 0; i < 8; i++) begin : conv
        logic [19:0]      f3;
        logic [3:2][15:0] b;
        vec_fix2f #(.IW(52), .FR(18), .MW(12)) u_f (.clk, .exp_i(cfg_exp_i), .a(x1[i]), .y(f3));
        always_ff @(posedge clk) begin
            b     <= {b[2], x1[i][15:0]};
            f4[i] <= !short_i[3] ? f3 : b[3][14:7] == '0 ? '0 : {b[3], 4'd0};
        end
    end
    logic [AW-1:0]          wp, rp;
    assign b_we    = v[4];
    assign b_waddr = wp;
    assign b_wdata = f4;
    assign b_re    = go;
    assign b_raddr = rp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp <= '0;
            rp <= '0;
        end else begin
            if (v[4]) wp <= wp + 1'b1;
            if (go)   rp <= rp + 1'b1;
        end

    // Sum of squares, in units of 4**(ea-138), where ea is the largest exponent so far.
    // Smaller numbers are moved down and cut.
    logic [7:0][11:0]       m5;
    logic [7:0][7:0]        e5, e6;
    logic [7:0][23:0]       q6, q7;
    logic [1:0][7:0]        p5;                 // largest exponent of each half beat
    logic [7:0]             em6, em7, ea, ea_n;
    logic [4:0]             da, ds;             // places to move down, in fours; 31 empties the word
    logic [S_W-1:0]         s8;
    logic [A_W-1:0]         acc;
    logic                   first8;
    logic [7:0]             m8;
    function automatic logic [7:0] larger(input logic [7:0] a, b);
        return a > b ? a : b;
    endfunction
    function automatic logic [4:0] at_most_31(input logic [7:0] a);
        return a[4:0] | {5{a[7:5] != '0}};
    endfunction
    logic [7:0]             ea_p;               // exponent of what has been summed up before this beat
    assign ea_p = first[7] ? dp[7][15:8] : ea;
    assign ea_n = em7 > ea_p ? em7 : ea_p;
    always_ff @(posedge clk) begin
        automatic logic [S_W-1:0] sum = '0;
        for (int i = 0; i < 8; i++) begin
            automatic logic [7:0] sh = em6 - e6[i];
            m5[i] <= {f4[i][18:11] != '0, f4[i][10:0]};
            e5[i] <= f4[i][18:11];
            q6[i] <= 24'(m5[i]) * 24'(m5[i]);
            e6[i] <= e5[i];
            q7[i] <= q6[i] >> {sh, 1'b0};
            sum   += S_W'(q7[i]);
        end
        for (int h = 0; h < 2; h++)
            p5[h] <= larger(larger(f4[4*h][18:11], f4[4*h+1][18:11]), larger(f4[4*h+2][18:11], f4[4*h+3][18:11]));
        em6    <= larger(p5[0], p5[1]);
        em7    <= em6;
        s8     <= sum;
        first8 <= first[7];
        m8     <= dp[7][7:0];
        da     <= at_most_31(ea_n - ea_p);
        ds     <= at_most_31(ea_n - em7);
        if (v[7]) ea <= ea_n;
        if (v[8]) acc <= ((first8 ? A_W'({m8, 16'd0}) : acc) >> {da, 1'b0}) + (A_W'(s8) >> {ds, 1'b0});
    end

    // 1/sqrt = r * 2**(124-k)
    logic [13:0]            r12, r;
    logic [H_W-1:0]         h12;
    logic [12:9][7:0]       ee;
    logic [8:0]             k;
    logic                   nq_valid, nq_pop;
    vec_rsqrt #(.W(A_W)) u_rsq (.clk, .a(acc), .r(r12), .h(h12));
    always_ff @(posedge clk) ee <= {ee[11:9], ea};
    vec_queue #(.W(23), .LG(N_LG)) u_nq (.clk, .rst_n, .room(nq_room), .take(x_end), .put(v[12] && last[12]),
        .d({r12, 9'(ee[12]) + 9'(h12)}), .valid(nq_valid), .ready(nq_pop), .q({r, k}));

    // -------------------------------------------------------------- output side
    localparam int L = 16;                      // a block of FP4 is ready; E4M3 numbers after 12
    logic [L:1]             w, w_last, w_e4m3, w_fp4;
    logic [L:1][TAG_W-1:0]  w_tag;
    logic [10:1]            w_rope;
    logic [5:1][2:0]        w_word;             // which of the eight words of angles
    logic [5:1]             w_free;             // last use of the angles
    logic [AW-1:0]          m_beat;
    logic [VW-1:0]          m_vec;
    logic [GAW-1:0]         m_gain;
    logic                   m_new, m_end, room8, room4;
    logic [BANK_LG-1:0]     bank_x;
    // Nobody waits for angles: they start with their command and are there before its first norm
    // can be, even for the shortest vector that is turned, eight beats (a_angles).
    assign go     = oc_valid && nq_valid && room8 && room4;
    assign m_end  = m_beat == o_beats;
    assign nq_pop = go && m_end;
    assign oc_pop = go && m_end && m_vec == o_vecs;
    assign g_re    = go;
    assign g_raddr = m_new ? o_gain : m_gain;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            w      <= '0;
            w_free <= '0;
            m_beat <= '0;
            m_vec  <= '0;
            m_new  <= 1'b1;
        end else begin
            w      <= {w[L-1:1], go};
            w_free <= {w_free[4:1], go && o_rope && m_vec == o_vecs && m_beat == AW'(7)};
            if (go) begin
                m_beat <= m_end ? '0 : m_beat + 1'b1;
                m_vec  <= oc_pop ? '0 : m_vec + VW'(m_end);
                m_new  <= oc_pop || (m_end && o_same);
            end
        end
    always_ff @(posedge clk) begin
        if (go) m_gain <= g_raddr + 1'b1;
        w_last <= {w_last[L-1:1], m_end};
        w_e4m3 <= {w_e4m3[L-1:1], o_e4m3};
        w_fp4  <= {w_fp4[L-1:1], o_fp4 && m_beat[0]};
        w_tag  <= {w_tag[L-1:1], o_tag};
        w_rope <= {w_rope[9:1], o_rope && m_beat < AW'(8)};
        w_word <= {w_word[4:1], m_beat[2:0]};
    end

    // The angles are read at cycle 5 and used from cycle 7 on.
    logic [3:0][27:0]       cs;
    assign a_re      = w[5] && w_rope[5];
    assign a_raddr   = {bank_x, w_word[5]};
    assign bank_back = w_free[5];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)          bank_x <= '0;
        else if (w_free[5])  bank_x <= bank_x + 1'b1;
    always_ff @(posedge clk) cs <= a_rdata;

    // Norm and gain
    logic [3:1][13:0]       rr;
    logic [3:1][8:0]        kk;
    logic [3:1]             pl;
    logic [7:0]             ys5, ys10;          // y = +- m * 2**e, m in 1 .. 2
    logic [7:0][9:0]        ye5, ye10;
    logic [7:0][12:0]       ym5;                // cut to 13 bits
    logic [7:0]             yj5;                // something was cut
    logic [7:0][9:0]        ym10;               // 10 bits, the last one also stands for everything below
    always_ff @(posedge clk) begin
        rr <= {rr[2:1], r};
        kk <= {kk[2:1], o_plain ? 9'd138 : k};
        pl <= {pl[2:1], o_plain};
    end
    for (genvar i = 0; i < 8; i++) begin : scale
        logic               s2, s3, s4;
        logic [7:0]         e2, e3;
        logic [11:0]        m2;
        logic [15:0]        g2, g3;
        logic [13:0]        t3;
        logic [24:0]        t4;
        logic signed [9:0]  e4;
        logic [1:0]         z;
        logic [24:0]        n;
        assign z = t4[24] ? 2'd0 : t4[23] ? 2'd1 : 2'd2;
        assign n = t4 << z;
        always_ff @(posedge clk) begin
            {s2, e2} <= b_rdata[20*i+11 +: 9];
            m2       <= {b_rdata[20*i+11 +: 8] != '0, b_rdata[20*i +: 11]};
            g2       <= pl[1] ? 16'h3c00 : g_rdata[16*i +: 16];
            t3       <= pl[2] ? {m2, 2'b00} : 14'((26'(m2) * 26'(rr[2]) + 26'd2048) >> 12);
            {s3, e3, g3} <= {s2, e2, g2};
            t4       <= g3[14:10] == '0 ? '0 : 25'(t3) * 25'({1'b1, g3[9:0]});
            e4       <= 10'(e3) - 10'(kk[3]) + 10'(g3[14:10]) - 10'sd3;
            s4       <= s3 ^ g3[15];
            ys5[i]   <= s4;
            ye5[i]   <= n[24] ? e4 - 10'(z) : 10'h200;
            ym5[i]   <= n[24:12];
            yj5[i]   <= n[11:0] != '0;
        end
    end

    // Rotation of the pairs (2i, 2i+1); everything else walks beside it.
    //   x' = x cos - y sin,  y' = x sin + y cos,  both numbers as multiples of 2**(ep-12)
    // Products that count negative are inverted on their way into the register; what is missing
    // to a sign change, ones in front and behind and the two carries, is added here.
    function automatic logic [26:0] whole(input logic minus, input logic [1:0][19:0] a);
        return {a[1], {7{minus}}} + {{7{minus}}, a[0]} + {25'd0, minus, 1'b0};
    endfunction
    for (genvar p = 0; p < 4; p++) begin : turn
        logic               xs6, ys6, xs7, ys7;
        logic               xcn, ysn, xsn, ycn, xcn8, ysn8, xsn8, ycn8;     // which products count negative
        logic [12:0]        xm6, ym6, xm7, ym7;
        logic [9:0]         ep6, ep7, ep8, ep9;
        logic [3:0]         xd6, yd6;                   // places to move down
        logic [1:0][19:0]   xc, yc, xs, ys;             // products with cosine and sine, in two parts
        logic [1:0][26:0]   u;
        assign xcn = xs7 ^ cs[p][13];
        assign ysn = !(ys7 ^ cs[p][27]);
        assign xsn = xs7 ^ cs[p][27];
        assign ycn = ys7 ^ cs[p][13];
        always_ff @(posedge clk) begin
            automatic logic        less = $signed(ye5[2*p]) < $signed(ye5[2*p+1]);
            automatic logic [9:0]  dx = ye5[2*p+1] - ye5[2*p], dy = ye5[2*p] - ye5[2*p+1];
            ep6 <= less ? ye5[2*p+1] : ye5[2*p];
            xd6 <= !less ? '0 : dx > 10'd13 ? 4'd13 : dx[3:0];
            yd6 <= less  ? '0 : dy > 10'd13 ? 4'd13 : dy[3:0];
            {xs6, xm6} <= {ys5[2*p], ym5[2*p]};
            {ys6, ym6} <= {ys5[2*p+1], ym5[2*p+1]};
            {xs7, xm7} <= {xs6, xm6 >> xd6};
            {ys7, ym7} <= {ys6, ym6 >> yd6};
            ep7 <= ep6;
            for (int h = 0; h < 2; h++) begin
                automatic logic [6:0] c = h == 0 ? cs[p][6:0]   : {1'b0, cs[p][12:7]};
                automatic logic [6:0] s = h == 0 ? cs[p][20:14] : {1'b0, cs[p][26:21]};
                xc[h] <= {20{xcn}} ^ (20'(xm7) * 20'(c));
                ys[h] <= {20{ysn}} ^ (20'(ym7) * 20'(s));
                xs[h] <= {20{xsn}} ^ (20'(xm7) * 20'(s));
                yc[h] <= {20{ycn}} ^ (20'(ym7) * 20'(c));
            end
            {xcn8, ysn8, xsn8, ycn8} <= {xcn, ysn, xsn, ycn};
            ep8 <= ep7;
            u[0] <= whole(xcn8, xc) + whole(ysn8, ys);
            u[1] <= whole(xsn8, xs) + whole(ycn8, yc);
            ep9 <= ep8;
        end
        for (genvar o = 0; o < 2; o++) begin : out
            logic [4:0]         z;
            logic [5:0][25:0]   n;
            logic [9:6][20:0]   d;
            assign n[5] = u[o][26] ? 26'(-u[o]) : u[o][25:0];
            for (genvar b = 4; b >= 0; b--) begin : skip
                assign z[b] = n[b+1][25 -: (1 << b)] == '0;
                assign n[b] = z[b] ? n[b+1] << (1 << b) : n[b+1];
            end
            always_ff @(posedge clk) begin
                d <= {d[8:6], {ys5[2*p+o], ye5[2*p+o], ym5[2*p+o][12:4], ym5[2*p+o][3:0] != '0 || yj5[2*p+o]}};
                if (w_rope[9]) begin
                    ys10[2*p+o] <= u[o][26];
                    ye10[2*p+o] <= ep9 + 10'd1 - 10'(z);
                    ym10[2*p+o] <= {n[0][25:17], n[0][16:0] != '0};
                end else
                    {ys10[2*p+o], ye10[2*p+o], ym10[2*p+o]} <= d[9];
            end
        end
    end

    // ------------------------------------------------------------------ rounding
    logic [63:0]            r8;
    logic [71:0]            r4;
    logic [7:0]             hs;                 // first half of a block
    logic [7:0][9:0]        he;
    logic [7:0][15:0]       hm, tm;
    always_ff @(posedge clk) if (w[10]) {hs, he, hm} <= {ys10, ye10, tm};
    for (genvar i = 0; i < 8; i++) begin : out8
        assign tm[i] = {ym10[i], 6'd0};
        vec_e4m3 #(.MW(10)) u_r (.clk, .s(ys10[i]), .e(ye10[i]), .m(ym10[i]), .y(r8[8*i +: 8]));
    end
    fp4_quant #(.N(16)) u_q (.clk, .s({ys10, hs}), .e({ye10, he}), .m({tm, hm}), .q(r4));
    vec_queue #(.W(TAG_W+65), .LG(Q_LG)) u_q8 (.clk, .rst_n, .room(room8), .take(go && o_e4m3), .put(w[12] && w_e4m3[12]),
        .d({w_tag[12], w_last[12], r8}), .valid(y8_valid), .ready(y8_ready), .q({y8_tag, y8_last, y8_data}));
    vec_queue #(.W(TAG_W+73), .LG(Q_LG)) u_q4 (.clk, .rst_n, .room(room4), .take(go && o_fp4 && m_beat[0]), .put(w[L] && w_fp4[L]),
        .d({w_tag[L], w_last[L], r4}), .valid(y4_valid), .ready(y4_ready), .q({y4_tag, y4_last, y4_data}));

    if (AW < 4) begin : g_size
        $error("size not supported");
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_fp4:   assert property (@(posedge clk) disable iff (!rst_n) cmd_valid && cmd_fp4 |-> cmd_beats[0]);
    a_rope:  assert property (@(posedge clk) disable iff (!rst_n) cmd_valid && cmd_rope |-> cmd_beats >= AW'(7));
    a_out:   assert property (@(posedge clk) disable iff (!rst_n) cmd_valid |-> cmd_e4m3 || cmd_fp4);
    a_cmd:   assert property (@(posedge clk) disable iff (!rst_n) cmd_valid && !cmd_ready |=> cmd_valid && $stable({cmd_tag, cmd_beats, cmd_vecs, cmd_bf16, cmd_plain, cmd_rope,
                                                                             cmd_pos, cmd_e4m3, cmd_fp4, cmd_gain, cmd_gain_same, cmd_deps}));
    a_cfg:   assert property (@(posedge clk) disable iff (!rst_n) v != '0 |-> $stable(cfg_exp_i));
    a_x:     assert property (@(posedge clk) disable iff (!rst_n) x_valid && !x_ready |=> x_valid && $stable(x_data));
    logic [BANK_LG:0] banks_full;                // commands whose angles are complete
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) banks_full <= '0;
        else        banks_full <= banks_full + (BANK_LG+1)'(ang_done) - (BANK_LG+1)'(oc_pop && o_rope);
    a_angles: assert property (@(posedge clk) disable iff (!rst_n) go && o_rope |-> banks_full != '0 || ang_done);
    a_bank:  assert property (@(posedge clk) disable iff (!rst_n) !(a_we && a_re && a_waddr[BANK_LG+2:3] == a_raddr[BANK_LG+2:3]));
    a_buf:   assert property (@(posedge clk) disable iff (!rst_n) !(b_we && b_re && b_waddr == b_raddr));
    for (genvar i = 0; i < 8; i++) begin : no_nan
        a_in: assert property (@(posedge clk) disable iff (!rst_n) x_valid && x_ready && bf16 |-> x_data[i][14:7] != '1);
        a_g:  assert property (@(posedge clk) disable iff (!rst_n) w[2] && !pl[2] |-> scale[i].g2[14:10] != '1);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
