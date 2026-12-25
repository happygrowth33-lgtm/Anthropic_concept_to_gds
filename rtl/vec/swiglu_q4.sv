// swiglu_q4: from the gate and up sums of an expert to the activations of its down matrix.
//
//   p = SiLU(gate) * up, 16 indices per cycle, then one block of FP4: {scale, 16 codes}
//
// Order inside an output group of the tile: every lane carries four gate sums and the four
// up sums of the same indices, lane p has indices 4p .. 4p+3 (y_data[p][3:0] gate, [7:4] up).
// Both halves of a product come out of the same matrix rows in the same cycle, so nothing is
// stored here, and a group is exactly one block. In flash this only fixes which weight rows
// stand next to each other.
//
// Roundings: gate and up to BF16 (nearest even), SiLU as in vec_silu, the product exact,
// the block as in fp4_quant. cfg_exp_i and cfg_exp_o shift the binary point: weights and
// activations may be stored times a power of two, and the block may be, too. They are settings:
// nothing may be under way when they change, and four cycles pass until the last lane has them.
`default_nettype none
module swiglu_q4 #(
    parameter int SB_W = 21,                    // travels along: tag, group and row of the tile
    parameter int Q_LG = 5                      // words the output can hold back; a group of 32 tokens fits
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,  // sums count times 2**cfg_exp_i
    input  wire  signed [5:0]       cfg_exp_o,  // products are quantised times 2**cfg_exp_o
    // one token and one group per cycle, 20 fraction bits
    input  wire                     y_valid,
    output logic                    y_ready,
    input  wire  [SB_W-1:0]         y_side,
    input  wire  [3:0][7:0][57:0]   y_data,
    // activation word for the RAM of the tile
    output logic                    x_valid,
    input  wire                     x_ready,
    output logic [SB_W-1:0]         x_side,
    output logic [71:0]             x_data
);
    localparam int LAT = 17;                    // from y_valid to a finished block
    logic               take;
    logic [LAT:1]       v;
    assign take = y_valid && y_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[LAT-1:1], take};

    // The constants have many loads: they walk from lane to lane, a copy in each.
    logic [4:0][5:0]    ei;
    logic [4:0][9:0]    eo;                     // for the exponent of a product: two biases off, the shift on
    assign ei[0] = cfg_exp_i;
    assign eo[0] = 10'(cfg_exp_o) - 10'd254;

    logic [15:0]        ps;
    logic [15:0][9:0]   pe;
    logic [15:0][15:0]  pm;
    for (genvar p = 0; p < 4; p++) begin : lane
        swiglu_lane u_lane (.clk, .take, .ei_i(ei[p]), .eo_i(eo[p]), .ei_o(ei[p+1]), .eo_o(eo[p+1]), .y(y_data[p]),
                            .ps(ps[4*p +: 4]), .pe(pe[4*p +: 4]), .pm(pm[4*p +: 4]));
    end

    logic [71:0] x;
    fp4_quant u_q (.clk, .s(ps), .e(pe), .m(pm), .q(x));

    // The side band enters its queue at once and waits there for its word.
    logic side_v;
    vec_queue #(.W(72), .LG(Q_LG)) u_x (.clk, .rst_n, .room(y_ready), .take, .put(v[LAT]), .d(x),
                                        .valid(x_valid), .ready(x_ready), .q(x_data));
    vec_queue #(.W(SB_W), .LG(Q_LG)) u_s (.clk, .rst_n, .room(), .take, .put(take), .d(y_side),
                                          .valid(side_v), .ready(x_valid && x_ready), .q(x_side));
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_side: assert property (@(posedge clk) disable iff (!rst_n) x_valid |-> side_v);
    a_cfg:  assert property (@(posedge clk) disable iff (!rst_n) v != '0 |-> $stable({cfg_exp_i, cfg_exp_o}));
    a_walk: assert property (@(posedge clk) disable iff (!rst_n) take |-> ei == {5{cfg_exp_i}} && eo == {5{10'(cfg_exp_o) - 10'd254}});
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
