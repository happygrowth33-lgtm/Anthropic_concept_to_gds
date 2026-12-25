// block_topk, driven from cocotb; the score ports flattened to one name each.
`default_nettype none
module tb_topk #(
    parameter int K = 128, parameter int BN_W = 16, parameter int TAG_W = 8, parameter int Q_LG = 5
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,
    input  wire                     q_valid,
    output logic                    q_ready,
    input  wire  [TAG_W-1:0]        q_tag,
    input  wire  [BN_W-1:0]         q_block,
    input  wire  [4:0]              q_len,
    input  wire  [$clog2(K)-1:0]    q_local,
    input  wire                     s0_valid, s1_valid,
    output logic                    s0_ready, s1_ready,
    input  wire  [32*58-1:0]        s0_data, s1_data,
    output logic                    b_valid,
    input  wire                     b_ready,
    output logic [TAG_W-1:0]        b_tag,
    output logic [15:0]             b_score,
    output logic [BN_W-1:0]         b_block,
    output logic [4:0]              b_len,
    output logic                    b_last
);
    block_topk #(.K(K), .BN_W(BN_W), .TAG_W(TAG_W), .Q_LG(Q_LG)) dut (
        .s_valid({s1_valid, s0_valid}), .s_ready({s1_ready, s0_ready}), .s_data({s1_data, s0_data}), .*);
endmodule
`default_nettype wire
