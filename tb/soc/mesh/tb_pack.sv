// beat_pack and beat_unpack with a pipe of any length between them, kept in pack.cpp.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_pack #(parameter int W = 256, parameter int SB = 6) (
    input  wire              clk, rst_n,
    input  wire              i_valid,
    output wire              i_ready,
    input  wire  [W-1:0]     i_d,
    input  wire  [SB-1:0]    i_s,
    output logic             b_valid,
    input  wire              b_ready,
    output logic             b_first,
    output logic [W*7/8-1:0] b_d,
    output logic [SB-1:0]    b_s,
    input  wire              u_valid,
    input  wire              u_first,
    input  wire  [W*7/8-1:0] u_d,
    input  wire  [SB-1:0]    u_s,
    output logic             o_valid,
    output logic [W-1:0]     o_d,
    output logic [SB-1:0]    o_s
);
    timeunit 1ps;
    timeprecision 1ps;
    beat_pack   #(.W(W), .SB(SB)) u_pack   (.clk, .rst_n, .i_valid, .i_ready, .i_d, .i_s,
                                          .o_valid(b_valid), .o_ready(b_ready), .o_first(b_first), .o_d(b_d), .o_s(b_s));
    beat_unpack #(.W(W), .SB(SB)) u_unpack (.clk, .rst_n, .i_valid(u_valid), .i_first(u_first), .i_d(u_d), .i_s(u_s), .o_valid, .o_d, .o_s);
endmodule
`default_nettype wire
