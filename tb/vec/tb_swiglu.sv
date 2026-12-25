// swiglu_q4 alone, driven from cocotb.
`default_nettype none
module tb_swiglu #(parameter int SB_W = 21, parameter int Q_LG = 5) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  signed [5:0]   cfg_exp_i, cfg_exp_o,
    input  wire                 y_valid,
    output logic                y_ready,
    input  wire  [SB_W-1:0]     y_side,
    input  wire  [32*58-1:0]    y_data,
    output logic                x_valid,
    input  wire                 x_ready,
    output logic [SB_W-1:0]     x_side,
    output logic [71:0]         x_data
);
    swiglu_q4 #(.SB_W(SB_W), .Q_LG(Q_LG)) dut (.*);
endmodule
`default_nettype wire
