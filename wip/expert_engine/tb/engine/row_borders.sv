// pe_row_fp4 with nothing inside but the registers at its borders. For the synthesis of a tile's control alone:
// the row is hardened once and placed ROWS times, its area and speed are known from there.
`default_nettype none
module pe_row_fp4 #(
    parameter int NOUT  = 8,
    parameter int NIN   = 16,
    parameter int ACC_W = 58,
    parameter int TOK_W = 7
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         v_i,
    input  wire                         first_i,
    input  wire                         last_i,
    input  wire  [TOK_W-1:0]            tok_i,
    input  wire  [NOUT*NIN*4-1:0]       w_i,
    input  wire  [NOUT*8-1:0]           sw_i,
    output logic                        v_o,
    output logic                        first_o,
    output logic                        last_o,
    output logic [TOK_W-1:0]            tok_o,
    output logic [NOUT*NIN*4-1:0]       w_o,
    output logic [NOUT*8-1:0]           sw_o,
    input  wire  [NIN*4-1:0]            x_i,
    input  wire  [7:0]                  sx_i,
    output logic                        y_v,
    output logic [NOUT-1:0][ACC_W-1:0]  y
);
    logic [NIN*4+7:0] x;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {v_o, y_v} <= '0;
        else begin
            v_o <= v_i && tok_i > TOK_W'(1);
            y_v <= v_i && last_i;
        end
    always_ff @(posedge clk)
        if (v_i) begin
            {first_o, last_o, w_o, sw_o} <= {first_i, last_i, w_i, sw_i};
            tok_o <= tok_i - 1'b1;
            x     <= {sx_i, x_i};
            for (int k = 0; k < NOUT; k++) y[k] <= ACC_W'({w_i[64*k +: 64], sw_i[8*k +: 8]} ^ x);
        end
endmodule
`default_nettype wire
