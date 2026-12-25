// vec_silu: y = x * sigmoid(x) in BF16, at most 0.59 units of the last place off.
//
// Results below the smallest normal number are zero. Seven cycles, one result per cycle.
`default_nettype none
module vec_silu (
    input  wire         clk,
    input  wire  [15:0] x,
    output logic [15:0] y
);
    logic         neg;
    logic [7:0]   n;
    logic [12:0]  q;
    logic [4:1][14:0] d;                        // x beside the sigmoid
    vec_sigmoid #(.MW(8)) u_sig (.clk, .x, .neg, .n, .q);
    always_ff @(posedge clk) d <= {d[3:1], x[14:0]};

    // sigmoid(x) as a fixed-point number of at most 1, and the power of two left over
    logic               s5, s6;
    logic [13:0]        w5;
    logic [14:0]        d5;
    logic signed [9:0]  e6;
    logic [21:0]        p6;                     // 1/3 .. 2 with 20 fraction bits
    logic [7:0]         n5;
    always_ff @(posedge clk) begin
        s5 <= neg;
        n5 <= neg ? n : '0;
        w5 <= neg ? 14'(q) : 14'd8192 - (n > 8'd13 ? '0 : 14'(q >> n[3:0]));
        d5 <= d[4];
        s6 <= s5;
        e6 <= 10'(d5[14:7]) - 10'(n5);
        p6 <= d5[14:7] == '0 ? '0 : {1'b1, d5[6:0]} * w5;
    end

    logic [20:0]        a;
    logic signed [9:0]  e;
    logic               up;
    always_comb begin
        a = p6[20] ? p6[20:0] : p6[19] ? {p6[19:0], 1'b0} : {p6[18:0], 2'b00};
        e = p6[20] ? e6 : p6[19] ? e6 - 10'sd1 : e6 - 10'sd2;
        up = a[12] && (a[13] || a[11:0] != '0);
    end
    always_ff @(posedge clk) y <= e > 0 && a[20] ? {s6, {e[7:0], a[19:13]} + 15'(up)} : '0;
endmodule
`default_nettype wire
