// hbm_ctrl_ram: hbm_ctrl with its RAMs.
//
// Per HBF channel: write buffer 2 x 128 x 2048 bits (64 KB), two return buffers of 2 x 16 x 2048
// bits (8 KB each).
`default_nettype none
module hbm_ctrl_ram
    import hbm_pkg::*;
#(
    parameter int N_PC  = 8,
    parameter int A_W   = 25,
    parameter int N_SID = 3,
    parameter int WB_LG = 7,
    parameter int RB_LG = 4,
    parameter int TAG_W = 5,
    localparam int DW   = 256 * N_PC
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire hbm_cfg_t       cfg,
    input  wire                 hw_valid,
    output logic                hw_ready,
    input  wire [A_W-1:0]       hw_addr,
    input  wire [DW-1:0]        hw_data,
    input  wire                 hr_valid,
    output logic                hr_ready,
    input  wire [A_W-1:0]       hr_addr,
    output logic                hd_valid,
    output logic [DW-1:0]       hd_data,
    input  wire                 kr_valid,
    output logic                kr_ready,
    input  wire [A_W-5:0]       kr_addr,
    input  wire [TAG_W-1:0]     kr_tag,
    input  wire [15:0]          kr_mask,
    output logic                kd_valid,
    output logic                kd_last,
    output logic [TAG_W-1:0]    kd_tag,
    output logic [3:0]          kd_word,
    output logic [DW-1:0]       kd_data,
    input  wire [2:0]           ph_nck,
    output logic                ph_col_v,
    output logic [1:0]          ph_col_p,
    output logic                ph_col_wr,
    output logic                ph_col_ap,
    output logic [PB_W-1:0]     ph_col_pb,
    output logic [COL_W-1:0]    ph_col_col,
    output logic [1:0]          ph_col_m,
    output logic                ph_row_v,
    output row_op_e             ph_row_op,
    output logic                ph_row_lane,
    output logic [PB_W-1:0]     ph_row_pb,
    output logic [ROW_W-1:0]    ph_row_row,
    output logic                ph_wd_v,
    output logic [2*DW-1:0]     ph_wd,
    input  wire                 ph_rd_v,
    input  wire [2*DW-1:0]      ph_rd,
    output hbm_stat_t           stat
);
    logic [1:0]         wb_we, rb_we, kb_we;
    logic [WB_LG-1:0]   wb_waddr, wb_raddr;
    logic [RB_LG-1:0]   rb_waddr, rb_raddr, kb_waddr, kb_raddr;
    logic               wb_re, rb_re, kb_re;
    logic [DW-1:0]      wb_wdata;
    logic [2*DW-1:0]    wb_rdata, rb_wdata, rb_rdata, kb_rdata;

    hbm_ctrl #(.N_PC(N_PC), .A_W(A_W), .N_SID(N_SID), .WB_LG(WB_LG), .RB_LG(RB_LG), .TAG_W(TAG_W)) u_ctrl (.*);

    for (genvar l = 0; l < 2; l++) begin : g_lane
        ram_1r1w #(.AW(WB_LG), .DW(DW)) u_wb (.clk, .we(wb_we[l]), .waddr(wb_waddr), .wdata(wb_wdata), .re(wb_re), .raddr(wb_raddr), .rdata(wb_rdata[l*DW +: DW]));
        ram_1r1w #(.AW(RB_LG), .DW(DW)) u_rb (.clk, .we(rb_we[l]), .waddr(rb_waddr), .wdata(rb_wdata[l*DW +: DW]), .re(rb_re), .raddr(rb_raddr), .rdata(rb_rdata[l*DW +: DW]));
        ram_1r1w #(.AW(RB_LG), .DW(DW)) u_kb (.clk, .we(kb_we[l]), .waddr(kb_waddr), .wdata(rb_wdata[l*DW +: DW]), .re(kb_re), .raddr(kb_raddr), .rdata(kb_rdata[l*DW +: DW]));
    end
endmodule
`default_nettype wire
