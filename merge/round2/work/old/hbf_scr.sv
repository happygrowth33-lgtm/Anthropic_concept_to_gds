// hbf_scr: scrambling pattern of 64 bytes. Data are XORed with it before the encoder and behind the decoder, so
// that equal data (weights are full of zeros) do not put long strings of cells into the same state.
//
// The pattern depends only on the place inside the block: page of the block, plane, beat of the page, all filled up
// with zeros from above. It does not depend on the block: that may move. Bit j is a constant XOR at most 8 of the
// 24 inputs k = {pg, plane, beat}, picked by a hash of j:
//   h = (j + 1) * 32'hB5F55337;  h = h ^ (h >> 16)                                     all in 32 bits
//   taps = pg bits of the number 1 + h % 3,                                            pg[0], pg[1] or both
//          pg[2 + x] for x = (h >> 2) % 9, (h >> 6) % 9, (h >> 10) % 9                 x = 8: no tap
//          plane[(h >> 14) % 8]
//          beat[x]   for x = (h >> 17) % 7, (h >> 20) % 7                              x = 6: no tap
//   a tap that is picked twice cancels itself out;  constant = parity of h
//
// Checked for all 2**24 inputs (tb/hbf_wr): no two patterns are equal, two pages of a block differ in 136 to 371 of
// 512 cells, a pattern has 198 to 314 ones, and with equal data in a whole block no cell is the same in more than 4
// pages in a row.
`default_nettype none
module hbf_scr (
    input  wire  [9:0]      pg,                 // page of the block
    input  wire  [7:0]      plane,
    input  wire  [5:0]      beat,
    output logic [511:0]    pat
);
    typedef logic [511:0][24:0] taps_t;         // {constant, taps}
    function automatic taps_t make_taps();
        logic [31:0] h, x;
        logic [23:0] m;
        for (int j = 0; j < 512; j++) begin
            h = 32'(j + 1) * 32'hB5F5_5337;
            h = h ^ (h >> 16);
            m = 24'(32'd1 + h % 32'd3) << 14;
            for (int t = 0; t < 3; t++) begin
                x = (h >> (2 + 4 * t)) % 32'd9;
                if (x < 32'd8) m = m ^ (24'h01_0000 << x[2:0]);
            end
            m = m ^ (24'h00_0040 << h[16:14]);
            for (int t = 0; t < 2; t++) begin
                x = (h >> (17 + 3 * t)) % 32'd7;
                if (x < 32'd6) m = m ^ (24'h00_0001 << x[2:0]);
            end
            make_taps[j] = {^h, m};
        end
    endfunction
    localparam taps_t TAPS = make_taps();

    wire [23:0] k = {pg, plane, beat};
    for (genvar j = 0; j < 512; j++) begin : b
        assign pat[j] = TAPS[j][24] ^ (^(k & TAPS[j][23:0]));
    end
endmodule
`default_nettype wire
