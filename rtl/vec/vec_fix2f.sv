// vec_fix2f: exact fixed-point sum to a short float, rounded to nearest, ties to even.
//
// y = {sign, exponent, fraction}: exponent with bias 127, 0 only for the number zero;
// MW = 8 makes it BF16. The exponent cannot leave its range with sums of 64 bits.
// Two cycles, one result per cycle.
//
// The magnitude of a negative sum is ~a + 1. That one is not added to the long number: ones
// follow from below when it is shifted, and the rounding takes "all ones" for what it is.
`default_nettype none
module vec_fix2f #(
    parameter int IW = 58,                      // bits of the sum, two's complement
    parameter int FR = 20,                      // of these after the binary point
    parameter int MW = 8                        // significand of the result, hidden one included
) (
    input  wire                 clk,
    input  wire  signed [5:0]   exp_i,          // constant: the sum counts times 2**exp_i
    input  wire  [IW-1:0]       a,
    output logic [MW+7:0]       y
);
    localparam int W  = IW - 1;
    localparam int LG = $clog2(W);
    logic               s, s1;
    logic [LG:0][W-1:0] sh;                     // leading one to the top: skip 32, 16, 8 ... zeros
    logic [LG-1:0]      z, z1;
    logic [W-1:0]       m1;
    assign s      = a[IW-1];
    assign sh[LG] = a[W-1:0] ^ {W{s}};
    for (genvar k = LG-1; k >= 0; k--) begin : skip
        assign z[k]  = sh[k+1][W-1 -: (1 << k)] == '0;
        assign sh[k] = z[k] ? {sh[k+1][W-1-(1<<k):0], {(1<<k){s}}} : sh[k+1];
    end
    always_ff @(posedge clk) begin
        s1 <= s;
        m1 <= sh[0];
        z1 <= z;
    end

    logic       odd, half, up;
    logic [7:0] e;
    assign odd  = m1[W-MW];
    assign half = m1[W-MW-1];
    always_comb
        if (!s1)                      up = half && (odd || m1[W-MW-2:0] != '0);
        else if (m1[W-MW-2:0] == '1)  up = half || odd;     // plus one: next number, or a tie
        else                          up = half;
    assign e = 8'(127 + W - 1 - FR) + 8'(exp_i) - 8'(z1);
    // A carry out of the fraction runs into the exponent, which is what it should do.
    always_ff @(posedge clk)
        y <= m1[W-1] ? {s1, {e, m1[W-2 -: MW-1]} + (MW+7)'(up)} : '0;
endmodule
`default_nettype wire
