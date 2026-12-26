// whole_block: the controller of before behind the ports of today (simulation only).
//
// It reads the whole block of 4 KiB and lets through the words that were asked for. That is a first
// stand-in for the benches and the measure for the gain: same requests, same answers, old commands.
// The rest of a block still comes when its tag is used again, so a tag can have two masks; the blocks
// of one tag come back in the order of their requests, because the second one is asked for later.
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
    old_hbm_pkg::hbm_cfg_t      o_cfg;
    old_hbm_pkg::hbm_stat_t     o_stat;
    old_hbm_pkg::row_op_e       o_op;
    logic                       o_v, o_last;
    assign o_cfg     = old_cfg::to_old(cfg);
    assign stat      = old_cfg::to_new(o_stat);
    assign ph_row_op = row_op_e'(o_op);
    old_hbm_ctrl_ram #(.N_PC(N_PC), .A_W(A_W), .N_SID(N_SID), .WB_LG(WB_LG), .RB_LG(RB_LG), .TAG_W(TAG_W)) u_old (
        .cfg(o_cfg), .stat(o_stat), .ph_row_op(o_op), .kd_valid(o_v), .kd_last(o_last), .*);

    logic [15:0]    mask [1 << TAG_W][2];
    logic           wp [1 << TAG_W], rp [1 << TAG_W];
    logic [15:0]    m;
    assign m        = mask[kd_tag][rp[kd_tag]] >> kd_word;
    assign kd_valid = o_v && m[0];
    assign kd_last  = m[15:1] == '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            kd_word <= '0;
            for (int i = 0; i < 1 << TAG_W; i++) begin
                wp[i] <= 1'b0;
                rp[i] <= 1'b0;
            end
        end else begin
            if (o_v) kd_word <= kd_word + 1'b1;
            if (o_v && o_last) rp[kd_tag] <= !rp[kd_tag];
            if (kr_valid && kr_ready) begin
                mask[kr_tag][wp[kr_tag]] <= kr_mask;
                wp[kr_tag] <= !wp[kr_tag];
            end
        end
endmodule
`default_nettype wire
