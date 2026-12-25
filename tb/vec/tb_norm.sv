// norm_rope_unit (the unit with its memories), driven from cocotb.
`default_nettype none
module tb_norm #(
    parameter int AW = 10, parameter int GAW = 12, parameter int VW = 8, parameter int TAG_W = 8,
    parameter int POS_W = 20, parameter int FW = 36, parameter int BANK_LG = 3, parameter int Q_LG = 4
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  signed [5:0]   cfg_exp_i,
    input  wire                 gw_en,
    input  wire  [GAW-1:0]      gw_addr,
    input  wire  [127:0]        gw_data,
    input  wire                 fw_en,
    input  wire  [3:0]          fw_addr,
    input  wire  [2*FW-1:0]     fw_data,
    input  wire                 cmd_valid,
    output logic                cmd_ready,
    input  wire  [TAG_W-1:0]    cmd_tag,
    input  wire  [AW-1:0]       cmd_beats,
    input  wire  [VW-1:0]       cmd_vecs,
    input  wire                 cmd_bf16, cmd_plain, cmd_rope,
    input  wire  [POS_W-1:0]    cmd_pos,
    input  wire                 cmd_e4m3, cmd_fp4,
    input  wire  [GAW-1:0]      cmd_gain,
    input  wire                 cmd_gain_same,
    input  wire  [15:0]         cmd_deps,
    input  wire                 x_valid,
    output logic                x_ready,
    input  wire  [8*52-1:0]     x_data,
    output logic                y8_valid,
    input  wire                 y8_ready,
    output logic [TAG_W-1:0]    y8_tag,
    output logic                y8_last,
    output logic [63:0]         y8_data,
    output logic                y4_valid,
    input  wire                 y4_ready,
    output logic [TAG_W-1:0]    y4_tag,
    output logic                y4_last,
    output logic [71:0]         y4_data
);
    norm_rope_unit #(.AW(AW), .GAW(GAW), .VW(VW), .TAG_W(TAG_W), .POS_W(POS_W), .FW(FW), .BANK_LG(BANK_LG), .Q_LG(Q_LG)) dut (.*);
endmodule
`default_nettype wire
