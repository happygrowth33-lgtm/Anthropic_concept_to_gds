// fp8_dot16: 16 products of FP8 numbers and one running sum, exact.
//
//   s = (en ? floor(acc / 2**d) : 0) + sum of w[i] * x[i],   units of 2**-18
//
// A product of two 4-bit significands is shifted by 0..30 places into a 36-bit
// integer; 16 of them and the old sum meet in a tree of full adders. Four of
// these units are a row, 128 rows are a tile, so this is where the area is. The
// small modules below are kept as blocks in synthesis: mapping them one by one
// leaves the shifters as plain rows of AND-OR gates and lets each level of
// adders deliver complements, which the next level takes as they are.
`default_nettype none

// One level of full adders: complements of sum and carry. Fed with complements
// it delivers true values, because a full adder is its own dual.
(* keep_hierarchy *)
module attn_csa #(parameter int W = 37) (
    input  wire  [W-1:0] a, b, c,
    output logic [W-1:0] s, g
);
    assign s = ~(a ^ b ^ c);
    assign g = ~((a & b) | (c & (a | b)));
endmodule

// Significand products and exponent sums. A negative product leaves complemented
// (f = 1); n says that a one is still to be added. INV flips the polarity of a lane.
(* keep_hierarchy *)
module attn_mul #(parameter int N = 16, parameter bit [N-1:0] INV = '0) (
    input  wire  [N-1:0][8:0] w, x,             // {s, e, sg}
    output logic [N-1:0][7:0] m,
    output logic [N-1:0][4:0] e,
    output logic [N-1:0]      n, f
);
    function automatic logic [1:0] fa(input logic a, b, c);
        fa = {(a & b) | (c & (a | b)), a ^ b ^ c};
    endfunction
    function automatic logic [1:0] ha(input logic a, b);
        ha = {a & b, a ^ b};
    endfunction
    // 4 x 4 bits, columns reduced by hand
    function automatic logic [7:0] mul4(input logic [3:0] a, b);
        logic [3:0][3:0] q;                     // q[j][i] has weight i + j
        logic [1:0] c1, c2a, c2b, c2, c3a, c3b, c3, c4a, c4b, c4, c5a, c5, c6;
        for (int j = 0; j < 4; j++) q[j] = a & {4{b[j]}};
        c2a = ha(q[0][2], q[1][1]);
        c2b = ha(c2a[0], q[2][0]);
        c3a = ha(q[0][3], q[1][2]);
        c3b = fa(q[2][1], q[3][0], c3a[0]);
        c4a = fa(q[1][3], q[2][2], q[3][1]);
        c4b = fa(c4a[0], c3a[1], c3b[1]);
        c5a = fa(q[2][3], q[3][2], c4a[1]);
        c1  = ha(q[0][1], q[1][0]);
        c2  = ha(c2b[0], c1[1]);
        c3  = fa(c3b[0], c2a[1], c2b[1] | c2[1]);   // never both
        c4  = ha(c4b[0], c3[1]);
        c5  = fa(c5a[0], c4b[1], c4[1]);
        c6  = fa(q[3][3], c5a[1], c5[1]);
        mul4 = {c6, c5[0], c4[0], c3[0], c2[0], c1[0], q[0][0]};
    endfunction
    always_comb
        for (int i = 0; i < N; i++) begin
            n[i] = w[i][8] ^ x[i][8];
            f[i] = n[i] ^ INV[i];
            m[i] = mul4(w[i][3:0], x[i][3:0]) ^ {8{f[i]}};
            e[i] = 5'(w[i][7:4]) + 5'(x[i][7:4]);
        end
endmodule

// Selects of one shifter level: shift or not, and the fill bit for each case.
(* keep_hierarchy *)
module attn_shl_sel #(parameter int N = 16) (
    input  wire  [N-1:0] s, f,
    output logic [N-1:0] st, sn, fe, fn
);
    assign st = s;
    assign sn = ~s;
    assign fe = f & s;
    assign fn = f & ~s;
endmodule

// One shifter level: left by SH or not at all, both ends filled with f.
(* keep_hierarchy *)
module attn_shl #(parameter int N = 16, parameter int W = 8, parameter int SH = 1) (
    input  wire  [N-1:0][W-1:0]    a,
    input  wire  [N-1:0]           st, sn, fe, fn,
    output logic [N-1:0][W+SH-1:0] y
);
    always_comb
        for (int i = 0; i < N; i++)
            y[i] = ({a[i], SH'(0)} & {(W+SH){st[i]}}) | ({SH'(0), a[i]} & {(W+SH){sn[i]}})
                 | {{SH{fn[i]}}, (W-SH)'(0), {SH{fe[i]}}};
endmodule

// One level of the arithmetic right shift of a running sum.
(* keep_hierarchy *)
module attn_asr #(parameter int W = 47, parameter int SH = 1) (
    input  wire  [W-1:0] a,
    input  wire          st, sn, fe,
    output logic [W-1:0] y
);
    assign y = ((a >> SH) & {W{st}}) | (a & {W{sn}}) | {{SH{fe}}, (W-SH)'(0)};
endmodule

// Parallel-prefix adder, Brent-Kung: few cells, and its stage has time to spare.
// INV: deliver the complement of the sum.
(* keep_hierarchy *)
module attn_add #(parameter int W = 47, parameter bit INV = 1'b0) (
    input  wire  [W-1:0] a, b,
    input  wire          ci,
    output logic [W-1:0] s
);
    localparam int L = $clog2(W);
    always_comb begin
        automatic logic [W-1:0] g = a & b;
        automatic logic [W-1:0] p = a | b;
        g[0] = (a[0] & b[0]) | (ci & (a[0] | b[0]));
        for (int l = 0; l < L; l++)                 // groups of 2, 4, 8 ...
            for (int i = (2 << l) - 1; i < W; i += 2 << l) begin
                g[i] = g[i] | (p[i] & g[i - (1 << l)]);
                p[i] = p[i] & p[i - (1 << l)];
            end
        for (int l = L - 2; l >= 0; l--)            // and back to fill the gaps
            for (int i = (3 << l) - 1; i < W; i += 2 << l)
                g[i] = g[i] | (p[i] & g[i - (1 << l)]);
        s = a ^ b ^ {g[W-2:0], ci} ^ {W{INV}};
    end
endmodule

module fp8_dot16 import attn_pkg::*; (
    input  wire                    clk,
    // cycle 1, from registers
    input  wire  [NT-1:0][UN_W-1:0] w, x,
    input  wire  [ACC_W-1:0]       acc,
    input  wire                    en,          // add the old sum
    input  wire  [D_W-1:0]         d,
    // cycle 3
    output logic [ACC_W-1:0]       s
);
    localparam int U = 37;                      // product with inverted sign bit
    // Lanes 12..15 enter one level later than the others and therefore complemented.
    localparam bit [NT-1:0] LATE = 16'hF000;

    // --------------------------------------------------------------- products
    logic [NT-1:0]            n, f;
    logic [NT-1:0][4:0]       e;
    logic [NT-1:0][7:0]       m0;
    logic [NT-1:0][8:0]       m1;
    logic [NT-1:0][10:0]      m2;
    logic [NT-1:0][14:0]      m3;
    logic [NT-1:0][22:0]      m4;
    logic [NT-1:0][38:0]      m5;
    logic [4:0][NT-1:0]       sl, st, sn, fe, fn;
    logic [NT-1:0][U-1:0]     u;
    attn_mul #(.N(NT), .INV(LATE)) u_mul (.w, .x, .m(m0), .e, .n, .f);
    always_comb
        for (int k = 0; k < 5; k++)
            for (int i = 0; i < NT; i++) sl[k][i] = e[i][k];
    for (genvar k = 0; k < 5; k++) begin : g_sel
        attn_shl_sel #(.N(NT)) u_sel (.s(sl[k]), .f, .st(st[k]), .sn(sn[k]), .fe(fe[k]), .fn(fn[k]));
    end
    attn_shl #(.N(NT), .W(8),  .SH(1))  u_l0 (.a(m0), .st(st[0]), .sn(sn[0]), .fe(fe[0]), .fn(fn[0]), .y(m1));
    attn_shl #(.N(NT), .W(9),  .SH(2))  u_l1 (.a(m1), .st(st[1]), .sn(sn[1]), .fe(fe[1]), .fn(fn[1]), .y(m2));
    attn_shl #(.N(NT), .W(11), .SH(4))  u_l2 (.a(m2), .st(st[2]), .sn(sn[2]), .fe(fe[2]), .fn(fn[2]), .y(m3));
    attn_shl #(.N(NT), .W(15), .SH(8))  u_l3 (.a(m3), .st(st[3]), .sn(sn[3]), .fe(fe[3]), .fn(fn[3]), .y(m4));
    attn_shl #(.N(NT), .W(23), .SH(16)) u_l4 (.a(m4), .st(st[4]), .sn(sn[4]), .fe(fe[4]), .fn(fn[4]), .y(m5));
    // Four times the product: the two lowest bits only hold the fill. Inverting the
    // sign bit adds 2**36 per product; the 16 * 2**36 are taken off the old sum.
    always_comb
        for (int i = 0; i < NT; i++) u[i] = {~f[i], m5[i][37:2]};

    // --------------------------------------------------- old sum, shifted right
    logic [D_W:0][ACC_W-1:0] av;
    logic [ACC_W-1:0]        a0;
    assign av[D_W] = acc;
    for (genvar k = D_W - 1; k >= 0; k--) begin : g_asr
        logic t, z;
        assign t = d[k] & (k == D_W - 1 ? en : 1'b1);       // the first level also blanks
        assign z = ~d[k] & (k == D_W - 1 ? en : 1'b1);
        attn_asr #(.W(ACC_W), .SH(1 << k)) u_a (.a(av[k+1]), .st(t), .sn(z), .fe(av[k+1][ACC_W-1] & t), .y(av[k]));
    end
    assign a0 = {av[0][ACC_W-1:40] - 7'd1, av[0][39:0]};

    // ---------------------------------------- 17 numbers -> 2, six levels of adders
    // Every carry vector has a free lowest place: the ones of negative products go there.
    logic [3:0][U-1:0] as, ag, bs, bg;
    logic [3:0][U:0]   ac, bt, bc;
    for (genvar i = 0; i < 4; i++) begin : g_ab
        attn_csa #(.W(U)) u_a (.a(u[3*i]), .b(u[3*i+1]), .c(u[3*i+2]), .s(as[i]), .g(ag[i]));
        assign ac[i] = {ag[i], ~n[i]};                      // complements
        attn_csa #(.W(U)) u_b (.a(as[i]), .b(ac[i][U-1:0]), .c(u[12+i]), .s(bs[i]), .g(bg[i]));
        assign bt[i] = {~ac[i][U], bs[i]};                  // true
        assign bc[i] = {bg[i], n[4+i]};
    end
    logic [2:0][U:0]   cs, cg;
    logic [2:0][U+1:0] cc;
    logic [ACC_W-1:0]  c2;
    attn_csa #(.W(U+1)) u_c0 (.a(bt[0]), .b(bc[0]), .c(bt[1]),   .s(cs[0]), .g(cg[0]));
    attn_csa #(.W(U+1)) u_c1 (.a(bc[1]), .b(bt[2]), .c(bc[2]),   .s(cs[1]), .g(cg[1]));
    attn_csa #(.W(U+1)) u_c2 (.a(bt[3]), .b(bc[3]), .c(a0[U:0]), .s(cs[2]), .g(cg[2]));
    always_comb
        for (int i = 0; i < 3; i++) cc[i] = {cg[i], ~n[8+i]};
    assign c2 = {~a0[ACC_W-1:U+1], cs[2]};                  // complement
    logic [U:0]        d0s, d0g;
    logic [U+1:0]      d1s, d1g, d0, d0c;
    logic [ACC_W-1:0]  d1;
    logic [U+2:0]      d1c;
    attn_csa #(.W(U+1)) u_d0 (.a(cs[0]), .b(cc[0][U:0]), .c(cs[1]), .s(d0s), .g(d0g));
    attn_csa #(.W(U+2)) u_d1 (.a(cc[1]), .b(c2[U+1:0]),  .c(cc[2]), .s(d1s), .g(d1g));
    assign d0  = {~cc[0][U+1], d0s};                        // true
    assign d0c = {d0g, n[11]};
    assign d1  = {~c2[ACC_W-1:U+2], d1s};
    assign d1c = {d1g, n[12]};
    // The register sits before the last two of the six levels. One level later the first stage
    // needed the whole clock cycle after layout and the second two thirds of it.
    logic [U+1:0]      d0_q, d0c_q;
    logic [ACC_W-1:0]  d1_q;
    logic [U+2:0]      d1n_q;
    logic [2:0]        n_q;
    always_ff @(posedge clk) begin                          // four numbers and three ones
        d0_q  <= d0;
        d0c_q <= d0c;
        d1_q  <= d1;
        d1n_q <= ~d1c;
        n_q   <= n[15:13];
    end
    logic [U+1:0]      es, eg;
    logic [ACC_W-1:0]  e1;
    logic [U+2:0]      e1c, fs, fg;
    logic [ACC_W-1:0]  sum;
    attn_csa #(.W(U+2)) u_e (.a(d0_q), .b(d0c_q), .c(d1_q[U+1:0]), .s(es), .g(eg));
    assign e1  = {~d1_q[ACC_W-1:U+2], es};                  // complement
    assign e1c = {eg, ~n_q[0]};
    attn_csa #(.W(U+3)) u_f (.a(e1[U+2:0]), .b(e1c), .c(d1n_q), .s(fs), .g(fg));
    attn_add #(.W(ACC_W)) u_add (.a({~e1[ACC_W-1:U+3], fs}), .b(ACC_W'({fg, n_q[1]})), .ci(n_q[2]), .s(sum));
    always_ff @(posedge clk) s <= sum;
endmodule
`default_nettype wire
