// hbf_pkg: numbers and codes shared by the blocks of the HBF base die.
// Section and table numbers are those of the OCP HBF specification v0.7.0.
`default_nettype none
package hbf_pkg;
    // address of a channel: 32 GiB = 2**23 pages of 4 KiB = 64 beats of 64 bytes (tables 2, 3)
    localparam int PAGE_W = 23;
    localparam int BEAT_W = 6;
    // AXI widths of the device side (table 11)
    localparam int ID_W   = 14;
    localparam int ADDR_W = 36;
    localparam int USER_W = 9;

    // command status in RUSER[5:2] (table 12)
    localparam logic [3:0] ST_OK      = 4'h0;
    localparam logic [3:0] ST_ADDR    = 4'h1;   // outside the capacity or in a retired block
    localparam logic [3:0] ST_FIELD   = 4'h3;   // user field not defined, or a burst over a page boundary
    localparam logic [3:0] ST_UECC    = 4'h4;   // uncorrectable at the last stage: refresh the block
    localparam logic [3:0] ST_CECC    = 4'h5;   // corrected, but many errors: refresh advised
    localparam logic [3:0] ST_RETRY   = 4'h6;   // read again with the stage in RUSER[8:6]
    localparam logic [3:0] ST_ERASED  = 4'h7;
    localparam logic [3:0] ST_DEAD    = 4'h8;   // block retired by this very read
    localparam logic [3:0] ST_BLOCKED = 4'h9;   // severe throttling
    localparam logic [3:0] ST_PENDW   = 4'hA;   // the page waits for the rest of a write
    // additional information in RUSER[8:6]
    localparam logic [2:0] INF_COUNT  = 3'd1;   // 0x4, 0x5: read count above the threshold
    localparam logic [2:0] INF_HEALTH = 3'd2;   // 0x4, 0x5: not above it
    localparam logic [2:0] INF_BLOCK  = 3'd1;   // 0x8: one NAND block
    localparam logic [2:0] INF_SEVERE = 3'd1;   // 0x9: severe throttling

    localparam logic [2:0] RESP_OKAY   = 3'b000;
    localparam logic [2:0] RESP_SLVERR = 3'b010;

    // what the decoder said about a beat, two bits next to every 64 bytes in the page buffer
    localparam logic [1:0] W_OK     = 2'd0;
    localparam logic [1:0] W_CECC   = 2'd1;
    localparam logic [1:0] W_UECC   = 2'd2;
    localparam logic [1:0] W_ERASED = 2'd3;

    // commands to the core dies
    localparam logic [2:0] OP_SENSE = 3'd0;     // array -> sense latch, takes tR
    localparam logic [2:0] OP_PROG  = 3'd1;     // I/O latch -> array, takes tPROG
    localparam logic [2:0] OP_ERASE = 3'd2;     // block of the row, takes tERS
    localparam logic [2:0] OP_DROP  = 3'd3;     // forget what is in the I/O latch

    // cells of one code word (64 bytes) as they lie in the NAND
    localparam int CW_W = 576;
endpackage
`default_nettype wire
