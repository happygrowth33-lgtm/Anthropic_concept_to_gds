// The command bus between three users (Python) and the core dies of a channel, with the registers on the way to them.
// Python drives every input (drv) after a falling edge and finds in mon_i and mon_o what stood at the pins of hbf_cmd
// at the rising edge before.
`default_nettype none
module tb_hbf_cmd
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3,
    parameter int STAGES = 4,
    parameter int TDL    = 8
) (
    input  wire clk,
    input  wire rst_n,                          // of the base die
    input  wire power                           // of the core dies
);
`include "fields.svh"
    logic began, rst_i, power_i;                // registers start with random contents, nothing counts before the first reset
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i   = rst_n && began;
    assign power_i = power && began;

    logic [$bits(in_t)-1:0]  drv, mon_i;
    logic [$bits(out_t)-1:0] mon_o;
    in_t    i;
    out_t   o;
    assign i = in_t'(drv);
    always @(posedge clk) begin
        mon_i <= drv;
        mon_o <= o;
    end
    initial begin
        drv   = '0;
        mon_i = '0;
        mon_o = '0;
    end

    // 36 different words made from one
    function automatic logic [1151:0] wide(input logic [31:0] w);
        for (int j = 0; j < 36; j++) wide[32*j +: 32] = 32'({w, w} >> (j % 32)) ^ (32'(j) * 32'h9E37_79B9);
    endfunction

    logic [1:0]                      nc_valid, nc_ready, nd_valid, nd_free, nq_valid, ni_valid, nr_ready;
    logic [1:0][2:0]                 nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]           nc_plane, nd_plane, ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0]     nc_row;
    logic [1:0][4:0]                 nd_beat, ni_beat;
    logic [1:0][1151:0]              nq_data, ni_data, wi_data, bi_data, c_ni, c_nq;
    logic [(1<<PL_LG)-1:0]           np_data, np_idle, np_fail;
    // between hbf_cmd and hbf_pins
    logic [1:0]                      l_nc_valid, l_nc_ready, l_nd_valid, l_nd_free, l_ni_valid;
    logic [1:0][2:0]                 l_nc_op, l_nc_lvl;
    logic [1:0][PL_LG-1:0]           l_nc_plane, l_nd_plane, l_ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0]     l_nc_row;
    logic [1:0][4:0]                 l_nd_beat, l_ni_beat;
    logic [(1<<PL_LG)-1:0]           l_np_idle, c_np_idle;
    assign l_np_idle = c_np_idle | i.deaf;      // a deaf plane never says that it is busy
    assign {o.nc_valid, o.nc_ready, o.nc_op, o.nc_plane, o.nc_row, o.nc_lvl} = {l_nc_valid, l_nc_ready, l_nc_op, l_nc_plane, l_nc_row, l_nc_lvl};
    assign {o.nd_valid, o.nd_plane, o.nd_beat, o.nd_free, o.ni_valid, o.ni_plane, o.ni_beat, o.np_idle} =
           {l_nd_valid, l_nd_plane, l_nd_beat, l_nd_free, l_ni_valid, l_ni_plane, l_ni_beat, l_np_idle};
    for (genvar c = 0; c < 2; c++) begin : cells
        assign wi_data[c]   = wide(i.wi_word[c]);
        assign bi_data[c]   = wide(i.bi_word[c]);
        assign o.ni_word[c] = c_ni[c][31:0];
        assign o.ni_same[c] = c_ni[c] == wide(c_ni[c][31:0]);
        assign o.nq_word[c] = c_nq[c][31:0];
        assign o.nq_same[c] = c_nq[c] == wide(c_nq[c][31:0]);
    end

    hbf_cmd #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) dut (
        .clk, .rst_n(rst_i), .own(i.own), .idle(o.idle),
        .rc_valid(i.rc_valid), .rc_ready(o.rc_ready), .rc_op(i.rc_op), .rc_plane(i.rc_plane), .rc_row(i.rc_row), .rc_lvl(i.rc_lvl),
        .rd_valid(i.rd_valid), .rd_plane(i.rd_plane), .rd_beat(i.rd_beat), .rd_free(i.rd_free),
        .wc_valid(i.wc_valid), .wc_ready(o.wc_ready), .wc_op(i.wc_op), .wc_plane(i.wc_plane), .wc_row(i.wc_row),
        .wi_valid(i.wi_valid), .wi_plane(i.wi_plane), .wi_beat(i.wi_beat), .wi_data,
        .bc_valid(i.bc_valid), .bc_ready(o.bc_ready), .bc_op(i.bc_op), .bc_plane(i.bc_plane), .bc_row(i.bc_row), .bc_lvl(i.bc_lvl),
        .bd_valid(i.bd_valid), .bd_plane(i.bd_plane), .bd_beat(i.bd_beat), .bd_free(i.bd_free),
        .bi_valid(i.bi_valid), .bi_ready(o.bi_ready), .bi_plane(i.bi_plane), .bi_beat(i.bi_beat), .bi_data,
        .mp_valid(o.mp_valid), .mp_block(o.mp_block), .mp_page(o.mp_page), .mr_phys(i.mr_phys),
        .ev_valid(o.ev_valid), .ev_ready(i.ev_ready), .ev_block(o.ev_block), .ev_phys(o.ev_phys),
        .nc_valid(l_nc_valid), .nc_ready(l_nc_ready), .nc_op(l_nc_op), .nc_plane(l_nc_plane), .nc_row(l_nc_row), .nc_lvl(l_nc_lvl),
        .nd_valid(l_nd_valid), .nd_plane(l_nd_plane), .nd_beat(l_nd_beat), .nd_free(l_nd_free),
        .ni_valid(l_ni_valid), .ni_plane(l_ni_plane), .ni_beat(l_ni_beat), .ni_data(c_ni),
        .np_idle(l_np_idle), .np_idle_o(o.np_idle_o));

    hbf_pins #(.PL_LG(PL_LG), .ROW_W(PB_W + BLK_LG), .DAT_W(1152), .STAGES(STAGES)) u_pins (
        .clk, .rst_n(rst_i),
        .l_nc_valid, .l_nc_ready, .l_nc_op, .l_nc_plane, .l_nc_row, .l_nc_lvl,
        .l_nr_ready(o.nr_ready), .l_np_data(o.np_data), .l_np_idle(c_np_idle), .l_np_fail(o.np_fail),
        .l_nd_valid, .l_nd_plane, .l_nd_beat, .l_nd_free, .l_nq_valid(o.nq_valid), .l_nq_data(c_nq),
        .l_ni_valid, .l_ni_plane, .l_ni_beat, .l_ni_data(c_ni),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data);

    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL)) u_nand (
        .clk, .rst_n(power_i), .cfg_tr(i.cfg_tr), .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_tprog(32'(i.cfg_tprog)), .cfg_ters(32'(i.cfg_ters)),
        .cfg_rber('0), .cfg_shift_pm('0), .cfg_shift_max('0), .cfg_bad_page('1), .cfg_pfail_pm('0), .cfg_stall_pm(i.cfg_stall_pm), .cfg_use_mem(1'b0),
        .cfg_new(1'b1), .cfg_fbad_pm('0), .cfg_trst_up(32'(i.cfg_trst)), .cfg_trst(32'(i.cfg_trst)),
        .bk_valid(1'b0), .bk_op('0), .bk_page('0), .bk_beat('0), .bk_data('0), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data,
        .senses(), .opens(), .sense_ns());
endmodule
`default_nettype wire
