// vec_score16: exact sum to FP16, as a 16-bit whole number that sorts like the value.
//
// Nearest FP16 number, ties to even, subnormals included, at most +-65504.
//   code = 0x8000 + |x| for x >= 0,   0x7fff - |x| for x < 0      (|x|: the lower 15 bits of FP16)
// Everything that rounds to zero gets 0x8000. Four cycles, one result per cycle.
`default_nettype none
module vec_score16 #(
    parameter int IW = 58,
    parameter int FR = 20
) (
    input  wire                 clk,
    input  wire  signed [5:0]   exp_i,          // constant: the sum counts times 2**exp_i
    input  wire  [IW-1:0]       a,
    output logic [15:0]         code
);
    localparam int LG = $clog2(IW);
    logic               s1, s2, s3;
    logic [IW-1:0]      m1, m2;
    logic [LG-1:0]      z, z2;
    logic [LG:0][IW-1:0] sh;
    assign sh[LG] = m1;
    for (genvar k = LG-1; k >= 0; k--) begin : skip
        assign z[k]  = sh[k+1][IW-1 -: (1 << k)] == '0;
        assign sh[k] = z[k] ? sh[k+1] << (1 << k) : sh[k+1];
    end

    // Exponent field, and the places by which a subnormal number moves down
    logic signed [9:0]  e, down;
    logic [12:0]        f3;                     // 11 bits, half, everything below
    logic [12:0]        f;
    logic [4:0]         e3;
    logic               big3;
    assign e    = 10'(IW - 1 - FR + 15) + 10'(exp_i) - 10'(z2);
    assign down = 10'sd1 - e;
    assign f    = {m2[IW-1 -: 12], m2[IW-13:0] != '0};
    always_ff @(posedge clk) begin
        s1   <= a[IW-1];
        m1   <= a[IW-1] ? -a : a;
        s2   <= s1;
        m2   <= sh[0];
        z2   <= z;
        s3   <= s2;
        big3 <= m2[IW-1] && e > 10'sd30;
        e3   <= down > 10'sd0 || !m2[IW-1] ? 5'd0 : e[4:0];
        f3   <= down <= 10'sd0 ? f : down > 10'sd12 ? {12'd0, f != '0} : moved(f, down[3:0]);
    end
    function automatic logic [12:0] moved(input logic [12:0] v, input logic [3:0] n);
        logic [24:0] w;
        w = {v, 12'd0} >> n;
        return {w[24:13], w[12:0] != '0};
    endfunction

    logic [15:0] r;                             // FP16 without sign; a carry runs into the exponent
    assign r = {1'b0, e3, f3[11:2]} + 16'(f3[1] && (f3[2] || f3[0]));
    always_ff @(posedge clk)
        if (big3 || r >= 16'h7c00) code <= s3 ? 16'h7fff - 16'h7bff : 16'h8000 + 16'h7bff;
        else                       code <= s3 && r != '0 ? 16'h7fff - r : 16'h8000 + r;
endmodule
`default_nettype wire
