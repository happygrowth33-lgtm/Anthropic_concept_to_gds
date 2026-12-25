// attn_norm: empties the running sums of a finished attention job and divides.
//
//   o[d] = (acc[d] * 2**-18) / (den * 2**-9), correctly rounded to BF16 (nearest, ties to even)
//
// The rows are read one after another, 48 words each. A word holds four sums and, in the
// first word of a row, the row's denominator. Numerator and denominator are brought to the
// form 1.xxx, then ten steps of a restoring division yield the integer bit, seven fraction
// bits, the rounding bits and, from the remainder, whether anything is left. No reciprocal
// and no approximation: the largest error is half a unit in the last place by construction.
// Four dividers, 6,144 cycles for 128 rows; a job of 128 blocks takes 14,336.
`default_nettype none
module attn_norm import attn_pkg::*; #(
    parameter int ROWS  = 128,
    parameter int TAG_W = 8,
    parameter int NGR   = 16,                   // groups of rows; the order takes one cycle more for each, and so does the word
    parameter int F_LG  = 5,                    // result FIFO, words, log2; more than the pipeline holds
    localparam int R_W  = $clog2(ROWS)
) (
    input  wire                     clk,
    input  wire                     rst_n,
    // finished jobs; the sequencer never has more than three under way
    input  wire                     j_valid,
    input  wire                     j_bank,
    input  wire  [TOK_W-1:0]        j_tok,
    input  wire  [TAG_W-1:0]        j_tag,
    output logic [1:0]              done,       // the bank has been read completely
    // accumulator words of the rows
    output logic                    dr_v,
    output logic                    dr_bank,
    output logic [R_W-1:0]          dr_row,
    output logic [XA_W-1:0]         dr_addr,
    input  wire                     da_v,       // words in the order they were asked for; three cycles later from the first group
    input  wire  [AW_W-1:0]         da,
    // storage of the result FIFO, a RAM outside
    output logic                    m_we,
    output logic [F_LG-1:0]         m_waddr,
    output logic [NG*16-1:0]        m_wdata,
    output logic                    m_re,
    output logic [F_LG-1:0]         m_raddr,
    input  wire  [NG*16-1:0]        m_rdata,
    // results, row by row, dimensions 4*word .. 4*word+3
    output logic                    o_valid,
    input  wire                     o_ready,
    output logic [TAG_W-1:0]        o_tag,
    output logic [R_W-1:0]          o_row,
    output logic [5:0]              o_word,
    output logic                    o_last,     // of the job
    output logic [NG-1:0][15:0]     o_data
);
    // ------------------------------------------------------------------- jobs
    typedef struct packed {
        logic             bank;
        logic [TOK_W-1:0] tok;
        logic [TAG_W-1:0] tag;
    } job_t;
    job_t [3:0]  jq;
    logic [2:0]  j_wp, j_rp, j_op;              // written, being read, being delivered
    job_t        jr, jo;
    assign jr = jq[j_rp[1:0]];
    assign jo = jq[j_op[1:0]];
    always_ff @(posedge clk) if (j_valid) jq[j_wp[1:0]] <= {j_bank, j_tok, j_tag};

    // ------------------------------------------------- read, one word per cycle
    logic [R_W-1:0] row;
    logic [5:0]     word;
    logic [F_LG:0]  used;                       // words on their way or in the FIFO
    logic           issue, row_end, job_end, f_pop;
    // Words of the last group take 2 (NGR - 1) cycles longer than those of the first: the next job waits so long, then they
    // never overtake each other. The bank is free when the last group has read.
    localparam int GAP = 2 * (NGR - 1);
    logic [GAP:0]     wait_q;
    logic [NGR+1:0]   end_q;
    logic [NGR+1:0]   end_bank;
    assign issue   = j_wp != j_rp && !used[F_LG] && wait_q[GAP:0] == '0;
    assign row_end = word == 6'(VB - 1);
    assign job_end = row_end && TOK_W'(row) == jr.tok - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            j_wp  <= '0;
            j_rp  <= '0;
            row   <= '0;
            word  <= '0;
            used  <= '0;
            dr_v  <= 1'b0;
            end_q <= '0;
            wait_q <= '0;
        end else begin
            j_wp  <= j_wp + 3'(j_valid);
            j_rp  <= j_rp + 3'(issue && job_end);
            used  <= used + (F_LG+1)'(issue) - (F_LG+1)'(f_pop);
            dr_v  <= issue;
            end_q <= {end_q[NGR:0], issue && job_end};
            wait_q <= (GAP+1)'({wait_q, issue && job_end && GAP != 0});
            if (issue) begin
                word <= row_end ? '0 : word + 1'b1;
                if (row_end) row <= job_end ? '0 : row + 1'b1;
            end
        end
    always_ff @(posedge clk) begin
        if (issue) begin
            dr_bank <= jr.bank;
            dr_row  <= row;
            dr_addr <= XA_W'(ACC0) + XA_W'(word);
        end
        end_bank <= {end_bank[NGR:0], jr.bank};
    end
    assign done = {end_q[NGR+1] & end_bank[NGR+1], end_q[NGR+1] & ~end_bank[NGR+1]};    // after the RAM's last read

    // -------------------------------------------------- valid bits of the pipeline
    localparam int ND = 10;                     // division stages, one quotient bit each
    logic             rv, rf;                   // dr_data is here; it is the first word of a row
    logic [5:0]       rn;
    logic [AW_W-1:0]  dr_data;
    always_ff @(posedge clk) begin
        if (da_v) dr_data <= da;
        rf <= rn == '0;
    end
    logic [ND+2:1]    v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rv <= 1'b0;
            rn <= '0;
            v  <= '0;
        end else begin
            rv <= da_v;
            if (da_v) rn <= rn == 6'(VB - 1) ? '0 : rn + 1'b1;
            v  <= {v[ND+1:1], rv};
        end

    // ------------------------------------- 1: magnitudes; 2: leading one to the top
    localparam int M_W = ACC_W - 1;
    function automatic logic [69:0] norm(input logic [63:0] a);     // {zeros above the leading one, a without them}
        logic [63:0] t;
        logic [5:0]  n;
        t = a;
        for (int k = 5; k >= 0; k--) begin
            n[k] = 1'b1;
            for (int i = 0; i < (1 << k); i++) if (t[63 - i]) n[k] = 1'b0;
            if (n[k]) t = t << (1 << k);
        end
        norm = {n, t};
    endfunction
    logic [NG-1:0]            s1, s2, z2;
    logic [NG-1:0][M_W-1:0]   a1, a2;
    logic [DEN_W-1:0]         b1, b2;
    logic [NG-1:0][5:0]       la2;
    logic [5:0]               lb2;
    always_ff @(posedge clk) begin
        for (int g = 0; g < NG; g++) begin
            s1[g] <= dr_data[g*ACC_W + ACC_W-1];
            a1[g] <= (dr_data[g*ACC_W +: M_W] ^ {M_W{dr_data[g*ACC_W + ACC_W-1]}}) + M_W'(dr_data[g*ACC_W + ACC_W-1]);
            {la2[g], a2[g]} <= (6+M_W)'(norm({a1[g], (64-M_W)'(0)}) >> (64-M_W));
            z2[g] <= a1[g] == '0 || b1 == '0;                       // no token at all: 0
        end
        s2 <= s1;
        if (rv && rf) b1 <= dr_data[AW_W-1 -: DEN_W];             // stays for the other 47 words
        {lb2, b2} <= (6+DEN_W)'(norm({b1, (64-DEN_W)'(0)}) >> (64-DEN_W));
    end

    // ----------------------------------------------------- 3..12: ten quotient bits
    // r < 2 b. Each step takes b off if it fits and brings down one more bit of a. The
    // quotient bits fill the places that a leaves.
    localparam int T_W = M_W - DEN_W;           // bits of a below the first remainder
    localparam int E_W = 8;
    typedef struct packed {
        logic [DEN_W:0]     r;
        logic [T_W-1:0]     t;                  // rest of a, quotient bits so far
        logic [E_W-1:0]     e;                  // BF16 exponent if the integer bit is one
        logic               s, z;
    } div_t;
    div_t [ND:0][NG-1:0]     x;
    logic [ND:0][DEN_W-1:0]  b;
    always_comb begin
        b[0] = b2;
        for (int g = 0; g < NG; g++) begin
            x[0][g].r = {1'b0, a2[g][M_W-1 -: DEN_W]};
            x[0][g].t = a2[g][T_W-1:0];
            x[0][g].e = E_W'(135) - E_W'(la2[g]) + E_W'(lb2);
            x[0][g].s = s2[g];
            x[0][g].z = z2[g];
        end
    end
    function automatic div_t step(input div_t i, input logic [DEN_W-1:0] bb);
        logic [DEN_W+1:0] df;
        df     = {1'b0, i.r} - {2'b0, bb};
        step   = i;
        step.r = {df[DEN_W+1] ? i.r[DEN_W-1:0] : df[DEN_W-1:0], i.t[T_W-1]};
        step.t = {i.t[T_W-2:0], ~df[DEN_W+1]};
    endfunction
    for (genvar k = 0; k < ND; k++) begin : g_div
        always_ff @(posedge clk) begin
            b[k+1] <= b[k];
            for (int g = 0; g < NG; g++) x[k+1][g] <= step(x[k][g], b[k]);
        end
    end

    // --------------------------------------------------------- 13: round and pack
    logic [NG-1:0][15:0] res;
    logic                res_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) res_v <= 1'b0;
        else        res_v <= v[ND+2];
    always_ff @(posedge clk)
        for (int g = 0; g < NG; g++) begin
            automatic div_t           y  = x[ND][g];
            automatic logic [ND-1:0]  q  = y.t[ND-1:0];
            automatic logic           hi = q[ND-1];                 // quotient >= 1
            automatic logic [6:0]     m  = hi ? q[ND-2 -: 7] : q[ND-3 -: 7];
            automatic logic           rb = hi ? q[1] : q[0];
            automatic logic           st = |y.r || |y.t[T_W-1:ND] || (hi && q[0]);
            // the carry of the rounding runs into the exponent as it should
            res[g] <= y.z ? '0 : {y.s, {y.e - E_W'(!hi), m} + 15'(rb && (st || m[0]))};
        end

    // ------------------------------------------------------------- result FIFO
    logic                 f_v, f_r;
    logic [NG*16-1:0]     f_d;
    logic [R_W-1:0]       w_row;
    logic [5:0]           w_word;
    logic                 w_last;
    attn_fifo #(.DW(NG*16), .LG(F_LG)) u_fifo (
        .clk, .rst_n, .w_valid(res_v), .w_data(res), .m_we, .m_waddr, .m_wdata, .m_re, .m_raddr, .m_rdata,
        .o_valid(f_v), .o_ready(f_r), .o_data(f_d));
    assign f_r    = !o_valid || o_ready;
    assign f_pop  = f_v && f_r;
    assign w_last = w_word == 6'(VB - 1) && TOK_W'(w_row) == jo.tok - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            o_valid <= 1'b0;
            w_row   <= '0;
            w_word  <= '0;
            j_op    <= '0;
        end else begin
            if (f_r) o_valid <= f_v;
            if (f_pop) begin
                w_word <= w_word == 6'(VB - 1) ? '0 : w_word + 1'b1;
                if (w_word == 6'(VB - 1)) w_row <= w_last ? '0 : w_row + 1'b1;
                j_op <= j_op + 3'(w_last);
            end
        end
    always_ff @(posedge clk)
        if (f_pop) begin
            o_data <= f_d;
            o_tag  <= jo.tag;
            o_row  <= w_row;
            o_word <= w_word;
            o_last <= w_last;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_jobs: assert property (@(posedge clk) disable iff (!rst_n) j_valid |-> j_wp - j_op < 3'd4);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
