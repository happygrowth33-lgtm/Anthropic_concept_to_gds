// vec_pkg: sizes, codes and small functions that the parts of the vector tile share. Fields of packets and records come from soc_rec_pkg.
`default_nettype none
/* verilator lint_off UNUSEDPARAM */
package vec_pkg;
    import soc_rec_pkg::*;
    localparam int RAM_LG  = 9;                 // words of 256 bytes in the RAM of a cluster
    localparam int MV_LG   = 2;                 // moves of a cluster that may be open
    localparam int NM_LG   = 2;                 // norms of a cluster that may be open
    localparam int FLD_LG  = 6;                 // requests of a cluster that may be open
    localparam int REQ_PL  = 12;                // open requests of the tile at every port (soc.md 5.5)
    localparam int FAR_PL  = 48;                // words of the tile on their way to the other die
    localparam int CHO_PL  = 4;                 // packets of choices of the tile in every engine adapter
    localparam int EV_PL   = 4;                 // events of the tile at the controller
    localparam int LINE    = 64;                // bytes of a line of the program store

    // directions of vec_move and what a word that leaves the RAM becomes
    localparam logic [1:0] DIR_LOAD = 2'd0, DIR_STORE = 2'd1, DIR_ACT = 2'd2, DIR_CHO = 2'd3;
    localparam logic [1:0] OP_RUN = 2'd0, OP_NORM = 2'd1, OP_MOVE = 2'd2;

    // error bits of the tile (register 0x104)
    localparam int ERR_OP = 0, ERR_MOVE = 1, ERR_NORM = 2, ERR_ROUTE = 3, ERR_ADDR = 4, ERR_TRAP = 5, ERR_RUN_TIME = 6, ERR_MOVE_TIME = 7,
                   ERR_QUEUE = 8, ERR_PACKET = 9, ERR_REG = 10, ERR_BAD = 11, ERR_FAIL = 12, ERR_SUM = 13, ERR_UNIT = 16, ERR_N = 19;
    localparam int CE_N = 9;                    // errors that a cluster reports: MOVE .. MOVE_TIME in the order above, then FAIL, SUM

    // positions that records.py does not have (yet)
    localparam int R_VEC_NORM_EXP_LSB = 212, R_VEC_NORM_EXP_W = 6;      // the numbers count times 2**exp
    localparam int C_DEPS = 0, C_SAME = 16, C_GAIN = 17, C_FP4 = 29, C_E4M3 = 30, C_POS = 31, C_ROPE = 51, C_PLAIN = 52, C_BF16 = 53, C_VECS = 54, C_BEATS = 62, C_TAG = 72;  // inside cmd
    localparam int CLU_SHAPE = 'h1000D0, CLU_CYCLES = 'h1000D4, CLU_FAIL = 'h1000D8, CLU_ROUTE = 'h100140, CLU_OPEN_ROUTE = 'h100148, CLU_SUM = 'h100150, CLU_OPEN_SUM = 'h10015C;
    localparam int REG_TIME_RUN = 'h170, REG_TIME_MOVE = 'h174;

    localparam int H2_W = 58, P2_W = 634, P1_W = 2116;

    function automatic logic [H2_W-1:0] header(input logic [9:0] xm, input logic [16:0] ym, input logic to_far, input logic [24:0] addr, input int kind);
        header = '0;
        header[HDR_XM_LSB +: HDR_XM_W]     = xm;
        header[HDR_YM_LSB +: HDR_YM_W]     = ym;
        header[HDR_FAR_LSB]                = to_far;
        header[HDR_ADDR_LSB +: HDR_ADDR_W] = addr;
        header[HDR_KIND_LSB +: HDR_KIND_W] = HDR_KIND_W'(kind);
    endfunction

    // Port of a block (soc.md 6.1): sum of n_i * x**i in GF(16), x**4 = x + 1, for 16 ports; with fewer ports the sum of all groups of bits
    function automatic logic [3:0] port_of(input logic [24:0] b, input int lg);
        automatic logic [27:0] e = 28'(b);
        automatic logic [3:0]  p = '0;
        if (lg == 4) for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ e[4*i +: 4];
        else         for (int i = 0; i < 25; i++) p[2'(i % lg)] ^= b[i];
        return p;
    endfunction

    // A word that leaves the RAM of a cluster
    typedef struct packed {
        logic [1:0]  dir;                       // DIR_STORE, DIR_ACT, DIR_CHO
        logic [1:0]  slot;                      // which of the open moves of its cluster
        logic        other;                     // to the other die
        logic        half;
        logic [3:0]  port;
        logic [24:0] word;                      // of the port, or of the store of activations, or the set
        logic [5:0]  idx;                       // place at the target
        logic [1:0]  sel;                       // which 64 bytes of the word, for ACT and CHO
        logic        drop;                      // its move was given up
    } out_t;
endpackage
/* verilator lint_on UNUSEDPARAM */
`default_nettype wire
