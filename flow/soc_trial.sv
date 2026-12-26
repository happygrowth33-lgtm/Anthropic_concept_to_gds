// soc_trial: layout trial of a link (docs/design/mesh.md): one ss_port at the end of 1.075 mm of wire. Two of these, one turned by 180 degrees, are the
// longest link between two routers, 2.15 mm. Every word that arrives goes back, so the way from the input queue through the read multiplexer into a
// register of our own clock is closed inside, as in the router.
`default_nettype none
module soc_trial #(
    parameter int W = 132                       // 64 bits of data and the header
) (
    input  wire             clk,
    input  wire             rst_ni,
    output wire             lo_clk,
    output wire             lo_v,
    output wire             lo_cr,
    output wire  [W-1:0]    lo_d,
    input  wire             li_clk,
    input  wire             li_v,
    input  wire             li_cr,
    input  wire  [W-1:0]    li_d,
    input  wire  [2:0]      start,
    output wire  [7:0]      stat
);
    wire          rst_n, r_valid, t_ready;
    wire  [W-1:0] r_d;
    soc_rst u_rst (.clk, .rst_ni, .rst_no(rst_n));
    ss_port #(.W(W)) u_port (.clk, .rst_n, .t_valid(r_valid), .t_ready, .t_d(r_d), .a_valid(), .a_h(), .r_valid, .r_pop(r_valid & t_ready), .r_d,
        .lo_clk, .lo_v, .lo_cr, .lo_d, .li_clk, .li_v, .li_cr, .li_d, .start, .stat);
endmodule
`default_nettype wire
