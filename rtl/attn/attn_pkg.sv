// Sizes and types of the FP8 matrix and attention tile.
//
// Numbers. An E4M3 code {s, e, m} is an integer times 2**-9: {e != 0, m} << max(e - 1, 0).
// Twice that integer is sg << e with sg = e != 0 ? {1, m} : {m, 0}. No subtraction, so
// numbers travel through the tile in this unpacked form, {s, e, sg}: 9 bits.
package attn_pkg;
    localparam int NM    = 64;                  // multipliers per row
    localparam int NT    = 16;                  // tokens per 4 KiB block
    localparam int NG    = NM / NT;             // dot products of 16 per row, accumulators per RAM word
    localparam int KQ    = 4;                   // beats per token in a key pass (256 numbers)
    localparam int KB    = NT * KQ;             // beats of a key pass, and of a 4 KiB block
    localparam int VB    = 48;                  // beats of a value pass: 192 dimensions, 4 per beat
    localparam int XA_W  = 7;                   // operand words of 64 bytes per bank, log2
    localparam int ACC0  = 16;                  // RAM word of the first accumulators; 0..3 hold the query
    localparam int TOK_W = 8;                   // rows in use, 1..128
    localparam int UN_W  = 9;                   // an unpacked E4M3 number

    // Exact sums. Products are integers in units of 2**-18, below 2**36.
    localparam int ACC_W = 47;                  // 128 blocks x 16 tokens x P <= 256 x |v| <= 448
    localparam int DEN_W = 29;                  // 128 blocks x 16 tokens x P <= 256, units of 2**-9
    localparam int Y_W   = 52;                  // 32,768 products
    localparam int N_W   = 45;                  // 256 products: a score
    localparam int AW_W  = NG * ACC_W + DEN_W;  // accumulator word {den, 4 accumulators}

    localparam int P_W   = 7;                   // probability, E4M3 without sign
    localparam int D_W   = 6;                   // increase of the reference; 63 means 63 or more
    localparam int P_GAP = 26;                  // least distance in cycles between the last beat of a
                                                // key pass and the first of the value pass of the block

    // One beat as it moves down the rows. Its 64 numbers follow two cycles later.
    typedef struct packed {
        logic             att;                  // part of an attention job
        logic             vp;                   // value pass, else dot products with the operand RAM
        logic             first;                // first beat of a dot product / of a value pass
        logic             last;                 // last beat of a dot product
        logic             j0;                   // first block of a job
        logic             msk;                  // this token is masked
        logic             bank;                 // operand bank
        logic [XA_W-1:0]  addr;                 // operand or accumulator word
        logic [TOK_W-1:0] tok;                  // rows still wanted, this one included
    } beat_t;

    function automatic logic [UN_W-1:0] unpack(input logic [7:0] c);
        unpack = {c[7:3], c[6:3] != 0 ? {1'b1, c[2:0]} : {c[2:0], 1'b0}};
    endfunction
endpackage
