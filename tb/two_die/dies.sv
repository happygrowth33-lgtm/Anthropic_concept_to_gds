// two_dies: the core dies of one channel, the model tb/hbf_boot/nand_full.sv, with the times and errors that the test wants.
// The core dies do not see a reset of the base die: a command that waits at their pins at that moment stays until it is taken (as in
// tb/hbf_die/dies_real.sv).
`default_nettype none
module two_dies #(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 4,
    parameter int NBLK   = 7,                   // physical blocks of a plane
    parameter int MEM_LG = 14                   // 64-byte words of the file +mem=
) (
    input  wire                         clk,
    input  wire                         power,
    input  wire                         cfg_full,   // word n of the array at the start: word n modulo 2**MEM_LG of the file; 0: a new device
    input  wire  [15:0]                 cfg_tr,
    input  wire  [31:0]                 cfg_tprog, cfg_ters, cfg_rber,
    input  wire  [9:0]                  cfg_shift_pm, cfg_stall_pm,
    input  wire  [1:0]                  nc_valid,
    output logic [1:0]                  nc_ready,
    input  wire  [1:0][2:0]             nc_op, nc_lvl,
    input  wire  [1:0][PL_LG-1:0]       nc_plane,
    input  wire  [1:0][6+BLK_LG:0]      nc_row,
    output logic [1:0]                  nr_ready,
    output logic [(1<<PL_LG)-1:0]       np_data, np_idle, np_fail,
    input  wire  [1:0]                  nd_valid, nd_free,
    input  wire  [1:0][PL_LG-1:0]       nd_plane,
    input  wire  [1:0][4:0]             nd_beat,
    output logic [1:0]                  nq_valid,
    output logic [1:0][1151:0]          nq_data,
    input  wire  [1:0]                  ni_valid,
    input  wire  [1:0][PL_LG-1:0]       ni_plane,
    input  wire  [1:0][4:0]             ni_beat,
    input  wire  [1:0][1151:0]          ni_data,
    output logic [31:0]                 senses
);
    localparam int C_W = 6 + PL_LG + 7 + BLK_LG;
    logic [1:0]             m_valid, m_ready, h_valid;
    logic [1:0][C_W-1:0]    cmd, m_cmd, h_cmd;
    logic [1:0][2:0]        m_op, m_lvl;
    logic [1:0][PL_LG-1:0]  m_plane;
    logic [1:0][6+BLK_LG:0] m_row;
    initial h_valid = '0;
    for (genvar i = 0; i < 2; i++) begin : hold
        assign cmd[i]      = {nc_op[i], nc_lvl[i], nc_plane[i], nc_row[i]};
        assign m_cmd[i]    = h_valid[i] ? h_cmd[i] : cmd[i];
        assign m_valid[i]  = nc_valid[i] || h_valid[i];
        assign nc_ready[i] = m_ready[i] && (!h_valid[i] || cmd[i] == h_cmd[i]);
        assign {m_op[i], m_lvl[i], m_plane[i], m_row[i]} = m_cmd[i];
        always @(posedge clk) begin
            h_valid[i] <= power && m_valid[i] && !m_ready[i];
            h_cmd[i]   <= m_cmd[i];
        end
    end
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(8), .NBLK(NBLK), .MEM_LG(MEM_LG), .SCR(1)) u_nand (
        .clk, .rst_n(power), .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_tprog, .cfg_ters, .cfg_rber,
        .cfg_shift_pm, .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm(10'd0), .cfg_stall_pm, .cfg_use_mem(1'b1), .cfg_new(!cfg_full),
        .cfg_fbad_pm(10'd0), .cfg_trst_up(32'd200), .cfg_trst(32'd200), .bk_valid(1'b0), .bk_op(3'd0), .bk_page('0), .bk_beat('0),
        .bk_data('0), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid(m_valid), .nc_ready(m_ready), .nc_op(m_op), .nc_plane(m_plane), .nc_row(m_row), .nc_lvl(m_lvl),
        .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .senses, .opens(), .sense_ns());
endmodule
`default_nettype wire
