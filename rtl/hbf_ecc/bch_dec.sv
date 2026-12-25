// bch_dec: one stored word of 576 cells -> 512 data bits, one word per cycle.
//
// Fixed latency DEC_LAT = 9 cycles, no back-pressure; the tag travels with the word.
// Outputs, valid with o_valid (o_ncorr and the flags are zero otherwise):
//   o_erased  at least two marker cells read 1 and at most 8 cells of c[571:0] read 0
//   o_uecc    not erased, and no code word within 6 cells (7 errors are always seen)
//   o_ncorr   cells corrected among c[572:0], 0..6; zero when a flag is set
//   o_data    corrected data; not valid with a flag set (erased: the data as read;
//             uecc: the data with the attempted correction, so that the decision does
//             not have to reach all 512 data bits within the last cycle)
// The two flags never come together. Errors in the marker cells cost nothing.
//
//   stage 1        input register
//   stage 2        syndromes S1 S3 .. S11 (XOR trees), parity of c[572:0], markers
//   stages 3-7     Berlekamp-Massey without inversion, one step per stage (two in 3)
//   stage 8        root search over all 572 positions at once, roots counted per 7
//   stage 9        roots = degree?  parity agrees?  correct, register the output
// Nearly every word is clean. With HOLD the registers of stages 3-8 load only for
// words with a non-zero syndrome, so their logic is still for clean words.
`default_nettype none
module bch_dec
    import bch_code_pkg::*;
#(
    parameter int TAG_W = 8,                    // travels with the word, unchanged
    parameter bit HOLD  = 1'b1                  // 0: the late stages load every valid word
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [CW-1:0]       i_code,
    output logic                o_valid,
    output logic [TAG_W-1:0]    o_tag,
    output logic [K-1:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    if (!CODE_OK) begin : g_bad_code
        $error("bch_code_pkg: generator polynomial is not of degree 60 with binary coefficients");
    end

    localparam int ZC = ZMAX + 1;               // zero counts stop here: enough to tell "at most ZMAX"
    localparam int CG = 7;                      // roots counted per group in stage 8: one 7:3 counter
    localparam int NG = (N + CG - 1) / CG;      // 82 groups
    localparam int NZ = (N + 7) / 8;            // 72 bytes for the zero count

    // ------------------------------------------------------------- helpers
    // zeros among 8 cells, 0..8
    function automatic logic [3:0] zeros8(logic [7:0] x);
        logic [3:0][1:0] a;
        logic [1:0][2:0] b;
        for (int i = 0; i < 4; i++) a[i] = 2'(!x[2*i]) + 2'(!x[2*i+1]);
        for (int i = 0; i < 2; i++) b[i] = 3'(a[2*i]) + 3'(a[2*i+1]);
        return 4'(b[0]) + 4'(b[1]);
    endfunction

    function automatic logic [3:0] sat(logic [3:0] a, logic [3:0] b);
        logic [4:0] s;
        s = 5'(a) + 5'(b);
        return s > 5'(ZC) ? 4'(ZC) : s[3:0];
    endfunction

    typedef logic [NZ-1:0][3:0] zarr_t;

    // `levels` rounds of pairwise saturating sums over the first n entries
    function automatic zarr_t sat_levels(zarr_t a, int n, int levels);
        for (int l = 0; l < levels; l++) begin
            for (int i = 0; i < NZ/2; i++)
                if (i < (n + 1) / 2) a[i] = 2*i + 1 < n ? sat(a[2*i], a[2*i+1]) : a[2*i];
            n = (n + 1) / 2;
        end
        return a;
    endfunction

    function automatic logic [1:0] fa(logic a, logic b, logic c);
        return {(a & b) | (a & c) | (b & c), a ^ b ^ c};
    endfunction

    // ones among 7: three full adders
    function automatic logic [2:0] ones7(logic [6:0] x);
        logic [1:0] p, q, r, t;
        p = fa(x[0], x[1], x[2]);
        q = fa(x[3], x[4], x[5]);
        r = fa(p[0], q[0], x[6]);
        t = fa(p[1], q[1], r[1]);
        return {t, r[0]};
    endfunction

    // Sum modulo 4 of NG + 1 numbers, added in pairs in a balanced tree: two gate levels per
    // level, where a full count modulo 8 would need its long carries.
    typedef logic [NG:0][1:0] m4arr_t;
    function automatic logic [1:0] sum_mod4(m4arr_t a);
        int n;
        n = NG + 1;
        for (int l = 0; l < 8; l++) begin
            for (int i = 0; i <= NG / 2; i++)
                if (2*i + 1 < n)
                    a[i] = {a[2*i][1] ^ a[2*i+1][1] ^ (a[2*i][0] & a[2*i+1][0]), a[2*i][0] ^ a[2*i+1][0]};
                else if (2*i < n)
                    a[i] = a[2*i];
            n = (n + 1) / 2;
        end
        return a[0];
    endfunction

    // {at least 3, at least 2, at least 1} over all groups, from the same code per group
    typedef logic [NG-1:0][2:0] tharr_t;
    function automatic logic [2:0] at_least(tharr_t t);
        int n;
        logic [2:0] x, y;
        n = NG;
        for (int l = 0; l < 8; l++) begin
            for (int i = 0; i < (NG + 1) / 2; i++)
                if (2*i + 1 < n) begin
                    x = t[2*i];
                    y = t[2*i+1];
                    t[i] = {x[2] | y[2] | (x[1] & y[0]) | (x[0] & y[1]), x[1] | y[1] | (x[0] & y[0]), x[0] | y[0]};
                end else if (2*i < n) begin
                    t[i] = t[2*i];
                end
            n = (n + 1) / 2;
        end
        return t[0];
    endfunction

    // --------------------------------------------------- side pipeline, all words
    logic [8:1]             v;                  // valid
    logic [8:2]             d;                  // valid, some syndrome non-zero
    logic [8:1][TAG_W-1:0]  tag;
    logic [8:2][K-1:0]      data;
    logic [8:2]             sp;                 // parity of c[572:0]
    logic [4:2]             mk;                 // two or three marker cells read 1
    logic [8:5]             er;                 // erased
    logic [CW-1:0]          c1;                 // stage 1: the word as read

    logic [T-1:0][M-1:0]    syn_c;              // S1, S3, .., S11 of the word in stage 1
    logic                   any_c;
    logic                   mk_c;
    logic [8:3]             ld;                 // stage k loads its decoding registers
    zarr_t                  z1, z2_d, z3_d, z4_d, z5_d;
    logic [NZ/2-1:0][3:0]   z2;                 // zero counts on their way
    logic [8:0][3:0]        z3;
    logic [2:0][3:0]        z4;

    assign mk_c = (c1[MK] & c1[MK+1]) | (c1[MK] & c1[MK+2]) | (c1[MK+1] & c1[MK+2]);
    for (genvar k = 3; k <= 8; k++) begin : g_ld
        assign ld[k] = HOLD ? d[k-1] : v[k-1];
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v <= '0;
            d <= '0;
        end else begin
            v <= {v[7:1], i_valid};
            d <= {d[7:2], v[1] && any_c};
        end

    always_ff @(posedge clk) begin
        if (i_valid) begin
            tag[1] <= i_tag;
            c1     <= i_code;
        end
        if (v[1]) begin
            tag[2]  <= tag[1];
            data[2] <= c1[K-1:0];
            sp[2]   <= ^c1[N:0];
            mk[2]   <= mk_c;
        end
        for (int k = 3; k <= 8; k++)
            if (v[k-1]) begin
                tag[k]  <= tag[k-1];
                data[k] <= data[k-1];
                sp[k]   <= sp[k-1];
            end
        for (int k = 3; k <= 4; k++) if (v[k-1]) mk[k] <= mk[k-1];
        if (v[4]) er[5] <= mk[4] && (z5_d[0] <= 4'(ZMAX));
        for (int k = 6; k <= 8; k++) if (v[k-1]) er[k] <= er[k-1];
    end

    // ---------------------------------------- erased: zeros in c[571:0], stages 2-5
    // Only words whose markers say "erased" are counted; the others hold the counter.
    for (genvar g = 0; g < NZ; g++) begin : g_zero
        logic [7:0] x;
        for (genvar i = 0; i < 8; i++) begin : g_in
            if (8*g + i < N) begin : g_on
                assign x[i] = c1[8*g + i];
            end else begin : g_off
                assign x[i] = 1'b1;
            end
        end
        assign z1[g] = zeros8(x);
    end
    assign z2_d = sat_levels(z1, NZ, 1);
    assign z3_d = sat_levels(zarr_t'(z2), NZ / 2, 2);
    assign z4_d = sat_levels(zarr_t'(z3), 9, 2);
    assign z5_d = sat_levels(zarr_t'(z4), 3, 2);
    always_ff @(posedge clk) begin
        if (v[1] && mk_c)  z2 <= z2_d[NZ/2-1:0];
        if (v[2] && mk[2]) z3 <= z3_d[8:0];
        if (v[3] && mk[3]) z4 <= z4_d[2:0];
    end

    // ------------------------------------------------------ stage 2: syndromes
    logic [N-1:0] r1;
    assign r1 = {c1[K-1:0], c1[N-1:K]};          // polynomial order: bit k is the coefficient of x^k
    for (genvar j = 0; j < T; j++) begin : g_syn
        for (genvar b = 0; b < M; b++) begin : g_bit
            assign syn_c[j][b] = ^(r1 & SYN_MASK[M*j + b]);
        end
    end
    assign any_c = syn_c != '0;

    // ------------------------------------------- stages 3-7: Berlekamp-Massey
    gf_t  [6:2][T-1:0] syn;                      // odd syndromes, with the state they belong to
    bm_t  [7:3]        st, st_d;
    always_ff @(posedge clk)
        if (HOLD ? v[1] && any_c : v[1]) syn[2] <= syn_c;
    assign st_d[3] = bm_trim(1, bm_step(1, bm_trim(0, bm_step(0, bm_init(), syn[2])), syn[2]));
    for (genvar s = 2; s < T; s++) begin : g_bm
        assign st_d[s+2] = bm_trim(s, bm_step(s, st[s+1], syn[s+1]));
    end
    always_ff @(posedge clk) begin
        for (int k = 3; k <= 7; k++) if (ld[k]) st[k] <= st_d[k];
        for (int k = 3; k <= 6; k++) if (ld[k]) syn[k] <= syn[k-1];
    end

    // ------------------------------------------------ stage 8: root search
    // Position k is a root when Lambda(x) = 0 at x = a^-k. Split
    //   Lambda(x) = A(x) + L3(x^3) + Lambda_5 x^5
    //   A(x)  = Lambda_0 + Lambda_1 x + Lambda_2 x^2 + Lambda_4 x^4   affine in the bits of x
    //   L3(y) = Lambda_3 y + Lambda_6 y^2                             linear in the bits of y
    // since squaring is linear. A and L3 are read from tables over the two 5-bit halves of
    // their argument; y = x^3 takes only 341 values. Each bit of Lambda_5 x^5 is one of the
    // 1024 XOR forms of the bits of Lambda_5, built once. Per position: 3 additions.
    gf_t [T:0]          lam;
    gf_t [M-1:0]        va, vb;                 // A and L3 at x = a^c, without Lambda_0
    htab_t              a_lo, a_hi, l3_lo, l3_hi;
    gf_t [Q/3-1:0]      l3;                     // L3 at y = a^(3j)
    logic [31:0]        f_lo, f_hi;
    logic [Q:0]         bank5;                  // bit m: XOR of the bits of Lambda_5 selected by m
    logic [N-1:0]       root;
    assign lam = st[7].lam;
    for (genvar c = 0; c < M; c++) begin : g_col
        assign va[c] = gf_cmul(lam[1], c) ^ gf_cmul(lam[2], 2*c) ^ gf_cmul(lam[4], 4*c);
        assign vb[c] = gf_cmul(lam[3], c) ^ gf_cmul(lam[6], 2*c);
    end
    assign a_lo  = half_table(lam[0], va[4:0]);
    assign a_hi  = half_table('0, va[9:5]);
    assign l3_lo = half_table('0, vb[4:0]);
    assign l3_hi = half_table('0, vb[9:5]);
    for (genvar j = 0; j < Q/3; j++) begin : g_l3
        assign l3[j] = l3_lo[ALPHA[3*j][4:0]] ^ l3_hi[ALPHA[3*j][9:5]];
    end
    assign f_lo = xor_forms5(lam[5][4:0]);
    assign f_hi = xor_forms5(lam[5][9:5]);
    for (genvar m = 0; m <= Q; m++) begin : g_bank
        assign bank5[m] = f_lo[m % 32] ^ f_hi[m / 32];
    end
    for (genvar k = 0; k < N; k++) begin : g_pos
        localparam int E = (Q - k) % Q;         // x = a^E
        gf_t l5;
        for (genvar b = 0; b < M; b++) begin : g_bit
            assign l5[b] = bank5[MULMAT[5*E % Q][b*M +: M]];
        end
        assign root[k] = (a_lo[ALPHA[E][4:0]] ^ a_hi[ALPHA[E][9:5]] ^ l3[E % (Q/3)] ^ l5) == '0;
    end

    logic [NG-1:0][2:0] pc_d, pc;
    for (genvar g = 0; g < NG; g++) begin : g_cnt
        logic [CG-1:0] x;
        for (genvar i = 0; i < CG; i++) begin : g_in
            if (CG*g + i < N) begin : g_on
                assign x[i] = root[CG*g + i];
            end else begin : g_off
                assign x[i] = 1'b0;
            end
        end
        assign pc_d[g] = ones7(x);
    end

    logic [K-1:0] rt;                            // roots on data positions, x^(R+i) is data bit i
    logic [3:0]   len;
    always_ff @(posedge clk)
        if (ld[8]) begin
            rt  <= root[N-1:R];
            pc  <= pc_d;
            len <= st[7].len;
        end

    // ------------------------------------------------------ stage 9: decision
    // L corrections in c[571:0]; if the parity cell disagrees with L it is wrong too.
    // The decoder is right when Lambda has L roots among the 572 positions. Lambda has degree
    // at most L, so when L <= T the count is at most L: it equals L when it is L modulo 4,
    // except that it might be L - 4, which "at least 3 roots" rules out for L >= 4.
    m4arr_t     m4_in;
    tharr_t     th_in;
    logic [1:0] m4;
    logic [2:0] th;
    logic       mis, fail;
    logic [3:0] ncb;
    for (genvar g = 0; g < NG; g++) begin : g_leaf
        assign m4_in[g] = pc[g][1:0];
        assign th_in[g] = {pc[g][2] | (pc[g][1] & pc[g][0]), pc[g][2] | pc[g][1], |pc[g]};
    end
    assign m4_in[NG] = 2'd0 - len[1:0];         // so that the sum is zero when the count is L
    assign m4   = sum_mod4(m4_in);
    assign th   = at_least(th_in);
    assign mis  = sp[8] ^ len[0];
    assign ncb  = len + 4'(mis);
    assign fail = m4 != 2'd0 || (len >= 4'd4 && !th[2]) || ncb > 4'(T);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            o_valid  <= 1'b0;
            o_ncorr  <= '0;
            o_uecc   <= 1'b0;
            o_erased <= 1'b0;
        end else begin
            o_valid  <= v[8];
            o_erased <= v[8] && er[8];
            o_uecc   <= v[8] && !er[8] && d[8] && fail;
            o_ncorr  <= !v[8] || er[8] ? 3'd0 : d[8] ? (fail ? 3'd0 : ncb[2:0]) : 3'(sp[8]);
        end
    always_ff @(posedge clk)
        if (v[8]) begin
            o_tag  <= tag[8];
            o_data <= d[8] && !er[8] ? data[8] ^ rt : data[8];
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    // Lambda_0 is a product of non-zero discrepancies; a polynomial of degree 6 has 6 roots at most
    a_lam0:  assert property (@(posedge clk) disable iff (!rst_n) d[7] |-> lam[0] != '0);
    a_roots: assert property (@(posedge clk) disable iff (!rst_n) d[7] |-> $countones(root) <= T);
    // the decision in stage 9 relies on this: no more roots than L
    a_deg:   assert property (@(posedge clk) disable iff (!rst_n)
                              d[7] && st[7].len <= 4'(T) |-> $countones(root) <= int'(st[7].len));
    a_excl:  assert property (@(posedge clk) disable iff (!rst_n) !(o_uecc && o_erased));
    a_ncorr: assert property (@(posedge clk) disable iff (!rst_n) o_ncorr <= 3'(T));
    a_quiet: assert property (@(posedge clk) disable iff (!rst_n) !o_valid |-> !o_uecc && !o_erased && o_ncorr == '0);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
