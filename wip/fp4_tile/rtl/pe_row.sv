// pe_row: one token's share of a lane, 64 INT8 MACs or 128 INT4-weight MACs.
//
// Weights stream through the rows one per cycle; the row multiplies each block
// of 16 inputs x 4 outputs with its own token's activations and accumulates.
// Nothing is preloaded, so a weight that serves a single token costs one cycle.
// With INT4 weights each byte holds two weights and the row yields 8 outputs.
`default_nettype none
module pe_row #(
    parameter int NOUT  = 4,
    parameter int NIN   = 16,
    parameter int NADD  = 2,                    // products added in the multiplier cycle
    parameter int ACC_W = 28,                   // 4369 blocks, 69,904 inputs, without overflow
    parameter int TOK_W = 7
) (
    input  wire                         clk,
    input  wire                         rst_n,
    // from the previous row
    input  wire                         v_i,
    input  wire                         first_i,
    input  wire                         last_i,
    input  wire                         int4_i,
    input  wire  [TOK_W-1:0]            tok_i,  // rows still wanted, this one included
    input  wire  [NOUT*NIN*8-1:0]       w_i,
    // to the next row
    output logic                        v_o,
    output logic                        first_o,
    output logic                        last_o,
    output logic                        int4_o,
    output logic [TOK_W-1:0]            tok_o,
    output logic [NOUT*NIN*8-1:0]       w_o,
    // this row's activations, together with w_i
    input  wire  [NIN*8-1:0]            x_i,
    // result, valid for one cycle
    output logic                        y_v,
    output logic [NOUT-1:0][ACC_W-1:0]  y_hi,
    output logic [NOUT-1:0][ACC_W-1:0]  y_lo
);
    logic                act;
    logic [NIN*8-1:0]    x_q;
    logic [NOUT*NIN-1:0] neg;                   // sign of each low nibble, INT4 only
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
            int4_o  <= int4_i;
            tok_o   <= tok_i - 1'b1;
            w_o     <= w_i;
            x_q     <= x_i;
            for (int k = 0; k < NOUT*NIN; k++) neg[k] <= int4_i && w_i[k*8+3];
        end

    // w = 16*hi + lo: hi is signed, lo is unsigned for INT8 and signed for INT4.
    // Cycle 1: products, NADD of them added. Cycle 2: the rest. Cycle 3: accumulate.
    localparam int NQ = NIN / NADD, PW = 12 + $clog2(NADD);
    logic [NOUT-1:0][NQ-1:0][PW-1:0] a_hi, a_lo, p_hi, p_lo;
    always_comb
        for (int o = 0; o < NOUT; o++)
            for (int q = 0; q < NQ; q++) begin
                automatic logic signed [PW-1:0] h = '0, l = '0;
                for (int i = q*NADD; i < (q+1)*NADD; i++) begin
                    automatic logic [7:0]         w  = w_o[(o*NIN+i)*8 +: 8];
                    automatic logic signed [7:0]  x  = x_q[i*8 +: 8];
                    automatic logic signed [3:0]  wh = w[7:4];
                    automatic logic signed [4:0]  wl = {neg[o*NIN+i], w[3:0]};
                    automatic logic signed [11:0] ph = wh * x;
                    automatic logic signed [11:0] pl = wl * x;
                    h += PW'(ph);
                    l += PW'(pl);
                end
                a_hi[o][q] = h;
                a_lo[o][q] = l;
            end

    logic [NOUT-1:0][15:0] s_hi, s_lo;
    always_comb
        for (int o = 0; o < NOUT; o++) begin
            automatic logic signed [15:0] h = '0, l = '0;
            for (int q = 0; q < NQ; q++) begin
                h += 16'($signed(p_hi[o][q]));
                l += 16'($signed(p_lo[o][q]));
            end
            s_hi[o] = h;
            s_lo[o] = l;
        end

    logic                  p_v, p_first, p_last, s_v, s_first, s_last;
    logic [NOUT-1:0][15:0] q_hi, q_lo;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            p_v <= 1'b0;
            s_v <= 1'b0;
            y_v <= 1'b0;
        end else begin
            p_v <= act;
            s_v <= p_v;
            y_v <= s_v && s_last;
        end
    always_ff @(posedge clk) begin
        if (act) begin
            p_first <= first_o;
            p_last  <= last_o;
            p_hi    <= a_hi;
            p_lo    <= a_lo;
        end
        if (p_v) begin
            s_first <= p_first;
            s_last  <= p_last;
            q_hi    <= s_hi;
            q_lo    <= s_lo;
        end
        if (s_v)
            for (int o = 0; o < NOUT; o++) begin
                y_hi[o] <= (s_first ? '0 : y_hi[o]) + ACC_W'($signed(q_hi[o]));
                y_lo[o] <= (s_first ? '0 : y_lo[o]) + ACC_W'($signed(q_lo[o]));
            end
    end
endmodule
`default_nettype wire
