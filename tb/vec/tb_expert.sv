// One FP4 tile and swiglu_q4 in a ring: the sums of the gate+up part go through the activation
// function straight back into the activation RAM, where the down part finds them.
`default_nettype none
module tb_expert #(
    parameter int ROWS = 4, parameter int XA_W = 6,
    localparam int R_W = $clog2(ROWS)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  signed [5:0]   cfg_exp_i, cfg_exp_o,
    input  wire  [XA_W-1:0]     cfg_down,       // where the activations of the down part start
    input  wire                 seg_valid,
    output logic                seg_ready,
    input  wire  [7:0]          seg_tag,        // bit 0: down part
    input  wire  [5:0]          seg_groups,
    input  wire  [6:0]          seg_units, seg_tok,
    input  wire  [XA_W-1:0]     seg_x,
    input  wire                 b_we,           // activations of the gate+up part, from the bench
    input  wire  [R_W-1:0]      b_row,
    input  wire  [XA_W-1:0]     b_addr,
    input  wire  [71:0]         b_data,
    input  wire                 w_valid,
    output logic                w_ready,
    input  wire  [2047:0]       w_data,
    output logic                q_valid,        // activation word on its way back
    output logic [7:0]          q_tag,
    output logic [5:0]          q_grp,
    output logic [6:0]          q_row,
    output logic [71:0]         q_data,
    output logic                d_valid,        // sums of the down part
    output logic [7:0]          d_tag,
    output logic [5:0]          d_grp,
    output logic [6:0]          d_row,
    output logic [32*58-1:0]    d_data
);
    logic                       y_valid, y_ready;
    logic [3:0][7:0][57:0]      y_data;
    mac_tile_fp4 #(.ROWS(ROWS), .XA_W(XA_W)) u_tile (
`ifdef TILE_HAS_S32
        .cfg_s32(1'b0),                             // one scale per 16 weights
`endif
        .clk, .rst_n, .seg_valid, .seg_ready, .seg_tag, .seg_first(6'd0), .seg_groups, .seg_units, .seg_x, .seg_tok,
        .x_we(b_we || q_valid), .x_row(q_valid ? R_W'(q_row) : b_row), .x_addr(q_valid ? cfg_down + XA_W'(q_grp) : b_addr),
        .x_data(q_valid ? q_data : b_data), .w_valid, .w_ready, .w_data,
        .y_valid, .y_tag(d_tag), .y_grp(d_grp), .y_row(d_row), .y_data);
    assign d_valid = y_valid && d_tag[0];
    assign d_data  = y_data;
    swiglu_q4 u_act (
        .clk, .rst_n, .cfg_exp_i, .cfg_exp_o, .y_valid(y_valid && !d_tag[0]), .y_ready, .y_side({d_tag, d_grp, d_row}), .y_data,
        .x_valid(q_valid), .x_ready(1'b1), .x_side({q_tag, q_grp, q_row}), .x_data(q_data));
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) y_valid && !d_tag[0] |-> y_ready);     // the tile cannot wait
    a_port: assert property (@(posedge clk) disable iff (!rst_n) !(q_valid && b_we));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
