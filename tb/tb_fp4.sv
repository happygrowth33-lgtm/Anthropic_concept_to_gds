// The FP4 tile alone, driven beat by beat from cocotb.
`default_nettype none
module tb_fp4 #(parameter int ROWS = 8, parameter int XA_W = 11) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_s32,
    input  wire         seg_valid,
    output logic        seg_ready,
    input  wire  [7:0]  seg_tag,
    input  wire  [5:0]  seg_first, seg_groups,
    input  wire  [6:0]  seg_units, seg_tok,
    input  wire  [XA_W-1:0] seg_x,
    input  wire         x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0] x_addr,
    input  wire  [71:0] x_data,
    input  wire         w_valid,
    output logic        w_ready,
    input  wire  [2047:0] w_data,
    output logic        y_valid,
    output logic [7:0]  y_tag,
    output logic [5:0]  y_grp,
    output logic [6:0]  y_row,
    output logic [32*58-1:0] y_data
);
    mac_tile_fp4 #(.ROWS(ROWS), .XA_W(XA_W)) dut (.*);
endmodule
`default_nettype wire
