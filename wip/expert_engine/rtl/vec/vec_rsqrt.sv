// vec_rsqrt: 1/sqrt(a) = r * 2**(-14-h) of a whole number, to 2**-12.9 of its value; r = 0 for a = 0.
//
// Fifteen bits below the leading one are used, the rest is cut. Three cycles, one result per cycle.
`default_nettype none
module vec_rsqrt #(
    parameter int W = 38
) (
    input  wire                         clk,
    input  wire  [W-1:0]                a,
    output logic [13:0]                 r,
    output logic [$clog2(W)-1:0]        h
);
    localparam int LG = $clog2(W);
    logic [LG:0][W-1:0] sh;
    logic [LG-1:0]      z, pos, h2;
    logic [W-1:0]       n1;
    logic               odd1;
    logic [13:0]        base, base2;
    logic [7:0]         slope, slope2;
    logic [9:0]         o2;
    logic               some2;
    assign sh[LG] = a;
    for (genvar k = LG-1; k >= 0; k--) begin : skip
        assign z[k]  = sh[k+1][W-1 -: (1 << k)] == '0;
        assign sh[k] = z[k] ? sh[k+1] << (1 << k) : sh[k+1];
    end
    logic [LG-1:0]      p1;
    assign pos = LG'(W-1) - z;
    vec_tab_rsqrt u_tab (.i({odd1, n1[W-2 -: 5]}), .base, .slope);
    always_ff @(posedge clk) begin
        n1     <= sh[0];
        odd1   <= pos[0];
        p1     <= pos;
        base2  <= base;
        slope2 <= slope;
        o2     <= n1[W-7 -: 10];
        some2  <= n1[W-1];
        h2     <= p1 >> 1;
        h      <= h2;
        r      <= some2 ? 14'(({base2, 10'h200} - 24'(slope2) * 24'(o2)) >> 10) : '0;
    end
endmodule
`default_nettype wire
