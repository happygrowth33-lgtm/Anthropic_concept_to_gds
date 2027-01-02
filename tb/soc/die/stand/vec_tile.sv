// Stand-in of the vector tile: the ports of rtl/soc/vec_tile.sv; behind them a node that replays the reference (nodes.h).
`default_nettype none
module vec_tile
    import soc_rec_pkg::*;
#(
    parameter int          NCL      = 3,                // clusters, 1 to 3
    parameter int          CTL_X    = 0,                // controller of the own die
    parameter int          CTL_Y    = 6,
    parameter logic [16:0] ENG_Y    = 17'h0_0110,       // rows of the engine adapters, all at x = 0
    parameter int          HALVES   = 2,                // halves of a die
    parameter int          PORT_LG  = 4,                // log2 of the ports of a half
    parameter int          COLS_LG  = 3,                // log2 of the ports in a row
    parameter int          NEAR0    = 5,                // rows of the ports: first and second row of half 0 and of half 1
    parameter int          FAR0     = 0,
    parameter int          NEAR1    = 7,
    parameter int          FAR1     = 12,
    parameter int          LOW      = 2,                // shape of the token numbers and of the request tables, only for the programs
    parameter int          HALF_LG  = 1,
    parameter int          VT_LG    = 3,
    parameter int          DIE_LG   = 1,
    parameter int          SET_LG   = 4,
    parameter int          REQ_LG   = 6,
    parameter int          EXPERTS  = 384,              // most experts of router_top4
    parameter int          CORE_DIV = 3                 // the clock of the cores is clk / CORE_DIV
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [3:0]      x,
    input  wire  [4:0]      y,
    input  wire             die,
    output wire             mi_valid,
    input  wire             mi_ready,
    output wire  [2115:0]   mi_d,
    input  wire             mo_valid,
    input  wire  [2115:0]   mo_d,
    output wire             si_valid,
    input  wire             si_ready,
    output wire  [633:0]    si_d,
    input  wire             so_valid,
    input  wire  [633:0]    so_d
);
    die_node u_node (.*);
endmodule
`default_nettype wire
