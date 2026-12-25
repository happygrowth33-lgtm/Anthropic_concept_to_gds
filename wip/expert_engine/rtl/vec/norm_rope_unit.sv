// norm_rope_unit: norm_rope_q8 with its four memories.
`default_nettype none
module norm_rope_unit #(
    parameter int AW      = 10,
    parameter int GAW     = 12,
    parameter int VW      = 8,
    parameter int TAG_W   = 8,
    parameter int POS_W   = 20,
    parameter int FW      = 36,
    parameter int BANK_LG = 3,
    parameter int Q_LG    = 4
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,
    // loading of gains and frequencies
    input  wire                     gw_en,
    input  wire  [GAW-1:0]          gw_addr,
    input  wire  [127:0]            gw_data,
    input  wire                     fw_en,
    input  wire  [3:0]              fw_addr,
    input  wire  [2*FW-1:0]         fw_data,        // pairs 2a and 2a+1
    input  wire                     cmd_valid,
    output logic                    cmd_ready,
    input  wire  [TAG_W-1:0]        cmd_tag,
    input  wire  [AW-1:0]           cmd_beats,
    input  wire  [VW-1:0]           cmd_vecs,
    input  wire                     cmd_bf16,
    input  wire                     cmd_plain,
    input  wire                     cmd_rope,
    input  wire  [POS_W-1:0]        cmd_pos,
    input  wire                     cmd_e4m3,
    input  wire                     cmd_fp4,
    input  wire  [GAW-1:0]          cmd_gain,
    input  wire                     cmd_gain_same,
    input  wire  [15:0]             cmd_deps,
    input  wire                     x_valid,
    output logic                    x_ready,
    input  wire  [7:0][51:0]        x_data,
    output logic                    y8_valid,
    input  wire                     y8_ready,
    output logic [TAG_W-1:0]        y8_tag,
    output logic                    y8_last,
    output logic [63:0]             y8_data,
    output logic                    y4_valid,
    input  wire                     y4_ready,
    output logic [TAG_W-1:0]        y4_tag,
    output logic                    y4_last,
    output logic [71:0]             y4_data
);
    logic                   b_we, b_re, g_re, f_re, a_we, a_re;
    logic [AW-1:0]          b_waddr, b_raddr;
    logic [159:0]           b_wdata, b_rdata;
    logic [GAW-1:0]         g_raddr;
    logic [127:0]           g_rdata;
    logic [111:0]           a_wdata, a_rdata;
    logic [3:0]             f_addr;
    logic [2*FW-1:0]        f_data;
    logic [BANK_LG+2:0]     a_waddr, a_raddr;
    norm_rope_q8 #(.AW(AW), .GAW(GAW), .VW(VW), .TAG_W(TAG_W), .POS_W(POS_W), .FW(FW), .BANK_LG(BANK_LG), .Q_LG(Q_LG)) u_core (.*);
    ram_1r1w #(.AW(AW), .DW(160)) u_buf (.clk, .we(b_we), .waddr(b_waddr), .wdata(b_wdata), .re(b_re), .raddr(b_raddr), .rdata(b_rdata));
    ram_1r1w #(.AW(GAW), .DW(128)) u_gain (.clk, .we(gw_en), .waddr(gw_addr), .wdata(gw_data), .re(g_re), .raddr(g_raddr), .rdata(g_rdata));
    ram_1r1w #(.AW(4), .DW(2*FW)) u_freq (.clk, .we(fw_en), .waddr(fw_addr), .wdata(fw_data), .re(f_re), .raddr(f_addr), .rdata(f_data));
    ram_1r1w #(.AW(BANK_LG+3), .DW(112)) u_ang (.clk, .we(a_we), .waddr(a_waddr), .wdata(a_wdata), .re(a_re), .raddr(a_raddr), .rdata(a_rdata));
endmodule
`default_nettype wire
