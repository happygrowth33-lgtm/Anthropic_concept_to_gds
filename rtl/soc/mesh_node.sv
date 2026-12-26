// mesh_node: the network of one tile: a router for each plane, four links each to the neighbours that touch, and the socket of the unit.
//
// Every tile with this node is the same macro, wherever it lies: x and y come from the neighbour in the west and in the north through static wires.
// Links: 0 north, 1 south, 2 west, 3 east. A side without a neighbour gets li_clk = 0 and li_* = 0; no word may be sent there.
`default_nettype none
module mesh_node import mesh_pkg::*; #(
    parameter int MD     = 2048,                // memory plane: bits of data
    parameter int SD     = EXTRA_W + 512,       // second plane: extra and data
    parameter int DEPTH  = 12,
    parameter int OQ     = 4,
    parameter int RING   = 6,
    parameter int Y_MID  = Y_MID_DEF,
    parameter int TURN_N = TURN_N_DEF,
    parameter int TURN_S = TURN_S_DEF,
    parameter int SLICE  = 128,
    localparam int MW    = HDR_MEM + MD,
    localparam int SW    = HDR_SEC + SD
) (
    input  wire                     clk,
    input  wire                     rst_ni,     // from anywhere: released in here in step with clk
    output wire                     rst_no,     // for the unit
    // place: from the west (x) and from the north (y); the numbers for the neighbours in the east and in the south
    input  wire  [3:0]              x_i,
    input  wire  [4:0]              y_i,
    input  wire                     die_i,
    output wire  [3:0]              x_o,
    output wire  [4:0]              y_o,
    output wire                     die_o,
    output wire  [3:0]              x,
    output wire  [4:0]              y,
    output wire                     die,
    // socket of the unit, memory plane and second plane; what comes out cannot be stopped
    input  wire                     mi_valid,
    output wire                     mi_ready,
    input  wire  [MW-1:0]           mi_d,
    output wire                     mo_valid,
    output wire  [MW-1:0]           mo_d,
    input  wire                     si_valid,
    output wire                     si_ready,
    input  wire  [SW-1:0]           si_d,
    output wire                     so_valid,
    output wire  [SW-1:0]           so_d,
    // links
    output wire  [3:0]              m_lo_clk, m_lo_v, m_lo_cr,
    output wire  [3:0][MW-1:0]      m_lo_d,
    input  wire  [3:0]              m_li_clk, m_li_v, m_li_cr,
    input  wire  [3:0][MW-1:0]      m_li_d,
    output wire  [3:0]              s_lo_clk, s_lo_v, s_lo_cr,
    output wire  [3:0][SW-1:0]      s_lo_d,
    input  wire  [3:0]              s_li_clk, s_li_v, s_li_cr,
    input  wire  [3:0][SW-1:0]      s_li_d,
    // service: start values and state of the eight links (0 to 3 memory plane), counters [plane][port]
    input  wire  [7:0][2:0]         start,
    output wire  [7:0][7:0]         stat,
    output wire  [1:0][N_PORT-1:0][31:0] cnt_sent,
    output wire  [1:0][N_PORT-1:0][31:0] cnt_blocked
);
    soc_rst u_rst (.clk, .rst_ni, .rst_no);
    assign {x, y, die} = {x_i, y_i, die_i};
    assign x_o = x_i + 1'b1;
    assign y_o = y_i + 1'b1;
    assign die_o = die_i;

    mesh_plane #(.PLANE(PLANE_MEM), .W(MW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .SLICE(SLICE)) u_mem (
        .clk, .rst_n(rst_no), .x(x_i), .y(y_i), .mi_valid, .mi_ready, .mi_d, .mo_valid, .mo_d,
        .lo_clk(m_lo_clk), .lo_v(m_lo_v), .lo_cr(m_lo_cr), .lo_d(m_lo_d), .li_clk(m_li_clk), .li_v(m_li_v), .li_cr(m_li_cr), .li_d(m_li_d),
        .start(start[3:0]), .stat(stat[3:0]), .cnt_sent(cnt_sent[0]), .cnt_blocked(cnt_blocked[0]));
    mesh_plane #(.PLANE(PLANE_SEC), .W(SW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .SLICE(SLICE)) u_sec (
        .clk, .rst_n(rst_no), .x(x_i), .y(y_i), .mi_valid(si_valid), .mi_ready(si_ready), .mi_d(si_d), .mo_valid(so_valid), .mo_d(so_d),
        .lo_clk(s_lo_clk), .lo_v(s_lo_v), .lo_cr(s_lo_cr), .lo_d(s_lo_d), .li_clk(s_li_clk), .li_v(s_li_v), .li_cr(s_li_cr), .li_d(s_li_d),
        .start(start[7:4]), .stat(stat[7:4]), .cnt_sent(cnt_sent[1]), .cnt_blocked(cnt_blocked[1]));
endmodule

// mesh_plane: one plane of a node: router, own port, four links.
module mesh_plane import mesh_pkg::*; #(
    parameter int PLANE  = PLANE_MEM,
    parameter int W      = HDR_MEM + 2048,
    parameter int DEPTH  = 12,
    parameter int OQ     = 4,
    parameter int RING   = 6,
    parameter int Y_MID  = Y_MID_DEF,
    parameter int TURN_N = TURN_N_DEF,
    parameter int TURN_S = TURN_S_DEF,
    parameter int SLICE  = 128
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [3:0]              x,
    input  wire  [4:0]              y,
    input  wire                     mi_valid,
    output wire                     mi_ready,
    input  wire  [W-1:0]            mi_d,
    output wire                     mo_valid,
    output wire  [W-1:0]            mo_d,
    output wire  [3:0]              lo_clk, lo_v, lo_cr,
    output wire  [3:0][W-1:0]       lo_d,
    input  wire  [3:0]              li_clk, li_v, li_cr,
    input  wire  [3:0][W-1:0]       li_d,
    input  wire  [3:0][2:0]         start,
    output wire  [3:0][7:0]         stat,
    output wire  [N_PORT-1:0][31:0] cnt_sent,
    output wire  [N_PORT-1:0][31:0] cnt_blocked
);
    localparam int HW = hdr_w(PLANE);
    wire [N_PORT-1:0]         i_new, i_pop, o_valid, o_ready;
    wire [N_PORT-1:0][HW-1:0] i_h;
    wire [N_PORT-1:0][W-1:0]  i_d, o_d;
    mesh_router #(.PLANE(PLANE), .W(W), .DEPTH(DEPTH), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S), .SLICE(SLICE)) u_router (
        .clk, .rst_n, .x, .y, .i_new, .i_h, .i_pop, .i_d, .o_valid, .o_ready, .o_d, .cnt_sent, .cnt_blocked);
    own_port #(.W(W), .HW(HW), .SLICE(SLICE)) u_own (
        .clk, .rst_n, .mi_valid, .mi_ready, .mi_d, .mo_valid, .mo_d,
        .a_valid(i_new[P_OWN]), .a_h(i_h[P_OWN]), .r_pop(i_pop[P_OWN]), .r_d(i_d[P_OWN]), .o_valid(o_valid[P_OWN]), .o_d(o_d[P_OWN]));
    assign o_ready[P_OWN] = 1'b1;
    for (genvar l = 0; l < 4; l++) begin : g_l
        ss_port #(.W(W), .HW(HW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .SLICE(SLICE)) u (
            .clk, .rst_n, .t_valid(o_valid[l+1]), .t_ready(o_ready[l+1]), .t_d(o_d[l+1]),
            .a_valid(i_new[l+1]), .a_h(i_h[l+1]), .r_valid(), .r_pop(i_pop[l+1]), .r_d(i_d[l+1]),
            .lo_clk(lo_clk[l]), .lo_v(lo_v[l]), .lo_cr(lo_cr[l]), .lo_d(lo_d[l]),
            .li_clk(li_clk[l]), .li_v(li_v[l]), .li_cr(li_cr[l]), .li_d(li_d[l]), .start(start[l]), .stat(stat[l]));
    end
endmodule

// mesh_end: a node at the edge (x = 0, or the bridge at the other side): the socket of the unit and one link to the tile beside it, no router. One plane.
// A unit whose words all have a place ties o_ready to 1; the bridge may hold words up (soc.md 5.5: the circle check covers it).
// Stations (link_rep in gray_port.sv) may stand on the way; the credits then come back later, so DEPTH has to grow by one word for each of them.
module mesh_end import mesh_pkg::*; #(
    parameter int PLANE  = PLANE_SEC,
    parameter int W      = HDR_SEC + EXTRA_W + 512,
    parameter int DEPTH  = 12,
    parameter int OQ     = 4,
    parameter int RING   = 6,
    parameter int SLICE  = 128
) (
    input  wire             clk,
    input  wire             rst_ni,             // from anywhere
    output wire             rst_no,             // for the unit
    input  wire             i_valid,
    output wire             i_ready,
    input  wire  [W-1:0]    i_d,
    output wire             o_valid,
    input  wire             o_ready,
    output wire  [W-1:0]    o_d,
    output wire             lo_clk, lo_v, lo_cr,
    output wire  [W-1:0]    lo_d,
    input  wire             li_clk, li_v, li_cr,
    input  wire  [W-1:0]    li_d,
    input  wire  [2:0]      start,
    output wire  [7:0]      stat
);
    soc_rst u_rst (.clk, .rst_ni, .rst_no);
    ss_port #(.W(W), .HW(hdr_w(PLANE)), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .SLICE(SLICE)) u (
        .clk, .rst_n(rst_no), .t_valid(i_valid), .t_ready(i_ready), .t_d(i_d), .a_valid(), .a_h(), .r_valid(o_valid), .r_pop(o_valid & o_ready), .r_d(o_d),
        .lo_clk, .lo_v, .lo_cr, .lo_d, .li_clk, .li_v, .li_cr, .li_d, .start, .stat);
endmodule
`default_nettype wire
