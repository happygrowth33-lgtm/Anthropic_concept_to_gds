// brg_pkg: what the parts of the bridge share: the flits between two bridges, the places of the sending store.
//
// A flit has 2,000 useful bits: a body of 123 units of 16 bits and a header of two. Two kinds of bodies:
//   words of the memory plane: 2,116 bits = 133 units each, without gaps. Twelve words fill thirteen flits; word k of such a run begins 10 k units
//                              behind the beginning of flit k, so there are only thirteen shifts. A word that is alone begins a new run.
//   packets of the second plane: up to three of 634 bits. The place in the flit is the number of the packet modulo 3 = its bank at both ends.
`default_nettype none
package brg_pkg;
    import soc_rec_pkg::*;
    import mesh_pkg::*;

    localparam int MW   = HDR_MEM + 2048;       // word of the memory plane, 2,116 bits
    localparam int SW   = HDR_SEC + EXTRA_W + 512;      // packet of the second plane, 634 bits
    localparam int UW   = 16;                   // unit
    localparam int FU   = 123;                  // units of a body
    localparam int WU   = 133;                  // units of a word
    localparam int STEP = WU - FU;              // units by which the next word begins later in its flit
    localparam int N_PH = 13;                   // flits of a run
    localparam int BODY = FU * UW;
    localparam int PAY  = 2000;

    typedef struct packed {
        logic         hello;                    // the first flits of a new start, no data in it
        logic         has;                      // hello: this side has a session
        logic         seen;                     // hello: this side has seen the hello of the other one
        logic [7:0]   got;                      // hello: items received in this session
        logic [7:0]   taken;                    // items that have left the queue behind the link: gives room, and says that nobody asks for them again
        logic [5:0]   num;                      // number of the first item in this flit, only to check
        logic [6:0]   mark;                     // words: {phase 4, 0, end of the word before, beginning of a word}; packets: which places are filled
    } fhdr_t;

    // where the 2,000 bits lie in the 2,048 of the interface: the rest belongs to the adapter
    function automatic logic [2047:0] to_flit(input logic [PAY-1:0] p);
        return {16'd0, p[992 +: 1008], 16'd0, p[0 +: 992], 16'd0};
    endfunction
    function automatic logic [PAY-1:0] of_flit(input logic [2047:0] f);
        return {f[1024 +: 1008], f[16 +: 992]};
    endfunction

    // Store of the sending bridge: 640 places of the tiles (soc.md, 5.5: {0, tile 7, i 2} or {1, x - 1, i 6}), 16 for all other words
    localparam int N_HWR = 640, N_OTH = 16, N_ST = N_HWR + N_OTH;
    typedef struct packed {logic ok; logic [9:0] a;} st_a_t;
    function automatic st_a_t st_addr(input logic [9:0] place);
        logic [4:0] g;                          // 24 groups of 16 places for the vector tiles, behind 16 groups for the attention tiles
        g = {1'b0, place[8:6], 1'b0} + {2'b00, place[8:6]} + {3'b000, place[5:4]};
        return place[9] ? '{ok: place[5:4] != 2'd3, a: {6'd16 + {1'b0, g}, place[3:0]}} : '{ok: !place[8], a: {2'b00, place[7:0]}};
    endfunction
endpackage
`default_nettype wire
