// One node of the network with its links as separate ports, for half.cpp. All tiles stand on one clock here (tb/soc/mesh/one_clock.sv), only the rate is of interest.
`default_nettype none
module tb_sock import mesh_pkg::*; #(
    parameter int MD = 256, parameter int SD = EXTRA_W + 512, localparam int MW = MD + HDR_MEM, localparam int SW = SD + HDR_SEC
) (
    input  wire              clk, rst_n,
    input  wire  [3:0]       x_i,
    input  wire  [4:0]       y_i,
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
    output wire              m_lo_v [4], m_lo_cr [4], s_lo_v [4], s_lo_cr [4],
    output wire  [MW-1:0]    m_lo_d [4],
    output wire  [SW-1:0]    s_lo_d [4],
    input  wire              m_li_v [4], m_li_cr [4], s_li_v [4], s_li_cr [4],
    input  wire  [MW-1:0]    m_li_d [4],
    input  wire  [SW-1:0]    s_li_d [4]
);
    wire [3:0][MW-1:0] mo, mi;
    wire [3:0][SW-1:0] so, si;
    wire [3:0]         mv, mc, sv, sc, miv, mic, siv, sic;
    for (genvar l = 0; l < 4; l++) begin : g_l
        assign {m_lo_v[l], m_lo_cr[l], m_lo_d[l], s_lo_v[l], s_lo_cr[l], s_lo_d[l]} = {mv[l], mc[l], mo[l], sv[l], sc[l], so[l]};
        assign {miv[l], mic[l], mi[l], siv[l], sic[l], si[l]} = {m_li_v[l], m_li_cr[l], m_li_d[l], s_li_v[l], s_li_cr[l], s_li_d[l]};
    end
    mesh_node #(.MD(MD), .SD(SD), .SLICE(1024)) u (
        .clk, .rst_ni(rst_n), .rst_no(), .x_i, .y_i, .die_i(1'b0), .x_o(), .y_o(), .die_o(), .x(), .y(), .die(),
        .mi_valid, .mi_ready, .mi_d, .mo_valid, .mo_d, .si_valid, .si_ready, .si_d, .so_valid, .so_d,
        .m_lo_clk(), .m_lo_v(mv), .m_lo_cr(mc), .m_lo_d(mo), .m_li_clk({4{clk}}), .m_li_v(miv), .m_li_cr(mic), .m_li_d(mi),
        .s_lo_clk(), .s_lo_v(sv), .s_lo_cr(sc), .s_lo_d(so), .s_li_clk({4{clk}}), .s_li_v(siv), .s_li_cr(sic), .s_li_d(si),
        .start('0), .stat(), .cnt_sent(), .cnt_blocked());
endmodule
`default_nettype wire
