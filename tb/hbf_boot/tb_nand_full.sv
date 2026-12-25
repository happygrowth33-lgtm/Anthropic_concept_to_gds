// nand_full by itself with the pins of tb/hbf/tb_nand.sv, so that tb/hbf/test_nand.py runs on it
// as it is (6 or 7 for PL_LG: rows of that test need them), and with the new pins for test_nand_full.py.
`default_nettype none
module tb_nand_full
    import hbf_mgt_pkg::PB_W;
#(
    parameter int PL_LG  = 6,
    parameter int BLK_LG = 10,
    parameter int TDL    = 8,
    parameter int NBLK   = 1 << PB_W,
    parameter bit SCR    = 0,
    parameter bit TIED   = 0                    // 1: every new input of the model at 0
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
    output logic [47:0]                 sense_ns,
    // new; test_nand.py leaves them alone
    input  wire                         cfg_new,
    input  wire  [9:0]                  cfg_fbad_pm,
    input  wire  [31:0]                 cfg_trst_up, cfg_trst,
    input  wire                         bk_valid,
    input  wire  [2:0]                  bk_op,
    input  wire  [31:0]                 bk_page,
    input  wire  [4:0]                  bk_beat,
    input  wire  [1151:0]               bk_data,
    output logic [1151:0]               bk_q,
    output logic [15:0]                 bk_next,
    output logic [1:0]                  nr_ready
);
    // Registers start with random contents, so nothing counts before the first reset.
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL), .NBLK(NBLK), .SCR(SCR)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber, .cfg_shift_pm, .cfg_shift_max,
        .cfg_bad_page, .cfg_pfail_pm, .cfg_stall_pm, .cfg_use_mem,
        .cfg_new(cfg_new && !TIED), .cfg_fbad_pm(TIED ? '0 : cfg_fbad_pm), .cfg_trst_up(TIED ? '0 : cfg_trst_up),
        .cfg_trst(TIED ? '0 : cfg_trst), .bk_valid(bk_valid && !TIED), .bk_op(TIED ? '0 : bk_op),
        .bk_page(TIED ? '0 : (PB_W+BLK_LG+PL_LG)'(bk_page)), .bk_beat(TIED ? '0 : bk_beat), .bk_data(TIED ? '0 : bk_data),
        .bk_q, .bk_next, .nr_ready,
        .nc_valid, .nc_ready, .nc_op({2{nc_op}}), .nc_plane({2{nc_plane}}), .nc_row({2{(PB_W+BLK_LG)'(nc_row)}}), .nc_lvl({2{nc_lvl}}),
        .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane({2{nd_plane}}), .nd_beat({2{nd_beat}}), .nd_free({2{nd_free}}),
        .nq_valid, .nq_data({nq_data1, nq_data0}),
        .ni_valid, .ni_plane({2{ni_plane}}), .ni_beat({2{ni_beat}}), .ni_data({2{ni_data}}), .senses, .opens, .sense_ns);
endmodule
`default_nettype wire
