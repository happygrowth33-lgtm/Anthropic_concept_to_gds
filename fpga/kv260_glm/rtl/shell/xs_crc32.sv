// CRC-32 of a stream of up to 16 bytes per cycle: the CRC of zlib, Ethernet and PNG (polynomial 0x04C11DB7, lowest bit first, start and
// end inverted), so `zlib.crc32` in Python gives the same number. Check value: "123456789" -> CBF43926.
//
// `keep` marks the bytes that count; they must be next to each other. Two cycles from `en` to `crc`.
// PARTIAL = 0 leaves out the path for beats with fewer than 16 bytes (a page check needs none).
`default_nettype none
module xs_crc32 #(
    parameter integer PARTIAL = 1
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          init,
    input  wire          en,
    input  wire  [127:0] data,
    input  wire  [15:0]  keep,
    output logic [31:0]  crc
);
    function automatic logic [31:0] step16(input logic [31:0] c, input logic [127:0] d);
        for (int i = 0; i < 128; i++) c = {1'b0, c[31:1]} ^ ((c[0] ^ d[i]) ? 32'hEDB88320 : 32'd0);
        return c;
    endfunction
    function automatic logic [31:0] step8(input logic [31:0] c, input logic [63:0] d);
        for (int i = 0; i < 64; i++) c = {1'b0, c[31:1]} ^ ((c[0] ^ d[i]) ? 32'hEDB88320 : 32'd0);
        return c;
    endfunction
    function automatic logic [31:0] step4(input logic [31:0] c, input logic [31:0] d);
        for (int i = 0; i < 32; i++) c = {1'b0, c[31:1]} ^ ((c[0] ^ d[i]) ? 32'hEDB88320 : 32'd0);
        return c;
    endfunction
    function automatic logic [31:0] step2(input logic [31:0] c, input logic [15:0] d);
        for (int i = 0; i < 16; i++) c = {1'b0, c[31:1]} ^ ((c[0] ^ d[i]) ? 32'hEDB88320 : 32'd0);
        return c;
    endfunction
    function automatic logic [31:0] step1(input logic [31:0] c, input logic [7:0] d);
        for (int i = 0; i < 8; i++) c = {1'b0, c[31:1]} ^ ((c[0] ^ d[i]) ? 32'hEDB88320 : 32'd0);
        return c;
    endfunction

    logic [31:0] state;
    assign crc = ~state;

    generate
        if (PARTIAL != 0) begin : g_part
            // first cycle: the counting bytes move down to byte 0, and are counted
            logic [3:0]   lo;
            logic [4:0]   n, n_q;
            logic [127:0] d_q;
            logic         en_q;
            always_comb begin
                lo = 4'd0;
                n  = 5'd0;
                for (int i = 15; i >= 0; i--) if (keep[i]) lo = i[3:0];
                for (int i = 0; i < 16; i++) n = n + {4'd0, keep[i]};
            end
            always_ff @(posedge clk) begin
                d_q <= data >> {lo, 3'd0};
                n_q <= n;
            end
            always_ff @(posedge clk) en_q <= rst_n && en && !init;

            // second cycle: 16 bytes at once, or 8, 4, 2 and 1 in a row
            logic [31:0]  c8, c4, c2, c1;
            logic [127:0] r8, r4, r2;
            always_comb begin
                c8 = n_q[3] ? step8(state, d_q[63:0]) : state;
                r8 = n_q[3] ? d_q >> 64 : d_q;
                c4 = n_q[2] ? step4(c8, r8[31:0]) : c8;
                r4 = n_q[2] ? r8 >> 32 : r8;
                c2 = n_q[1] ? step2(c4, r4[15:0]) : c4;
                r2 = n_q[1] ? r4 >> 16 : r4;
                c1 = n_q[0] ? step1(c2, r2[7:0]) : c2;
            end
            always_ff @(posedge clk)
                if (!rst_n || init) state <= '1;
                else if (en_q)      state <= n_q[4] ? step16(state, d_q) : c1;
        end else begin : g_full
            logic [127:0] d_q;
            logic         en_q;
            always_ff @(posedge clk) d_q <= data;
            always_ff @(posedge clk) en_q <= rst_n && en && !init;
            always_ff @(posedge clk)
                if (!rst_n || init) state <= '1;
                else if (en_q)      state <= step16(state, d_q);
        end
    endgenerate
endmodule
`default_nettype wire
