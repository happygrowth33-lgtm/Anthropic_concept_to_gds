// soc_small_pkg: the sizes of the small compute die (soc.md, section 18). Written by tools/soc/mkpkg.py from tools/soc/dies.toml, do not edit.
/* verilator lint_off UNUSEDPARAM */
`default_nettype none
package soc_small_pkg;
    localparam int LOW       = 2;          // bits of a token number T below its set, lowest first (soc.md, section 7)
    localparam int HALF_LG   = 0;
    localparam int VT_LG     = 1;          // vector tile
    localparam int DIE_LG    = 0;
    localparam int SET_LG    = 2;          // sets of tokens
    localparam int REQ_LG    = 3;          // requests of a half
    localparam int COL_LG    = 1;          // columns with tiles, x = 1 upwards
    localparam int ROW_LG    = 1;          // rows of attention tiles
    localparam int PORT_LG   = 1;          // ports of HBM
    localparam int PORT_Y    = 0;          // row of the ports
    localparam int TILE_Y    = 1;          // first row of attention tiles
    localparam int VEC_Y     = 3;          // row of the vector tiles; writes change the column here
    localparam int ENG_Y     = 1;          // engine adapter, x = 0
    localparam int CTL_Y     = 3;          // controller, x = 0
    localparam int NCH       = 2;          // channels of the flash stack; channel c has its ring in port NCH - 1 - c
    localparam int ENG_ROWS  = 4;          // rows of an FP4 tile
    localparam int XA_W      = 9;          // activation RAM beside a row, in words of 16 inputs
    localparam int HA_W      = 13;         // ring of a channel, in words of 256 bytes
    localparam int ACT_WORDS = 2048;       // activation store of the engine, 128 numbers each
    localparam int PLACES_LG = 14;         // 4 KiB places of a port
    localparam int CLUSTERS  = 3;          // of a vector tile
    // what follows from them
    localparam int NX = (1 << COL_LG) + 1, NY = CTL_Y + 1;             // nodes: x = 0 .. NX-1, y = 0 .. NY-1; at x = 0 only the engine and the controller
    localparam int NP = 1 << PORT_LG;
    localparam int ROWS = 1 << (LOW + HALF_LG + VT_LG + DIE_LG);       // rows of an attention tile
    // masks of the nodes that take records
    localparam logic [9:0]  COLS_X = 10'h006;
    localparam logic [16:0] ATT_YM = 17'h00006, VEC_YM = 17'h00008, ENG_YM = 17'h00002;
endpackage
`default_nettype wire
/* verilator lint_on UNUSEDPARAM */
