// Stand-in of the attention tile: the ports of rtl/soc/tile_att.sv; behind them a node that replays the reference (nodes.h).
`default_nettype none
module tile_att #(
    parameter int DIE_LG = 1, VT_LG = 3, HALF_LG = 1, COL_LG = 3, ROW_LG = 2, TILE_Y0 = 1, TILE_Y1 = 8,
    parameter int PORT_LG = 4, NEAR0 = 5, FAR0 = 0, NEAR1 = 7, FAR1 = 12, CTL_Y = 6, REQ_LG = 6, NR = 64, SLOT_LG = 5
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
    input  wire  [633:0]    so_d,
    output wire             err,
    output wire             beat,
    output wire  [1:0]      x_busy
);
    assign {err, beat, x_busy} = '0;
    die_node u_node (.*);
endmodule
`default_nettype wire
