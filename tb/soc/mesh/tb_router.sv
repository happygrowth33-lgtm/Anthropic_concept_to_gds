// The router alone. The input queues that lie in the ports of a tile are kept in router.cpp: i_new with a header, one cycle later the word can be read on i_d.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_router #(
    parameter int PLANE = 0, parameter int W = 68 + 64, parameter int HW = 68, parameter int DEPTH = 12,
    parameter int Y_MID = 6, parameter int TURN_N = 5, parameter int TURN_S = 7
) (
    input  wire                  clk, rst_n,
    input  wire  [3:0]           x,
    input  wire  [4:0]           y,
    input  wire  [4:0]           i_new,
    input  wire  [4:0][HW-1:0]   i_h,
    output logic [4:0]           i_pop,
    input  wire  [4:0][W-1:0]    i_d,
    output logic [4:0]           o_valid,
    input  wire  [4:0]           o_ready,
    output logic [4:0][W-1:0]    o_d,
    output logic [4:0][31:0]     cnt_sent, cnt_blocked
);
    timeunit 1ps;
    timeprecision 1ps;
    mesh_router #(.PLANE(PLANE), .W(W), .DEPTH(DEPTH), .Y_MID(Y_MID), .TURN_N(TURN_N), .TURN_S(TURN_S)) u (
        .clk, .rst_n, .x, .y, .i_new, .i_h, .i_pop, .i_d, .o_valid, .o_ready, .o_d, .cnt_sent, .cnt_blocked);
endmodule
`default_nettype wire
