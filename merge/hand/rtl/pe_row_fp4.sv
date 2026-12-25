// pe_row_fp4: one token's share of a lane, 128 FP4 x FP4 MACs.
//
// Weights and activations are E2M1 numbers in blocks of 16 along the input,
// each block with one E4M3 scale (72 bytes per 128 numbers, the routed experts
// of MiniMax M4). Twice an E2M1 number is an integer of at most 12, so a block's
// dot product is a small integer; it is then multiplied by the two scales and
// added to a fixed-point accumulator wide enough to hold every bit. The result
// is exact: it does not depend on the order or the grouping of the blocks.
//
//   y = acc * 2**-20      acc = sum over blocks of (sum 2w*2x) * Sw * Sx * 2**18
//
// Rows stand in a column, and every wire between them ends at the next one. Weights go down, one
// row per cycle; results climb from row to row to the top, one row per cycle as well. Row t
// finishes t cycles after row 0 and its result needs t more to get there, so there is one result
// every other cycle: it climbs in two halves, on half the wires. Results never meet when an
// output group lasts at least twice as many cycles as it has tokens, and there must be a cycle
// without weights between two groups. Activations run through to the same row of the next lane.
`default_nettype none
module pe_row_fp4 #(
    parameter int NOUT  = 8,
    parameter int NIN   = 16,
    parameter int ACC_W = 58,                   // 1,035 blocks, 16,576 inputs, without overflow
    parameter int TOK_W = 7
) (
    input  wire                         clk,
    input  wire                         rst_n,
    // from the previous row
    input  wire                         v_i,
    input  wire                         first_i,
    input  wire                         last_i,
    input  wire  [TOK_W-1:0]            tok_i,  // rows still wanted, this one included
    input  wire  [NOUT*NIN*4-1:0]       w_i,
    input  wire  [NOUT*8-1:0]           sw_i,
    // to the next row
    output logic                        v_o,
    output logic                        first_o,
    output logic                        last_o,
    output logic [TOK_W-1:0]            tok_o,
    output logic [NOUT*NIN*4-1:0]       w_o,
    output logic [NOUT*8-1:0]           sw_o,
    // this row's activations, together with w_i
    input  wire  [NIN*4-1:0]            x_i,
    input  wire  [7:0]                  sx_i,
    output logic [NIN*4-1:0]            x_o,
    output logic [7:0]                  sx_o,
    // result of a row further down, and one cycle later that or the own one: two cycles for each,
    // the lower outputs first
    input  wire                           yv_i,
    input  wire  [NOUT/2-1:0][ACC_W-1:0]  y_i,
    output logic                          y_v,
    output logic [NOUT/2-1:0][ACC_W-1:0]  y
);
    assign {x_o, sx_o} = {x_i, sx_i};

    logic               act;
    logic [NIN*4-1:0]   x_q;
    logic [7:0]         sx_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            act <= 1'b0;
            v_o <= 1'b0;
        end else begin
            act <= v_i;
            v_o <= v_i && tok_i > TOK_W'(1);    // rows without a token stay quiet
        end
    always_ff @(posedge clk)
        if (v_i) begin
            first_o <= first_i;
            last_o  <= last_i;
            tok_o   <= tok_i - 1'b1;
            w_o     <= w_i;
            sw_o    <= sw_i;
            x_q     <= x_i;
            sx_q    <= sx_i;
        end

    // E2M1 {sign, exponent, mantissa}: twice the magnitude is 0 1 2 3 4 6 8 12
    function automatic logic [3:0] mag(input logic [2:0] c);
        unique case (c)
            3'd0: mag = 4'd0;
            3'd1: mag = 4'd1;
            3'd2: mag = 4'd2;
            3'd3: mag = 4'd3;
            3'd4: mag = 4'd4;
            3'd5: mag = 4'd6;
            3'd6: mag = 4'd8;
            3'd7: mag = 4'd12;
        endcase
    endfunction
    // E4M3 scale, sign ignored: value = sig * 2**(ex - 9)
    function automatic logic [3:0] sig(input logic [6:0] c);
        sig = {c[6:3] != 0, c[2:0]};
    endfunction
    function automatic logic [3:0] ex(input logic [6:0] c);
        ex = c[6:3] == 0 ? 4'd0 : c[6:3] - 4'd1;
    endfunction

    // Cycle 1: 16 products per output, added in fours; scale product.
    // Cycle 2: rest of the sum. Cycle 3: times the scales. Cycle 4: shift. Cycle 5: accumulate.
    localparam int NQ = NIN / 4;
    logic [NOUT-1:0][NQ-1:0][10:0] a_s, p_s;    // |sum of 4| <= 576
    logic [NOUT-1:0][7:0]          a_m, p_m, q_m;
    logic [NOUT-1:0][4:0]          a_e, p_e, q_e, r_e;
    logic [NOUT-1:0][12:0]         a_t, q_t;    // |sum of 16| <= 2304
    logic [NOUT-1:0][20:0]         r_p;
    logic [NOUT-1:0][48:0]         s_p;
    logic [NOUT-1:0][ACC_W-1:0]    acc;
    always_comb
        for (int o = 0; o < NOUT; o++) begin
            for (int q = 0; q < NQ; q++) begin
                automatic logic signed [10:0] s = '0;
                for (int i = q*4; i < q*4+4; i++) begin
                    automatic logic [3:0]        wc = w_o[(o*NIN+i)*4 +: 4];
                    automatic logic [3:0]        xc = x_q[i*4 +: 4];
                    automatic logic [7:0]        m  = mag(wc[2:0]) * mag(xc[2:0]);
                    automatic logic signed [8:0] t  = (wc[3] ^ xc[3]) ? -$signed({1'b0, m}) : $signed({1'b0, m});
                    s += 11'(t);
                end
                a_s[o][q] = s;
            end
            a_m[o] = sig(sw_o[o*8 +: 7]) * sig(sx_q[6:0]);
            a_e[o] = 5'(ex(sw_o[o*8 +: 7])) + 5'(ex(sx_q[6:0]));
        end
    always_comb
        for (int o = 0; o < NOUT; o++) begin
            automatic logic signed [12:0] s = '0;
            for (int q = 0; q < NQ; q++) s += 13'($signed(p_s[o][q]));
            a_t[o] = s;
        end

    logic [5:1] v;
    logic [4:1] f, l;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[4] && l[4], v[3:1], act};
    always_ff @(posedge clk) begin
        if (act) begin
            f[1] <= first_o;
            l[1] <= last_o;
            p_s  <= a_s;
            p_m  <= a_m;
            p_e  <= a_e;
        end
        if (v[1]) begin
            f[2] <= f[1];
            l[2] <= l[1];
            q_t  <= a_t;
            q_m  <= p_m;
            q_e  <= p_e;
        end
        if (v[2]) begin
            f[3] <= f[2];
            l[3] <= l[2];
            r_e  <= q_e;
            for (int o = 0; o < NOUT; o++) r_p[o] <= 21'($signed(q_t[o]) * $signed({1'b0, q_m[o]}));
        end
        if (v[3]) begin
            f[4] <= f[3];
            l[4] <= l[3];
            for (int o = 0; o < NOUT; o++) s_p[o] <= 49'($signed(r_p[o])) << r_e[o];
        end
        if (v[4])
            for (int o = 0; o < NOUT; o++) acc[o] <= (f[4] ? '0 : acc[o]) + ACC_W'($signed(s_p[o]));
    end

    logic v6;                                   // upper half of the own result
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {y_v, v6} <= '0;
        else        {y_v, v6} <= {v[5] || v6 || yv_i, v[5]};
    always_ff @(posedge clk)
        if (v[5] || v6 || yv_i) y <= v[5] ? acc[NOUT/2-1:0] : v6 ? acc[NOUT-1:NOUT/2] : y_i;
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_alone: assert property (@(posedge clk) disable iff (!rst_n) !((v[5] || v6) && yv_i));
    a_held:  assert property (@(posedge clk) disable iff (!rst_n) !(v[5] && v[4]));     // acc waits for its upper half
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
