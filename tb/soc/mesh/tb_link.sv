// Two ends of one link, nothing between them: all wires go through link.cpp, which gives each its own delay. Side 0 and side 1 have their own clocks.
// KIND 0: ss_port (touching tiles), 1: gray_port with REPS stations on each way (long links, clocks may differ).
`default_nettype none
/* verilator lint_off SYNCASYNCNET */                      // rst_n also stands in the `disable iff` of the assertions
module tb_link #(
    parameter int KIND = 0, parameter int W = 96, parameter int HW = 32, parameter int DEPTH = 12, parameter int OQ = 4, parameter int RING = 6,
    parameter int AGE_PS = 1240, parameter int LGD = 4, parameter int REPS = 0
) (
    input  wire  [1:0]          clk, rst_ni,               // reset from anywhere, released in step with the clock as inside a tile
    output wire  [1:0]          rst_no,
    input  wire  [1:0]          t_valid,
    output logic [1:0]          t_ready,
    input  wire  [1:0][W-1:0]   t_d,
    output logic [1:0]          a_valid,
    output logic [1:0][HW-1:0]  a_h,
    output logic [1:0]          r_valid,
    input  wire  [1:0]          r_pop,
    output logic [1:0][W-1:0]   r_d,
    output logic [1:0]          lo_clk, lo_v, lo_cr,
    output logic [1:0][W-1:0]   lo_d,
    input  wire  [1:0]          li_clk, li_v, li_cr,
    input  wire  [1:0][W-1:0]   li_d,
    input  wire  [1:0][2:0]     start,
    input  wire  [1:0]          rep_rst_n,                 // reset of the stations on the way to side 0 and to side 1
    output logic [1:0][7:0]     stat
);
    timeunit 1ps;
    timeprecision 1ps;
    for (genvar s = 0; s < 2; s++) begin : g_side
        soc_rst u_rst (.clk(clk[s]), .rst_ni(rst_ni[s]), .rst_no(rst_no[s]));
        if (KIND == 0) begin : g_ss
            wire unused = &{1'b0, rep_rst_n[s]};
            ss_port #(.W(W), .HW(HW), .DEPTH(DEPTH), .OQ(OQ), .RING(RING), .AGE_PS(AGE_PS)) u_port (
                .clk(clk[s]), .rst_n(rst_no[s]), .t_valid(t_valid[s]), .t_ready(t_ready[s]), .t_d(t_d[s]),
                .a_valid(a_valid[s]), .a_h(a_h[s]), .r_valid(r_valid[s]), .r_pop(r_pop[s]), .r_d(r_d[s]),
                .lo_clk(lo_clk[s]), .lo_v(lo_v[s]), .lo_cr(lo_cr[s]), .lo_d(lo_d[s]),
                .li_clk(li_clk[s]), .li_v(li_v[s]), .li_cr(li_cr[s]), .li_d(li_d[s]), .start(start[s]), .stat(stat[s]));
        end else begin : g_gray
            wire [REPS:0]        c_clk, c_v, c_cr;
            wire [REPS:0][W-1:0] c_d;
            assign c_clk[0] = li_clk[s];
            assign c_v[0]   = li_v[s];
            assign c_cr[0]  = li_cr[s];
            assign c_d[0]   = li_d[s];
            for (genvar k = 0; k < REPS; k++) begin : g_rep
                link_rep #(.W(W)) u_rep (.rst_ni(rep_rst_n[s]), .ci_clk(c_clk[k]), .ci_v(c_v[k]), .ci_cr(c_cr[k]), .ci_d(c_d[k]),
                                         .co_clk(c_clk[k+1]), .co_v(c_v[k+1]), .co_cr(c_cr[k+1]), .co_d(c_d[k+1]));
            end
            gray_port #(.W(W), .HW(HW), .LGD(LGD)) u_port (
                .clk(clk[s]), .rst_n(rst_no[s]), .t_valid(t_valid[s]), .t_ready(t_ready[s]), .t_d(t_d[s]),
                .a_valid(a_valid[s]), .a_h(a_h[s]), .r_valid(r_valid[s]), .r_pop(r_pop[s]), .r_d(r_d[s]),
                .lo_clk(lo_clk[s]), .lo_v(lo_v[s]), .lo_cr(lo_cr[s]), .lo_d(lo_d[s]),
                .li_clk(c_clk[REPS]), .li_v(c_v[REPS]), .li_cr(c_cr[REPS]), .li_d(c_d[REPS]), .stat(stat[s]));
            wire unused = &{1'b0, start[s]};
        end
    end
endmodule
`default_nettype wire
