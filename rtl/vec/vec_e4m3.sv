// vec_e4m3: rounding to E4M3, nearest, ties to even, subnormals included.
//
// Beyond the largest number the result is +-448; the NaN codes never appear. What rounds to
// zero becomes +0. Two cycles, one result per cycle.
`default_nettype none
module vec_e4m3 #(
    parameter int MW = 10
) (
    input  wire                 clk,
    input  wire                 s,
    input  wire  [9:0]          e,              // |x| = m/2**(MW-1) * 2**e, e in two's complement
    input  wire  [MW-1:0]       m,              // top bit set, or all zero; lowest bit may stand for all below
    output logic [7:0]          y
);
    localparam logic signed [9:0] E_MIN = -10'sd6;   // of the normal numbers
    logic               s1, big1;
    logic [3:0]         e1;                     // exponent field
    logic [MW+3:0]      f1;                     // hidden bit, 3 bits of fraction, and what is rounded away
    logic [9:0]         down;                   // places below the smallest normal number
    assign down = 10'(E_MIN - $signed(e));
    always_ff @(posedge clk) begin
        s1   <= s;
        big1 <= $signed(e) > 10'sd8 && m[MW-1];
        e1   <= $signed(e) >= E_MIN && m[MW-1] ? 4'(e + 10'd7) : 4'd0;
        f1   <= $signed(e) >= E_MIN ? {m, 4'd0} : down > 10'd4 ? '0 : {m, 4'd0} >> down[2:0];
    end
    logic       up;
    logic [7:0] c;                              // a carry runs into the exponent, as it should
    assign up = f1[MW-1] && (f1[MW] || f1[MW-2:0] != '0);
    assign c  = {1'b0, e1, f1[MW+2 -: 3]} + 8'(up);
    always_ff @(posedge clk)
        y <= big1 || c >= 8'h7f ? {s1, 7'h7e} : {s1 && c != '0, c[6:0]};
endmodule
`default_nettype wire
