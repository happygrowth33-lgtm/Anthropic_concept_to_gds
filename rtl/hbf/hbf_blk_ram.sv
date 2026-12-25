// hbf_blk_ram: one word per physical block. The number of a block is a bit wider than needed: 2**LB_W blocks
// of a plane lie in one RAM and the few behind them (spares, tables) in a small second one, so that no space
// is kept for numbers that do not exist.
`default_nettype none
module hbf_blk_ram #(
    parameter int P_W  = 7,                     // address bits for the plane
    parameter int LB_W = 6,
    parameter int X_W  = 3,                     // 2**X_W blocks behind the first 2**LB_W
    parameter int PB_W = 7,
    parameter int DW   = 21
) (
    input  wire                     clk,
    input  wire                     we,
    input  wire  [PB_W+P_W-1:0]     waddr,      // {number of the block, plane}
    input  wire  [DW-1:0]           wdata,
    input  wire                     re,
    input  wire  [PB_W+P_W-1:0]     raddr,
    output logic [DW-1:0]           rdata
);
    logic           w_x, r_x, q_x;
    logic [DW-1:0]  q0, q1;
    assign w_x = waddr[PB_W+P_W-1:LB_W+P_W] != '0;
    assign r_x = raddr[PB_W+P_W-1:LB_W+P_W] != '0;
    ram_1r1w #(.AW(LB_W+P_W), .DW(DW)) u_main  (.clk, .we(we && !w_x), .waddr(waddr[LB_W+P_W-1:0]), .wdata,
                                                .re(re && !r_x), .raddr(raddr[LB_W+P_W-1:0]), .rdata(q0));
    ram_1r1w #(.AW(X_W+P_W),  .DW(DW)) u_extra (.clk, .we(we && w_x), .waddr(waddr[X_W+P_W-1:0]), .wdata,
                                                .re(re && r_x), .raddr(raddr[X_W+P_W-1:0]), .rdata(q1));
    always_ff @(posedge clk) if (re) q_x <= r_x;
    assign rdata = q_x ? q1 : q0;
endmodule
`default_nettype wire
