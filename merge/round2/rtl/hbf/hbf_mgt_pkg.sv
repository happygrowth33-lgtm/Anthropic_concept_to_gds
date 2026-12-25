// hbf_mgt_pkg: what the write path, the block management, the registers, the start-up and the
// die level of the HBF base die have in common. Section and table numbers: OCP HBF v0.7.0.
//
// Address of a page as the host sees it, for 2**PL_LG planes and 2**BLK_LG pages per block:
//   page[22:0] = {block of the plane, page of the block, plane}
// A block number on an interface is {block of the plane, plane}. The core dies are addressed
// with physical blocks: row = {physical block, page of the block}.
`default_nettype none
package hbf_mgt_pkg;
    // Blocks of a plane: 2**LB_W that the host sees, SPARES behind them, then one for the tables
    // (used on planes 0 and 1 only). All of these are parameters of the modules, the widths here fit
    // up to 64 + 63 blocks and 1,024 pages.
    localparam int PB_W   = 7;                  // number of a physical block inside its plane
    localparam int NEXT_W = 11;                 // 0 .. 1,024 pages written
    localparam int PEC_W  = 16;                 // program/erase cycles of a block
    localparam int RDC_W  = 20;                 // reads of a block since its last erase
    localparam int ZONES  = 32;                 // the zone bitmap of Secure Erase has 32 bits (5.2.4.3)
    localparam int ZN_W   = 5;

    // one more command to the core dies, for the whole channel: stops everything, empties all
    // latches; the dies show it with nr_ready
    localparam logic [2:0] OP_RESET = 3'd4;

    // table entry of a block that the host sees
    typedef struct packed {
        logic              blank;               // holds nothing: reads are answered with "erased"
        logic              failed;              // a program failed: only page 0 may follow (table 13, 0x6/2)
        logic              retired;             // no physical block is left for it
        logic              over;                // read more often than the limit: refresh it
        logic              busy;                // a program or erase was started and has not been reported back
        logic              keep;                // pages from `next` on are still read from `old`
        logic [NEXT_W-1:0] next;                // the page that has to be written next
        logic [PB_W-1:0]   phys;
        logic [PB_W-1:0]   old;
    } map_t;                                    // 31 bits

    // table entry of a physical block
    typedef enum logic [1:0] {PB_FREE, PB_USED, PB_BAD, PB_TABLE} pb_state_t;
    typedef struct packed {
        pb_state_t         state;
        logic [1:0]        lost;                // uncorrectable pages although it was not read too often
        logic [PEC_W-1:0]  pec;
        logic [RDC_W-1:0]  reads;
    } phy_t;                                    // 40 bits

    // questions and reports of the write path to the block management
    localparam logic [2:0] WB_ASK     = 3'd0;   // which page does this block expect next?
    localparam logic [2:0] WB_OPEN    = 3'd1;   // page is about to be programmed: where to?
    localparam logic [2:0] WB_DONE    = 3'd2;   // page is in the array
    localparam logic [2:0] WB_FAIL    = 3'd3;   // its program failed
    localparam logic [2:0] WB_ERFAIL  = 3'd4;   // the erase before page 0 failed: where to instead?

    // jobs of the ADMIN commands for the block management
    localparam logic [1:0] AD_SWAP    = 2'd0;   // exchange two zones (5.2.4.6)
    localparam logic [1:0] AD_ERASE   = 2'd1;   // erase the zones of a bitmap (5.2.4.3)
    localparam logic [1:0] AD_CLEAR   = 2'd2;   // take back the log of lost pages of a zone
    localparam logic [1:0] AD_FREE    = 2'd3;   // end rewrites that were not finished, give up their old blocks

    // events for the error log and the interrupt
    localparam logic [3:0] EV_READ    = 4'd1;   // a page was lost or needed many corrections
    localparam logic [3:0] EV_PROG    = 4'd2;   // program failed
    localparam logic [3:0] EV_ERASE   = 4'd3;   // erase failed
    localparam logic [3:0] EV_REFRESH = 4'd4;   // a block has been read too often
    localparam logic [3:0] EV_RETIRE  = 4'd5;   // a block of the host has no physical block any more
    localparam logic [3:0] EV_SPARE   = 4'd6;   // a plane has used its last spare block
    localparam logic [3:0] EV_HEAT    = 4'd7;   // thermal state changed
    localparam logic [3:0] EV_LINK    = 4'd8;   // link error, retraining, link down
    localparam logic [3:0] EV_TABLE   = 4'd9;   // tables could not be read or written
    localparam logic [3:0] EV_JOB     = 4'd10;  // Secure Erase finished
    typedef struct packed {
        logic [3:0]        kind;
        logic [3:0]        code;                // status as in tables 12 and 13
        logic [2:0]        info;                // its additional information
        logic [2:0]        lvl;                 // read-retry stage
        logic [PB_W-1:0]   phys;
        logic [22:0]       page;                // as the host sees it
    } event_t;                                  // 44 bits
endpackage
`default_nettype wire
