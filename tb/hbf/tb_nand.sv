// The core-die model by itself, all pins in the hands of the test.
`default_nettype none
module tb_nand #(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 10,
    parameter int TDL    = 8
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  [15:0]                 cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0]                 cfg_tprog, cfg_ters, cfg_rber,
    input  wire  [9:0]                  cfg_shift_pm, cfg_pfail_pm, cfg_stall_pm,
    input  wire  [2:0]                  cfg_shift_max,
    input  wire  [23:0]                 cfg_bad_page,
    input  wire                         cfg_use_mem,
    input  wire  [1:0]                  nc_valid,
    output logic [1:0]                  nc_ready,
    input  wire  [2:0]                  nc_op, nc_lvl,      // both channels see the same command
    input  wire  [PL_LG-1:0]            nc_plane,
    input  wire  [22-PL_LG:0]           nc_row,
    output logic [(1<<PL_LG)-1:0]       np_data, np_idle, np_fail,
    input  wire  [1:0]                  nd_valid,
    input  wire  [PL_LG-1:0]            nd_plane,
    input  wire  [4:0]                  nd_beat,
    input  wire                         nd_free,
    output logic [1:0]                  nq_valid,
    output logic [1151:0]               nq_data0, nq_data1,
    input  wire  [1:0]                  ni_valid,
    input  wire  [PL_LG-1:0]            ni_plane,
    input  wire  [4:0]                  ni_beat,
    input  wire  [1151:0]               ni_data,
    output logic [31:0]                 senses, opens,
    output logic [47:0]                 sense_ns
);
    // Registers start with random contents, so nothing counts before the first reset.
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    nand_model #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber, .cfg_shift_pm, .cfg_shift_max,
        .cfg_bad_page, .cfg_pfail_pm, .cfg_stall_pm, .cfg_use_mem,
        .nc_valid, .nc_ready, .nc_op({2{nc_op}}), .nc_plane({2{nc_plane}}), .nc_row({2{nc_row}}), .nc_lvl({2{nc_lvl}}),
        .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane({2{nd_plane}}), .nd_beat({2{nd_beat}}), .nd_free({2{nd_free}}),
        .nq_valid, .nq_data({nq_data1, nq_data0}),
        .ni_valid, .ni_plane({2{ni_plane}}), .ni_beat({2{ni_beat}}), .ni_data({2{ni_data}}), .senses, .opens, .sense_ns);
endmodule
`default_nettype wire
