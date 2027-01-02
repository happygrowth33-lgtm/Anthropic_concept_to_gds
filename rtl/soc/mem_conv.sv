// mem_conv: 256 numbers of 4 bits times their scales, as E4M3 (soc.md, 6.3). No registers.
//
// A code is {sign, magnitude}: 0, 0.5, 1, 1.5, 2, 3, 4, 6. There are only seven products for each scale, so every scale makes its seven once and the
// numbers under it choose: 16 tables of seven instead of 256 multipliers. conv 1: a scale of E4M3 for 16 numbers (bit 7 is not looked at, 0x7F = 480);
// conv 2: a factor 2^(e - 127) for 32 numbers, so two neighbours of the 16 tables get the same one.
// Rounded to nearest even, largest number 448; what is zero or gets zero is +0.
`default_nettype none
module mem_conv (
    input  wire              two,               // conv 2
    input  wire  [127:0]     s,                 // conv 1: 16 scales, conv 2: 8 in the low half
    input  wire  [1023:0]    c,                 // 256 codes, number 0 lowest
    output logic [2047:0]    d
);
    // magnitude of a code = {1 or 3} x 2^(sh - 1)
    function automatic logic [6:0] product(input logic [3:0] m, input logic signed [5:0] e, input logic three, input logic [1:0] sh);
        /* verilator no_inline_task */
        // m / 8 x 2^(e - 7) x {1, 3} x 2^(sh - 1)
        logic [5:0]        p, n;
        logic signed [6:0] r;                   // exponent field of the result, as if it had no limits
        logic [2:0]        lz;
        logic              up;
        logic [6:0]        q;
        p  = three ? {2'b0, m} + {1'b0, m, 1'b0} : {2'b0, m};
        lz = p[5] ? 3'd0 : p[4] ? 3'd1 : p[3] ? 3'd2 : p[2] ? 3'd3 : p[1] ? 3'd4 : 3'd5;
        n  = p << lz;                           // 1.xxxxx
        r  = 7'(e) + 7'(signed'({1'b0, sh})) + 7'sd1 - 7'(signed'({1'b0, lz}));      // e + (sh - 1) + (place of the leading one, 5 - lz) - 3
        case (r)                                // below 1: no leading one any more, steps of 2^-9
            7'sd0:   begin q = {4'd0, n[5:3]};  up = n[2] && (n[3] || n[1:0] != '0); end
            -7'sd1:  begin q = {5'd0, n[5:4]};  up = n[3] && (n[4] || n[2:0] != '0); end
            -7'sd2:  begin q = {6'd0, n[5]};    up = n[4] && (n[5] || n[3:0] != '0); end
            -7'sd3:  begin q = 7'd0;            up = n[5] && n[4:0] != '0; end
            default: begin q = {r[3:0], n[4:2]}; up = n[1] && (n[2] || n[0]); end
        endcase
        if (r < -7'sd3 || p == '0) return 7'd0;
        if (r > 7'sd15)            return 7'h7E;
        q = q + 7'(up);
        return q == 7'h7F || (r == 7'sd15 && q[6:3] != 4'hF) ? 7'h7E : q;
    endfunction

    for (genvar i = 0; i < 16; i++) begin : g_s
        logic [3:0]        m;
        logic signed [5:0] e;                   // conv 2: e - 120, held where the products are all zero or all 448
        wire  [7:0]        s1 = s[8*i +: 8], s2 = s[8*(i/2) +: 8];
        always_comb
            if (two) begin
                m = 4'd8;
                e = s2 < 8'd113 ? -6'sd7 : s2 > 8'd137 ? 6'sd17 : 6'(s2 - 8'd120);
            end else begin
                m = {s1[6:3] != '0, s1[2:0]};
                e = s1[6:3] == '0 ? 6'sd1 : 6'(signed'({1'b0, s1[6:3]}));
            end
        logic [7:0][6:0]   t;
        always_comb begin
            t[0] = '0;
            t[1] = product(m, e, 1'b0, 2'd0);   // 0.5
            t[2] = product(m, e, 1'b0, 2'd1);   // 1
            t[3] = product(m, e, 1'b1, 2'd0);   // 1.5
            t[4] = product(m, e, 1'b0, 2'd2);   // 2
            t[5] = product(m, e, 1'b1, 2'd1);   // 3
            t[6] = product(m, e, 1'b0, 2'd3);   // 4
            t[7] = product(m, e, 1'b1, 2'd2);   // 6
        end
        for (genvar k = 0; k < 16; k++) begin : g_n
            wire [3:0] a = c[4*(16*i + k) +: 4];
            wire [6:0] v = t[a[2:0]];
            assign d[8*(16*i + k) +: 8] = {a[3] && v != '0, v};
        end
    end
endmodule
`default_nettype wire
