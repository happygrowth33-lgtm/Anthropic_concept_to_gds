// router_unit (router_top4, expert_lists and their memories), driven from cocotb. The choices
// on their way from one to the other are shown as well.
`default_nettype none
module tb_router #(
    parameter int EXPERTS = 384, parameter int TOK_W = 10, parameter int ROWS = 32,
    localparam int E_W = $clog2(EXPERTS)
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  signed [5:0]           cfg_exp_i,
    input  wire                         cfg_bf16,
    input  wire  [E_W-1:0]              cfg_first, cfg_last,
    input  wire                         bw_en,
    input  wire  [E_W-4:0]              bw_addr,
    input  wire  [8*24-1:0]             bw_data,
    input  wire                         l_valid,
    output logic                        l_ready,
    input  wire  [8*52-1:0]             l_data,
    input  wire                         l_last,
    output logic                        c_valid,        // a choice moves from the router to the lists
    output logic [TOK_W-1:0]            c_token,
    output logic [1:0]                  c_slot,
    output logic [E_W-1:0]              c_expert,
    output logic [15:0]                 c_gate,
    output logic                        c_last,
    output logic                        t_valid,
    input  wire                         t_ready,
    output logic [E_W-1:0]              t_expert,
    output logic                        t_none,
    output logic [$clog2(ROWS)-1:0]     t_row,
    output logic [TOK_W-1:0]            t_token,
    output logic [15:0]                 t_gate,
    output logic                        t_last, t_more, t_end
);
    router_unit #(.EXPERTS(EXPERTS), .TOK_W(TOK_W), .ROWS(ROWS)) dut (.*);
    assign c_valid = dut.r_valid && dut.r_ready;
    assign {c_token, c_slot, c_expert, c_gate, c_last} = {dut.r_token, dut.r_slot, dut.r_expert, dut.r_gate, dut.r_last};
endmodule
`default_nettype wire
