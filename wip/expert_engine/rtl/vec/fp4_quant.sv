// fp4_quant: 16 numbers to one block of FP4, E2M1 codes with a common E4M3 scale.
//
//   scale = E4M3 number nearest to max|p| / 6, halfway cases up; at least 2**-9, at most 448
//   code  = E2M1 number nearest to p / scale, halfway cases to the even code
//
// Neither step divides. The borders between scales are max|p| = 6 x (midpoint of two E4M3
// numbers), multiples of 1/64 of the power of two below, so seven leading bits of the maximum
// decide. The borders between codes are scale x {1 3 5 7 10 14 20}/4.
// Six cycles, one block per cycle.
`default_nettype none
module fp4_quant #(
    parameter int N = 16                        // a power of two, 8 or more
) (
    input  wire                 clk,
    input  wire  [N-1:0]        s,
    input  wire  [N-1:0][9:0]   e,              // |p| = m/2**15 * 2**e, e in two's complement
    input  wire  [N-1:0][15:0]  m,              // top bit set, or all zero
    output logic [4*N+7:0]      q               // {scale, codes}
);
    // Below 2**-11 every code is zero whatever the scale, from 2**12 on every code is the
    // largest; 23 exponents remain. Bits that no comparison can see become one sticky bit.
    typedef logic [N-1:0][9:0] sig_t;
    function automatic logic [10:0] larger(input logic [10:0] a, b);
        return a > b ? a : b;
    endfunction
    logic [4:1][N-1:0]  sg;
    logic [N-1:0][4:0]  x1, x2, x3, x4;
    sig_t               t1, t2, t3, t4;
    always_ff @(posedge clk) begin
        for (int i = 0; i < N; i++)
            if (!m[i][15] || $signed(e[i]) < -10'sd11) begin
                x1[i] <= '0;
                t1[i] <= '0;
            end else if ($signed(e[i]) > 10'sd11) begin
                x1[i] <= 5'd23;
                t1[i] <= '1;
            end else begin
                x1[i] <= 5'(e[i] + 10'd12);
                t1[i] <= {m[i][15:7], m[i][6:0] != '0};
            end
        sg <= {sg[3:1], s};
        {x4, x3, x2} <= {x3, x2, x1};
        {t4, t3, t2} <= {t3, t2, t1};
    end

    // largest magnitude, two rounds of comparisons per cycle
    logic [N-1:0][10:0]     p1;
    logic [N/4-1:0][10:0]   p2;
    logic [10:0]            big;
    for (genvar i = 0; i < N; i++) begin : mag
        assign p1[i] = {x1[i], t1[i][8:3]};
    end
    always_ff @(posedge clk) begin
        automatic logic [N/4-1:0][10:0] a = p2;
        for (int i = 0; i < N/4; i++) p2[i] <= larger(larger(p1[4*i], p1[4*i+1]), larger(p1[4*i+2], p1[4*i+3]));
        for (int k = N/8; k > 0; k /= 2)
            for (int i = 0; i < k; i++) a[i] = larger(a[i], a[i+k]);
        big <= a[0];
    end

    // scale; its exponent leaves here ready for the distances below, straight from flip-flops,
    // because it goes to every number of the block
    logic [6:0] f, code, code4, code5;
    logic [4:0] x, dist4;
    logic [3:0] sig4;
    assign x = big[10:6];
    assign f = {1'b1, big[5:0]};
    always_comb begin
        automatic logic [7:0] c;
        if      (x < 5'd6)  c = 8'd1;
        else if (x == 5'd6) c = 8'd1 + 8'(f >= 7'd72) + 8'(f >= 7'd120);
        else if (x == 5'd7) c = 8'd3 + 8'(f >= 7'd84) + 8'(f >= 7'd108);
        else if (x == 5'd8) c = 8'd5 + 8'(f >= 7'd66) + 8'(f >= 7'd78) + 8'(f >= 7'd90)
                                     + 8'(f >= 7'd102) + 8'(f >= 7'd114) + 8'(f >= 7'd126);
        else                c = {x - 5'd8, 3'd3} + 8'(f >= 7'd69) + 8'(f >= 7'd75) + 8'(f >= 7'd81) + 8'(f >= 7'd87)
                                     + 8'(f >= 7'd93) + 8'(f >= 7'd102) + 8'(f >= 7'd114) + 8'(f >= 7'd126);
        code = c > 8'd126 ? 7'd126 : c[6:0];
    end
    always_ff @(posedge clk) begin
        code4 <= code;
        code5 <= code4;
        sig4  <= {code[6:3] != '0, code[2:0]};
        dist4 <= code[6:3] == '0 ? 5'd9 : 5'(code[6:3]) + 5'd8;
    end

    // numbers and borders in quarters of the scale's last place
    logic [7:1][8:0]    b5;
    sig_t               a5;
    logic [N-1:0]       s5;
    always_ff @(posedge clk) begin
        b5[1] <= 9'(sig4);
        b5[2] <= 9'(sig4) * 9'd3;
        b5[3] <= 9'(sig4) * 9'd5;
        b5[4] <= 9'(sig4) * 9'd7;
        b5[5] <= 9'(sig4) * 9'd10;
        b5[6] <= 9'(sig4) * 9'd14;
        b5[7] <= 9'(sig4) * 9'd20;
        s5    <= sg[4];
        for (int i = 0; i < N; i++) begin
            automatic logic [4:0]  d = dist4 - x4[i];
            automatic logic [18:0] r = {t4[i], 9'd0} >> (d > 5'd9 ? 4'd9 : d[3:0]);
            a5[i] <= d > 5'd9 ? {9'd0, t4[i] != '0} : {r[18:10], r[9:0] != '0};
        end
    end

    always_ff @(posedge clk) begin
        q[4*N +: 8] <= {1'b0, code5};
        for (int i = 0; i < N; i++) begin
            automatic logic [7:1] g;
            automatic logic [2:0] c;
            for (int k = 1; k < 8; k++) g[k] = a5[i] >= {b5[k], k % 2 == 1};   // odd codes lose a tie
            c = {g[4], g[4] ? g[6] : g[2], g[4] ? (g[6] ? g[7] : g[5]) : (g[2] ? g[3] : g[1])};
            q[4*i +: 4] <= {s5[i] && c != '0, c};
        end
    end

    if (N < 8 || N != 1 << $clog2(N)) begin : g_size
        $error("size not supported");
    end
endmodule
`default_nettype wire
