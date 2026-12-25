// hbf_boot_pkg: how hbf_boot keeps the block tables in the NAND.
//
// A copy of the tables lies in one block, 64 words of 64 bytes per page:
//   page 0      word 0 is a mark; behind it come all entries, 12 of 40 bits per word: first the map_t of all blocks
//               of the host in the order {block, plane}, then the phy_t of all physical blocks in the same order
//   .. page D-1 the last entries, then zeros
//   page D      64 times the mark, now with the check sum of the entries: with it the copy counts
// The same copy is on both planes of a pair; one that was written while the channel ran is on one plane only.
// `stopped` = 1 says: the contents of all blocks are as this copy has them.
// A mark is written twice as it is and twice inverted, so that a word that was corrected into another code word
// is noticed. All words are XORed with a pattern of {page, word} that knows no sizes: a mark of a device with
// other sizes can still be read.
`default_nettype none
package hbf_boot_pkg;
    import hbf_mgt_pkg::*;

    localparam int ENT_W = 40;                  // one entry: a phy_t, or a map_t with zeros above
    localparam int ENT_N = 12;                  // entries per word
    localparam int PAT_W = 16;                  // {page of the block, word}
    localparam int MORE_W = 12;                 // erases of a table block that are counted while the channel runs

    localparam logic [31:0] MAGIC   = 32'h4842_4654;
    localparam logic [7:0]  VERSION = 8'd1;     // of this arrangement
    typedef struct packed {
        logic [31:0]    magic;
        logic [7:0]     version;
        logic [3:0]     pl_lg;                  // the sizes that the arrangement depends on
        logic [3:0]     blk_lg;
        logic [3:0]     lb_w;
        logic [7:0]     spares;
        logic [2:0]     zero;
        logic           stopped;                // written by an orderly stop
        logic [31:0]    num;                    // copies are counted: the highest number is the newest
        logic [31:0]    crc;                    // of all entries; zero in page 0
    } mark_t;                                   // 128 bits
    function automatic logic [511:0] seal(input mark_t m);
        return {m, ~m, m, ~m};
    endfunction

    // what the units of hbf_boot are asked for
    typedef enum logic [2:0] {
        IO_RESET,                               // both channels, then wait until the dies are ready
        IO_ERASE,                               // one block on each of the planes {pair, 0} and {pair, 1}
        IO_PROG,                                // 64 words to one page of each
        IO_READ,                                // 64 words from one plane
        IO_SENSE,                               // only start to read
        IO_PEEK                                 // wait for that page and look for a factory mark
    } io_op_t;
    typedef enum logic [2:0] {
        TB_SAVE,                                // all entries as a stream of words
        TB_LOAD,                                // and back
        TB_FIX,                                 // check them, make them consistent
        TB_PUT,                                 // state of one physical block
        TB_BUMP                                 // entries of the table blocks: state and erase cycles
    } tb_op_t;
    typedef enum logic [1:0] {
        FIX_NEW,                                // no map yet: give every block of the host a good one
        FIX_LOST,                               // contents of the blocks are lost: only `retired` of the map counts
        FIX_KEEP                                // contents are good as well: look, but change nothing
    } fix_t;

    // ------------------------------------------------------------ XOR trees, worked out once
    // CRC-32, polynomial 04C11DB7, one entry per step, top bit first. CRC_M[i]: which bits of {crc, entry} bit i needs
    localparam logic [31:0] CRC_POLY = 32'h04C1_1DB7;
    typedef logic [31:0][32+ENT_W-1:0] crc_m_t;
    function automatic crc_m_t crc_table();
        logic [31:0] c;
        for (int k = 0; k < 32 + ENT_W; k++) begin              // the answer to a single 1 in bit k
            c = k >= ENT_W ? 32'd1 << (k - ENT_W) : '0;
            for (int s = ENT_W - 1; s >= 0; s--)
                c = {c[30:0], 1'b0} ^ (c[31] ^ (k == s) ? CRC_POLY : '0);
            for (int i = 0; i < 32; i++) crc_table[i][k] = c[i];
        end
    endfunction
    localparam crc_m_t CRC_M = crc_table();
    function automatic logic [31:0] crc_next(input logic [31:0] crc, input logic [ENT_W-1:0] ent);
        for (int i = 0; i < 32; i++) crc_next[i] = ^(CRC_M[i] & {crc, ent});
    endfunction

    // pattern over a word: each bit is the parity of some bits of {page, word}, about half of them, or its inverse
    typedef logic [511:0][PAT_W:0] pat_m_t;
    function automatic pat_m_t pat_table();
        logic [31:0] s;
        s = 32'hACE1_2B9D;
        for (int i = 0; i < 512; i++) begin
            for (int k = 0; k < 17; k++) s = {s[30:0], s[31] ^ s[21] ^ s[1] ^ s[0]};
            pat_table[i] = s[PAT_W:0];
        end
    endfunction
    localparam pat_m_t PAT_M = pat_table();
    function automatic logic [511:0] pattern(input logic [PAT_W-1:0] at);
        for (int i = 0; i < 512; i++) pattern[i] = ^(PAT_M[i] & {1'b1, at});
    endfunction
endpackage
`default_nettype wire
