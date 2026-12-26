// One node of the network for mesh.cpp. The program makes as many as the mesh needs, gives each its own clock and is the wire between them.
// In a mesh a node is one of three things: a tile (clk runs), a port alone on the second plane (se_clk runs: node at x = 0, or the bridge) or a port alone on the memory
// plane (me_clk runs: the bridge). Links: 0 north, 1 south, 2 west, 3 east of the tile, 4 the port alone. What is not used has no clock.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_node #(
    parameter int MD = 64, parameter int SD = 64, parameter int Y_MID = 6, parameter int TURN_N = 5, parameter int TURN_S = 7, parameter int DEPTH = 12, parameter int OQ = 4, parameter int RING = 6,
    parameter int SLICE = 128,                             // only how the data path is cut; large for wide data, that makes the program small
    localparam int MW = MD + 68, localparam int SW = SD + 58
) (
    input  wire              clk, rst_n,
    input  wire  [3:0]       x_i,
    input  wire  [4:0]       y_i,
    output wire  [3:0]       x_o,
    output wire  [4:0]       y_o,
    input  wire              mi_valid,
    output wire              mi_ready,
    input  wire  [MW-1:0]    mi_d,
    output wire              mo_valid,
    output wire  [MW-1:0]    mo_d,
    input  wire              si_valid,
    output wire              si_ready,
    input  wire  [SW-1:0]    si_d,
    output wire              so_valid,
    output wire  [SW-1:0]    so_d,
    // links
    output wire              m_lo_clk [5], m_lo_v [5], m_lo_cr [5],
    output wire  [MW-1:0]    m_lo_d [5],
    input  wire              m_li_clk [5], m_li_v [5], m_li_cr [5],
    input  wire  [MW-1:0]    m_li_d [5],
    output wire              s_lo_clk [5], s_lo_v [5], s_lo_cr [5],
    output wire  [SW-1:0]    s_lo_d [5],
    input  wire              s_li_clk [5], s_li_v [5], s_li_cr [5],
    input  wire  [SW-1:0]    s_li_d [5],
    output wire  [7:0]       m_stat [5], s_stat [5],
    output wire  [31:0]      m_sent [5], m_blocked [5], s_sent [5], s_blocked [5],
    // the ports alone
    input  wire              me_clk, me_rst_n, me_tv,
    output wire              me_tr,
    input  wire  [MW-1:0]    me_td,
    output wire              me_rv,
    input  wire              me_rp,
    output wire  [MW-1:0]    me_rd,
    output wire              me_on, se_on,                 // reset over, in step with the clock: only then the unit may give words
    input  wire              se_clk, se_rst_n, se_tv,
    output wire              se_tr,
    input  wire  [SW-1:0]    se_td,
    output wire              se_rv,
    input  wire              se_rp,
    output wire  [SW-1:0]    se_rd
);
    timeunit 1ps;
    timeprecision 1ps;
    wire [7:0][7:0]            stat;
    wire [1:0][4:0][31:0]      sent, blocked;
    wire [3:0][MW-1:0]         mo, mi;
    wire [3:0][SW-1:0]         so, si;
    for (genvar l = 0; l < 4; l++) begin : g_l
        assign {m_lo_d[l], s_lo_d[l], mi[l], si[l], m_stat[l], s_stat[l]} = {mo[l], so[l], m_li_d[l], s_li_d[l], stat[l], stat[4+l]};
    end
    for (genvar p = 0; p < 5; p++) begin : g_p
        assign {m_sent[p], m_blocked[p], s_sent[p], s_blocked[p]} = {sent[0][p], blocked[0][p], sent[1][p], blocked[1][p]};
    end
    mesh_node #(.MD(MD), .SD(SD), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .SLICE(SLICE), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S)) u (
        .clk, .rst_ni(rst_n), .rst_no(), .x_i, .y_i, .die_i(1'b0), .x_o, .y_o, .die_o(), .x(), .y(), .die(),
        .mi_valid, .mi_ready, .mi_d, .mo_valid, .mo_d, .si_valid, .si_ready, .si_d, .so_valid, .so_d,
        .m_lo_clk({m_lo_clk[3], m_lo_clk[2], m_lo_clk[1], m_lo_clk[0]}), .m_lo_v({m_lo_v[3], m_lo_v[2], m_lo_v[1], m_lo_v[0]}), .m_lo_cr({m_lo_cr[3], m_lo_cr[2], m_lo_cr[1], m_lo_cr[0]}), .m_lo_d(mo),
        .m_li_clk({m_li_clk[3], m_li_clk[2], m_li_clk[1], m_li_clk[0]}), .m_li_v({m_li_v[3], m_li_v[2], m_li_v[1], m_li_v[0]}), .m_li_cr({m_li_cr[3], m_li_cr[2], m_li_cr[1], m_li_cr[0]}), .m_li_d(mi),
        .s_lo_clk({s_lo_clk[3], s_lo_clk[2], s_lo_clk[1], s_lo_clk[0]}), .s_lo_v({s_lo_v[3], s_lo_v[2], s_lo_v[1], s_lo_v[0]}), .s_lo_cr({s_lo_cr[3], s_lo_cr[2], s_lo_cr[1], s_lo_cr[0]}), .s_lo_d(so),
        .s_li_clk({s_li_clk[3], s_li_clk[2], s_li_clk[1], s_li_clk[0]}), .s_li_v({s_li_v[3], s_li_v[2], s_li_v[1], s_li_v[0]}), .s_li_cr({s_li_cr[3], s_li_cr[2], s_li_cr[1], s_li_cr[0]}), .s_li_d(si),
        .start('0), .stat, .cnt_sent(sent), .cnt_blocked(blocked));
    // the ports alone: reset released in step with their clock, as inside a node
    soc_rst u_me_rst (.clk(me_clk), .rst_ni(me_rst_n), .rst_no(me_on));
    soc_rst u_se_rst (.clk(se_clk), .rst_ni(se_rst_n), .rst_no(se_on));
    ss_port #(.W(MW), .HW(68), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .SLICE(SLICE)) u_me (
        .clk(me_clk), .rst_n(me_on), .t_valid(me_tv), .t_ready(me_tr), .t_d(me_td), .a_valid(), .a_h(), .r_valid(me_rv), .r_pop(me_rp), .r_d(me_rd),
        .lo_clk(m_lo_clk[4]), .lo_v(m_lo_v[4]), .lo_cr(m_lo_cr[4]), .lo_d(m_lo_d[4]), .li_clk(m_li_clk[4]), .li_v(m_li_v[4]), .li_cr(m_li_cr[4]), .li_d(m_li_d[4]), .start('0), .stat(m_stat[4]));
    ss_port #(.W(SW), .HW(58), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .SLICE(SLICE)) u_se (
        .clk(se_clk), .rst_n(se_on), .t_valid(se_tv), .t_ready(se_tr), .t_d(se_td), .a_valid(), .a_h(), .r_valid(se_rv), .r_pop(se_rp), .r_d(se_rd),
        .lo_clk(s_lo_clk[4]), .lo_v(s_lo_v[4]), .lo_cr(s_lo_cr[4]), .lo_d(s_lo_d[4]), .li_clk(s_li_clk[4]), .li_v(s_li_v[4]), .li_cr(s_li_cr[4]), .li_d(s_li_d[4]), .start('0), .stat(s_stat[4]));
endmodule
`default_nettype wire
