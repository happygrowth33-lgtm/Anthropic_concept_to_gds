// eng_fadd: sum of two FP32 numbers, to the nearest, ties to even.
//
// Exponent field 0 is zero and always +0, field 255 does not occur. A sum below 2**-126 becomes +0
// (such a sum is exact, so there is nothing to round), one that is too large the largest number.
// Three registers; the result comes in the fourth cycle, before its clock edge.
`default_nettype none
module eng_fadd (
    input  wire         clk,
    input  wire  [31:0] a,
    input  wire  [31:0] b,
    output logic [31:0] y
);
    // the larger magnitude first
    logic        swap, s1, sub1;
    logic [31:0] p, q;
    logic [7:0]  dab, dba, e1, d1;
    logic [23:0] p1, q1;
    assign swap = a[30:0] < b[30:0];
    assign p    = swap ? b : a;
    assign q    = swap ? a : b;
    assign dab  = a[30:23] - b[30:23];
    assign dba  = b[30:23] - a[30:23];
    always_ff @(posedge clk) begin
        s1   <= p[31];
        sub1 <= p[31] ^ q[31];
        e1   <= p[30:23];
        d1   <= swap ? dba : dab;
        p1   <= {p[30:23] != '0, p[22:0]};
        q1   <= {q[30:23] != '0, q[22:0]};
    end
    // the other one under it: two bits more, and whether anything is left below them
    logic        s2, sub2;
    logic [7:0]  e2;
    logic [23:0] p2;
    logic [26:0] q2;
    logic [51:0] wide;
    assign wide = {q1, 28'd0} >> d1[4:0];
    always_ff @(posedge clk) begin
        s2   <= s1;
        sub2 <= sub1;
        e2   <= e1;
        p2   <= p1;
        q2   <= d1[7:5] != '0 ? {26'd0, q1 != '0} : {wide[51:26], wide[25:0] != '0};
    end
    // sum; its leading one goes to the top in five steps, the two long ones here, the short ones in the next cycle
    logic             s3;
    logic [7:0]       e3;
    logic [4:3]       z3;
    logic [27:0]      sum, m3;
    logic [5:0][27:0] sh;
    logic [4:0]       z;
    assign sum   = sub2 ? {1'b0, p2, 3'd0} - {1'b0, q2} : {1'b0, p2, 3'd0} + {1'b0, q2};
    assign sh[5] = sum;
    always_ff @(posedge clk) begin
        s3 <= s2;
        e3 <= e2;
        z3 <= z[4:3];
        m3 <= sh[3];
    end
    for (genvar k = 4; k >= 0; k--) begin : skip
        logic [27:0] m;
        assign m     = k == 2 ? m3 : sh[k+1];
        assign z[k]  = m[27 -: (1 << k)] == '0;
        assign sh[k] = z[k] ? m << (1 << k) : m;
    end
    // round; the exponent if the fraction has a carry is ready by then
    logic        up;
    logic [9:0]  e, e_up, ey;                   // two's complement
    logic [23:0] r;                             // fraction with room for the carry
    assign up   = sh[0][3] && (sh[0][4] || sh[0][2:0] != '0);
    assign e    = 10'(e3) + 10'd1 - 10'({z3, z[2:0]});
    assign e_up = 10'(e3) + 10'd2 - 10'({z3, z[2:0]});
    assign r    = {1'b0, sh[0][26:4]} + 24'(up);
    assign ey   = r[23] ? e_up : e;
    always_comb
        if (!sh[0][27] || e[9] || e == '0)       y = '0;
        else if (ey >= 10'd255)                  y = {s3, 8'hFE, 23'h7FFFFF};
        else                                     y = {s3, ey[7:0], r[22:0]};
endmodule
`default_nettype wire
