// pe_group_fp4: N rows of all lanes, the part of the tile that the layout builds as one block.
//
// In the layout the rows are hard macros of pe_row_fp4. This level adds the clock tree, the short
// wires between the rows and two registers for the reset: it starts at once and ends with the
// clock, and its tree does not leave the group. Groups stand on top of each other, weights go
// down through them and results up.
`default_nettype none
module pe_group_fp4 #(
    parameter int N     = 8,
    parameter int NL    = 4,
    parameter int NOUT  = 8,
    parameter int NIN   = 16,
    parameter int ACC_W = 58,
    parameter int TOK_W = 7
) (
    input  wire                                 clk,
    input  wire                                 rst_n,
    // from the group above, and to the one below
    input  wire  [NL-1:0]                       v_i,
    input  wire  [NL-1:0]                       first_i,
    input  wire  [NL-1:0]                       last_i,
    input  wire  [NL-1:0][TOK_W-1:0]            tok_i,
    input  wire  [NL-1:0][NOUT*NIN*4-1:0]       w_i,
    input  wire  [NL-1:0][NOUT*8-1:0]           sw_i,
    output logic [NL-1:0]                       v_o,
    output logic [NL-1:0]                       first_o,
    output logic [NL-1:0]                       last_o,
    output logic [NL-1:0][TOK_W-1:0]            tok_o,
    output logic [NL-1:0][NOUT*NIN*4-1:0]       w_o,
    output logic [NL-1:0][NOUT*8-1:0]           sw_o,
    // activations of row t for all lanes, t cycles after the weights entered row 0
    input  wire  [N-1:0][NIN*4-1:0]             x_i,
    input  wire  [N-1:0][7:0]                   sx_i,
    // results from the group below, and to the one above
    input  wire  [NL-1:0]                       yv_i,
    input  wire  [NL-1:0][NOUT/2-1:0][ACC_W-1:0] y_i,
    output logic [NL-1:0]                       y_v,
    output logic [NL-1:0][NOUT/2-1:0][ACC_W-1:0] y
);
    logic rst_q, rst_s;                             // rst_s: the reset of the rows
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rst_s, rst_q} <= '0;
        else        {rst_s, rst_q} <= {rst_q, 1'b1};

    logic [N-1:0][NL:0][NIN*4-1:0] x;               // into lane p, from left to right
    logic [N-1:0][NL:0][7:0]       sx;
    for (genvar t = 0; t < N; t++) begin : left
        assign {x[t][0], sx[t][0]} = {x_i[t], sx_i[t]};
    end
    for (genvar p = 0; p < NL; p++) begin : lane
        logic [N:0]                         v, f, l;    // into row t from above
        logic [N:0][TOK_W-1:0]              k;
        logic [N:0][NOUT*NIN*4-1:0]         w;
        logic [N:0][NOUT*8-1:0]             s;
        logic [N:0]                         yv;         // out of row t, upwards
        logic [N:0][NOUT/2-1:0][ACC_W-1:0]  yr;
        assign {v[0], f[0], l[0], k[0], w[0], s[0]} = {v_i[p], first_i[p], last_i[p], tok_i[p], w_i[p], sw_i[p]};
        assign {v_o[p], first_o[p], last_o[p], tok_o[p], w_o[p], sw_o[p]} = {v[N], f[N], l[N], k[N], w[N], s[N]};
        assign {yv[N], yr[N]} = {yv_i[p], y_i[p]};
        assign {y_v[p], y[p]} = {yv[0], yr[0]};
        for (genvar t = 0; t < N; t++) begin : row
            pe_row_fp4 #(.NOUT(NOUT), .NIN(NIN), .ACC_W(ACC_W), .TOK_W(TOK_W)) u_pe (
                .clk, .rst_n(rst_s),
                .v_i(v[t]), .first_i(f[t]), .last_i(l[t]), .tok_i(k[t]), .w_i(w[t]), .sw_i(s[t]),
                .v_o(v[t+1]), .first_o(f[t+1]), .last_o(l[t+1]), .tok_o(k[t+1]), .w_o(w[t+1]), .sw_o(s[t+1]),
                .x_i(x[t][p]), .sx_i(sx[t][p]), .x_o(x[t][p+1]), .sx_o(sx[t][p+1]),
                .yv_i(yv[t+1]), .y_i(yr[t+1]), .y_v(yv[t]), .y(yr[t]));
        end
    end
endmodule
`default_nettype wire
