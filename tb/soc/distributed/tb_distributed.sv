`timescale 1ns/1ps
`default_nettype none
module tb_distributed #(parameter int N=16);
    import connected_pkg::*;
    logic clk = 0, rst_n = 1;
    always #0.5 clk = !clk;
    initial begin #0.1 rst_n = 0; #60 rst_n = 1; end
    wire [3:0] opened;
    wire [1:0] online = {2{&opened}};
    wire req_t [1:0][1:0][3:0] req;
    wire rsp_t [1:0][1:0][3:0] rsp;
    wire [1:0][1:0][3:0] take, accept;
    wire [1:0][1:0][3:0][31:0] pages, beats;
    wire [1:0][1:0][N-1:0][31:0] returns;
    wire [1:0][1:0] mem_w, mem_r, mem_wr, mem_rr, mem_dv;
    wire [1:0][1:0][14:0] mem_wa, mem_ra;
    wire [1:0][1:0][2047:0] mem_wd, mem_rd;

    tb_ctl #(.MINI(1), .SLOW_LIMITS(1), .WD_START(1<<26)) cpu0();
    tb_ctl #(.MINI(1), .SLOW_LIMITS(1), .WD_START(1<<26)) cpu1();
    for (genvar d=0; d<2; d++) begin : die
        tb_eng #(.CORE(d)) engine (
            .clk, .rst_n, .online, .req(req[d]), .take(take[d]), .rsp(rsp[d]), .accept(accept[d]),
            .mem_w(mem_w[d]), .mem_r(mem_r[d]), .mem_wr(mem_wr[d]), .mem_rr(mem_rr[d]),
            .mem_dv(mem_dv[d]), .mem_wa(mem_wa[d]), .mem_ra(mem_ra[d]), .mem_wd(mem_wd[d]), .mem_rd(mem_rd[d]));
        for (genvar c=0; c<2; c++) begin : channel
            distributed_stack #(.ID(2*d+c),.N(N)) hbf (
                .clk, .rst_n, .opened(opened[2*d+c]), .req(req[d][c]), .take(take[d][c]),
                .rsp(rsp[d][c]), .accept(accept[d][c]), .returns(returns[d][c]),
                .mem_w(mem_w[d][c]), .mem_r(mem_r[d][c]), .mem_wr(mem_wr[d][c]), .mem_rr(mem_rr[d][c]),
                .mem_dv(mem_dv[d][c]), .mem_wa(mem_wa[d][c]), .mem_ra(mem_ra[d][c]),
                .mem_wd(mem_wd[d][c]), .mem_rd(mem_rd[d][c]));
            watch_channel #(.D(d), .C(c)) check_reads (
                .clk, .rst_n, .req(req[d][c]), .take(take[d][c]), .rsp(rsp[d][c]), .accept(accept[d][c]),
                .pages(pages[d][c]), .beats(beats[d][c]));
        end
    end
endmodule
`default_nettype wire
