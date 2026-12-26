// tile_pkg: what tile_ctl and tile_out, the two halves of the control of an attention tile, have in common.
//
// Numbers of a tile (docs/design/soc.md, section 7). T = {set 4, die, vector tile, half, low 2} is the number of a token; a row of the tile holds one token of a matrix product. Line v = T without
// the half: the place of a token in every region of memory with one line per token. All addresses are units of 64 bytes inside a half, 64 of them are a block of 4 KiB.
`default_nettype none
package tile_pkg;
    localparam int QN_LG = 2;                                           // records in a tile, log2: queue and running ones together
    localparam int A_W   = 31;                                          // address, units of 64 bytes in a half
    localparam int B_W   = A_W - 6;                                     // block
    localparam int NW_W  = 18;                                          // words of 256 bytes that a record stores

    // first set of the wave: idle if s < slow. Proposed by the makers of the step tables, not in records.py yet; 0 in all tables of today
    localparam int R_TILE_MAT_SLOW_LSB = 84, R_TILE_MAT_SLOW_W = 4;

    // the header field `place` of a BLK or OPR answer: which port sent it, and whether a field begins with it
    localparam int PL_X_LSB = 0, PL_Y_LSB = 4, PL_FIRST = 9;

    // what a record does with its results; tile_ctl works it out before it gives the job
    typedef struct packed {
        logic             att;                                          // attention, else matrix
        logic             e4;                                           // E4M3, else BF16
        logic             both;                                         // store in both dies
        logic             own;                                          // the rows hold tokens of this die only
        logic [5:0]       rexp;                                         // results x 2**rexp, signed
        logic [1:0]       shr;                                          // matrix: log2 of the rows that share a word of 256 bytes
        logic [6:0]       row1;                                         // attention: last row
        logic [15:0]      step;                                         // address from row index to row index
        logic [A_W-1:0]   dest;                                         // address of row index 0
        logic [NW_W-1:0]  words;                                        // words to be stored, all copies
    } ctx_t;

    // number of the port of a block inside its half; with less than 16 ports the sum of all groups of bits
    function automatic logic [3:0] port_of(input logic [B_W-1:0] blk, input int lg);
        logic [27:0] b;
        logic [3:0]  p;
        b = 28'(blk);
        p = '0;
        if (lg == 4) for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ b[4*i +: 4];
        else         for (int i = 0; i < 28; i++) if (lg != 0) p[i % (lg == 0 ? 1 : lg)] ^= b[i];
        return p;
    endfunction

    // 1.xxx * 2**ex with 10 significant bits, the last one also stands for everything below it -> BF16, or E4M3 in the low byte. Nearest, ties to even;
    // E4M3 stops at 448, BF16 at its largest number; what is or rounds to zero is +0
    function automatic logic [15:0] round_code(input logic s, input logic zero, input logic signed [8:0] ex, input logic [9:0] m, input logic e4);
        logic signed [9:0] ef;                                          // exponent field
        logic [15:0]       b;
        logic [13:0]       f;
        logic [3:0]        sh;
        logic [10:0]       c;
        ef = 10'(ex) + 10'sd127;
        b  = {1'b0, ef[7:0], 7'b0} + 16'(m[8:2]) + 16'(m[1] && (m[0] || m[2]));
        if (ef < 10'sd1) b = '0;
        else if (ef > 10'sd254 || b[14:7] == 8'hFF) b = 16'h7F7F;
        // numbers below 2**-6 lose a bit for every power of two
        sh = ex >= -9'sd6 ? 4'd0 : ex < -9'sd10 ? 4'd5 : 4'(-9'sd6 - ex);
        f  = {m, 4'b0} >> sh;
        f[0] = f[0] || (sh == 4'd5 && m != '0);
        c  = (ex >= -9'sd6 ? {8'(ex + 9'sd6), 3'b0} : 11'd0) + 11'(f[13:10]) + 11'(f[9] && (f[10] || f[8:0] != '0));
        if (ex > 9'sd8 || c > 11'd126) c = 11'd126;
        round_code = e4 ? {8'd0, s && c != '0, c[6:0]} : {s && b != '0, b[14:0]};
        if (zero) round_code = '0;
    endfunction
endpackage
`default_nettype wire
