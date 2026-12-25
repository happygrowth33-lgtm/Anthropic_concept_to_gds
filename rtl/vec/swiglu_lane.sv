// swiglu_lane: one of the four lanes of swiglu_q4: four gate and four up sums to four products.
//
// A hard macro of the layout, as wide as a lane of the FP4 tile. Everything that comes in goes
// into a register first, everything that leaves comes from one. 14 cycles from take to a product.
`default_nettype none
module swiglu_lane (
    input  wire                clk,
    input  wire                take,
    input  wire  [5:0]         ei_i,            // the two constants, on their way to the next lane
    input  wire  [9:0]         eo_i,
    output logic [5:0]         ei_o,
    output logic [9:0]         eo_o,
    input  wire  [7:0][57:0]   y,               // [3:0] gate, [7:4] up
    output logic [3:0]         ps,              // sign, exponent, magnitude of SiLU(gate) * up
    output logic [3:0][9:0]    pe,
    output logic [3:0][15:0]   pm
);
    logic [7:0][57:0] y1;
    always_ff @(posedge clk) begin
        if (take) y1 <= y;
        ei_o <= ei_i;
        eo_o <= eo_i;
    end
    for (genvar k = 0; k < 4; k++) begin : idx
        logic [15:0]      g, u, a;
        logic [7:1][15:0] ud;                   // up waits for SiLU
        logic [9:0]       ue7, e0, e1;          // exponents: of up, of the product below 2 and from 2 on
        logic [15:0]      m;
        logic             nz;
        vec_fix2f #(.IW(58), .FR(20), .MW(8)) u_g (.clk, .exp_i(ei_o), .a(y1[k]),   .y(g));
        vec_fix2f #(.IW(58), .FR(20), .MW(8)) u_u (.clk, .exp_i(ei_o), .a(y1[k+4]), .y(u));
        vec_silu u_f (.clk, .x(g), .y(a));
        assign nz = a[14:7] != '0 && ud[7][14:7] != '0;
        assign m  = 16'({1'b1, a[6:0]}) * 16'({1'b1, ud[7][6:0]});
        assign e0 = 10'(a[14:7]) + ue7;
        assign e1 = 10'(a[14:7]) + ue7 + 10'd1;
        always_ff @(posedge clk) begin
            ud    <= {ud[6:1], u};
            ue7   <= 10'(ud[6][14:7]) + eo_o;
            ps[k] <= a[15] ^ ud[7][15];
            pm[k] <= !nz ? '0 : m[15] ? m : m << 1;
            pe[k] <= m[15] ? e1 : e0;
        end
    end
endmodule
`default_nettype wire
