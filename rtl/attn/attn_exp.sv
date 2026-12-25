// attn_exp: from scores to probabilities, for four neighbouring rows.
//
// The rows deliver their scores one cycle after another, token by token, so one
// multiplier and one classifier serve all four.
//
//   s   = saturate22(floor(n * c / 2**k))      log2 of the probability, 12 fraction bits
//   m   = largest floor(s / 2**12) of all tokens so far that are not masked
//   d   = increase of m by this block          -> the row shifts its old sums by d
//   p   = 2**(s / 2**12 - m) * 2**7            nearest E4M3 number, 0 for masked tokens
//   den = floor(den / 2**d) + sum of p         units of 2**-9
//
// With s = i + f, i integer and 0 <= f < 1, 2**s has the exponent i, and its 3-bit
// mantissa follows from comparing f with constants. All of them are among log2(1 + j/16),
// j = 1..15, also where p is subnormal. So a score is kept as i, the number g of
// constants not above f, and whether f is zero.
//
// p, d and den belong to the last block whose 16 scores are complete. They stay until four
// cycles after the last score of the next block; the sequencer starts the value pass in time.
//
//   last score of a row in cycle 0: d in cycle 5, p and den in cycle 22
`default_nettype none
module attn_exp import attn_pkg::*; #(
    localparam int S_W = 22                             // 10 integer and 12 fraction bits
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [15:0]                     cfg_c,      // constant while scores arrive
    input  wire  [5:0]                      cfg_k,
    input  wire  [3:0]                      n_v,        // row i one cycle after row i - 1
    input  wire  [3:0][N_W-1:0]             n,
    input  wire                             n_j0,       // with n_v[0]: first block of a job
    input  wire                             n_msk,      // with n_v[0]: token masked
    output logic [3:0][NT-1:0][P_W-1:0]     p,
    output logic [3:0][D_W-1:0]             d,
    output logic [3:0][DEN_W-1:0]           den
);
    localparam int I_W = S_W - 12;
    localparam int T_W = $clog2(NT);
    // Least f in units of 2**-12 with 2**f >= 1 + j/16.
    localparam logic [11:0] TH [1:15] = '{12'd359,  12'd697,  12'd1016, 12'd1319, 12'd1607,
                                          12'd1882, 12'd2145, 12'd2397, 12'd2638, 12'd2870,
                                          12'd3093, 12'd3307, 12'd3515, 12'd3715, 12'd3909};

    // ---------------------------------------- one score per cycle: collect, scale
    logic                   a_v, b_v, c_v;
    logic [1:0]             a_r, b_r, c_r;
    logic [T_W-1:0]         a_t, b_t, c_t;              // token
    logic                   a_j0, a_msk, b_j0, b_msk, c_j0, c_msk;
    logic [N_W-1:0]         a_n, n_any;
    localparam int M_W = N_W + 16;
    logic [1:0][M_W-1:0]    m2, b_m;                    // product as two numbers to be added
    logic [M_W-1:0]         b_s;
    logic [S_W-1:0]         c_s;
    // 16 rows of a signed number times one bit of c, and six levels of full adders. The sign
    // bits enter inverted; the correction for that sits in the first and in the last row.
    function automatic logic [1:0][M_W-1:0] mul(input logic [N_W-1:0] a, input logic [15:0] c);
        logic [15:0][M_W-1:0] r, t;
        for (int j = 0; j < 16; j++) begin
            r[j] = M_W'(a & {N_W{c[j]}}) << j;
            r[j][j + N_W - 1] = ~r[j][j + N_W - 1];
        end
        r[0][N_W -: 2]  = {r[0][N_W-1], ~r[0][N_W-1]};
        r[15][M_W-1]    = 1'b1;
        for (int k = 16; k > 2; k = k - k / 3) begin
            t = r;
            for (int i = 0; i < k / 3; i++) begin
                r[2*i]   = t[3*i] ^ t[3*i+1] ^ t[3*i+2];
                r[2*i+1] = ((t[3*i] & t[3*i+1]) | (t[3*i+2] & (t[3*i] | t[3*i+1]))) << 1;
            end
            for (int i = 0; i < k % 3; i++) r[2*(k/3) + i] = t[3*(k/3) + i];
        end
        mul = r[1:0];
    endfunction
    always_comb begin
        n_any = '0;
        for (int i = 0; i < 4; i++) n_any |= n[i] & {N_W{n_v[i]}};
        m2  = mul(a_n, cfg_c);
        b_s = $signed(b_m[0] + b_m[1]) >>> cfg_k;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_v <= 1'b0;
            b_v <= 1'b0;
            c_v <= 1'b0;
            a_t <= '1;
        end else begin
            a_v <= |n_v;
            b_v <= a_v;
            c_v <= b_v;
            if (n_v[0]) a_t <= a_t + 1'b1;
        end
    always_ff @(posedge clk) begin
        a_r <= {n_v[3] | n_v[2], n_v[3] | n_v[1]};
        a_n <= n_any;
        if (n_v[0]) begin                               // holds for the other rows, too
            a_j0  <= n_j0;
            a_msk <= n_msk;
        end
        {b_r, b_t, b_j0, b_msk} <= {a_r, a_t, a_j0, a_msk};
        b_m <= m2;
        {c_r, c_t, c_j0, c_msk} <= {b_r, b_t, b_j0, b_msk};
        c_s <= (&b_s[M_W-1:S_W-1] || ~|b_s[M_W-1:S_W-1]) ? b_s[S_W-1:0] : {b_s[M_W-1], {(S_W-1){~b_s[M_W-1]}}};
    end

    // ---------------------------------------------------- classify, running maximum
    typedef struct packed {
        logic [I_W-1:0] i;
        logic [3:0]     g;
        logic           nz;
    } score_t;
    score_t                 c_e;
    logic [15:1]            ge;
    score_t [3:0][NT-1:0]   sb;                         // scores of the last block per row
    logic [NT-1:0]          mb;                         // its mask, the same for all rows
    logic [3:0][I_W-1:0]    mr;                         // maximum so far
    logic [3:0]             mr_ok;
    logic                   c_ok, c_hit;
    always_comb begin
        for (int j = 1; j < 16; j++) ge[j] = c_s[11:0] >= TH[j];
        c_e.i    = c_s[S_W-1:12];
        c_e.nz   = c_s[11:0] != '0;
        c_e.g[3] = ge[8];                               // ge is a thermometer
        c_e.g[2] = ge[8] ? ge[12] : ge[4];
        c_e.g[1] = ge[{c_e.g[3:2], 2'b10}];
        c_e.g[0] = ge[{c_e.g[3:1], 1'b1}];
        c_ok     = mr_ok[c_r] && !(c_j0 && c_t == '0);  // a new job forgets the old maximum
        c_hit    = !c_msk && (!c_ok || $signed(c_e.i) > $signed(mr[c_r]));
    end
    always_ff @(posedge clk)
        if (c_v) begin
            sb[c_r][c_t] <= c_e;
            if (c_r == '0) mb[c_t] <= c_msk;
            mr_ok[c_r] <= c_ok | ~c_msk;
            if (c_hit) mr[c_r] <= c_e.i;
        end

    // ------------------------------------------ a row's block is complete: m, d, den
    logic                   e_v, f_v, e_j0, f_j0;
    logic [1:0]             e_r, f_r;
    logic [3:0][I_W-1:0]    mc;                         // reference of the last complete block
    logic [3:0]             mc_ok;
    logic [I_W-1:0]         rise;
    logic [DEN_W-1:0]       den_s;
    assign rise  = mr[e_r] - mc[e_r];                   // never negative
    assign den_s = den[f_r] >> d[f_r];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            e_v <= 1'b0;
            f_v <= 1'b0;
        end else begin
            e_v <= c_v && c_t == '1;
            f_v <= e_v;
        end
    always_ff @(posedge clk) begin
        {e_r, e_j0} <= {c_r, c_j0};
        {f_r, f_j0} <= {e_r, e_j0};
        if (e_v) begin
            mc[e_r]    <= mr[e_r];
            mc_ok[e_r] <= mr_ok[e_r];
            d[e_r]     <= e_j0 || !mc_ok[e_r] ? '0 : |rise[I_W-1:D_W] ? '1 : rise[D_W-1:0];
        end
    end

    // ------------------------------------------------ one probability per cycle and row
    // e4m3(2**(f - q) * 2**7): the exponent is 14 - q; below 1 the value is subnormal and
    // loses a mantissa bit per step. Exactly half of the smallest number rounds to 0 (even).
    function automatic logic [P_W-1:0] prob(input logic [I_W-1:0] q, input logic [3:0] g, input logic nz);
        logic [5:0] v;
        v = 6'd16 + 6'(g);                              // 2**f in sixteenths, rounded down
        case (q)
            I_W'(14): prob = P_W'((v + 6'd2) >> 2);
            I_W'(15): prob = P_W'((v + 6'd4) >> 3);
            I_W'(16): prob = P_W'((v + 6'd8) >> 4);
            I_W'(17): prob = P_W'(nz);
            default:  prob = q > I_W'(17) ? '0 : {4'd14 - q[3:0], 3'b0} + P_W'((6'(g) + 6'd1) >> 1);
        endcase
    endfunction
    function automatic logic [DEN_W-1:0] prob_int(input logic [P_W-1:0] c);
        logic [UN_W-1:0] u;
        u = unpack({1'b0, c});
        prob_int = DEN_W'(u[3:0]) << u[7:4] >> 1;
    endfunction
    // A single one walks through `go`: with go[t + i] row i converts its score t. So row i does
    // the same one cycle after row i - 1, and no address has to be decoded. The mask is read
    // for row 0 and travels along: the next block may have changed it when row 3 wants it.
    logic [NT+2:0]          go;
    logic [3:0]             w_v, q_v, w_msk;
    logic [2:0]             w_mskd;
    score_t [3:0]           w_e;
    logic [3:0][P_W-1:0]    q_p;
    assign w_msk = {w_mskd, |(go[NT-1:0] & mb)};
    always_comb
        for (int i = 0; i < 4; i++) begin
            w_v[i] = 1'b0;
            w_e[i] = '0;
            for (int t = 0; t < NT; t++) begin
                w_v[i] |= go[t + i];
                w_e[i] |= sb[i][t] & {$bits(score_t){go[t + i]}};
            end
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            go  <= '0;
            q_v <= '0;
        end else begin
            go  <= {go[NT+1:0], e_v && e_r == '0};
            q_v <= w_v;
        end
    always_ff @(posedge clk) begin
        w_mskd <= w_msk[2:0];
        for (int i = 0; i < 4; i++) begin
            q_p[i] <= w_msk[i] ? '0 : prob(mc[i] - w_e[i].i, w_e[i].g, w_e[i].nz);
            if (q_v[i]) p[i] <= {q_p[i], p[i][NT-1:1]};         // token 0 comes first and ends in place 0
            if (f_v && f_r == 2'(i)) den[i] <= f_j0 ? '0 : den_s;
            else if (q_v[i])         den[i] <= den[i] + prob_int(q_p[i]);
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one:   assert property (@(posedge clk) disable iff (!rst_n) $onehot0(n_v));
    a_order: assert property (@(posedge clk) disable iff (!rst_n) c_v && c_r != '0 |-> $past(c_v) && c_r == $past(c_r) + 2'd1);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
