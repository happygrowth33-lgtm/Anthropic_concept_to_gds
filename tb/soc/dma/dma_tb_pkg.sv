// What the memories of the DMA's bench hold where nobody has written yet: a word of 64 bytes out of its address, so that no image file is needed and
// a word that comes from a wrong place is never the right one by chance. ref_dma.py has the same function.
`default_nettype none
package dma_tb_pkg;
    typedef logic [511:0] beat_t;
    // space 0: flash of the channel, n = {channel page, beat}; space 1: HBM of the port, n = {word of 256 bytes, quarter}; 2 and more: data of the bench
    function automatic beat_t fill(input int space, input logic [31:0] n);
        automatic logic [31:0] x, y;
        x  = n * 32'h9E37_79B1 + 32'(space) * 32'h7F4A_7C15;
        x ^= x >> 15;
        x *= 32'h85EB_CA77;
        x ^= x >> 13;
        for (int j = 0; j < 16; j++) begin
            y  = (x + 32'(j) * 32'h2545_F491) * 32'hC2B2_AE35;
            y ^= y >> 16;
            fill[32*j +: 32] = y;
        end
    endfunction
endpackage
`default_nettype wire
