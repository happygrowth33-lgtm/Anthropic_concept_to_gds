// attn_trunk: narrow row along the upper edge of the attention tile. It brings clock and reset to the columns (attn_spine) and to the head and
// takes the sums of the other result ports over the columns between them and the head, with a register at each end.
// In the layout every output has a cell of its own at its pin (NPU_KIT_CELLS); the lines in front of them are made such that all registers of the
// tile tick at the same time (flow/attn_trunk_clock.tcl).
/* verilator lint_off SYNCASYNCNET */           // assertions in the blocks read their reset
`default_nettype none
module attn_trunk import attn_pkg::*; #(
    parameter int NC = 8,                       // columns
    parameter int NF = 1                        // result ports whose first group is not the one beside the head
) (
    input  wire                     clk,
    input  wire                     rst_n,
    output logic [NC-1:0]           ck_c, // columns
    output logic [NC-1:0]           rn_c,
    output logic                    ck_h, // head
    output logic                    rn_h,
    input  wire  [NF-1:0]           g_v_i,
    input  wire  [NF-1:0][Y_W-1:0]  g_y_i,
    output logic [NF-1:0]           g_v_o,
    output logic [NF-1:0][Y_W-1:0]  g_y_o,
    output logic [AW_W+Y_W+1:0]     zero        // for the last group, behind which there is none
);
    // The reset begins at once and ends with a clock edge; every register has four cycles for it.
    logic [1:0]              q;
    logic [NF-1:0]           v;
    logic [NF-1:0][Y_W-1:0]  y;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) q <= '0;
        else        q <= {q[0], 1'b1};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {g_v_o, v} <= '0;
        else        {g_v_o, v} <= {v, g_v_i};
    always_ff @(posedge clk) {g_y_o, y} <= {y, g_y_i};
`ifdef NPU_KIT_CELLS
    logic [NC:0] ck, rn;
    for (genvar i = 0; i <= NC; i++) begin : c  BUFx12f_ASAP7_75t_R u_leaf (.A(clk), .Y(ck[i])); end
    for (genvar i = 0; i <= NC; i++) begin : r  BUFx12f_ASAP7_75t_R u_leaf (.A(q[1]), .Y(rn[i])); end
    for (genvar i = 0; i < AW_W + Y_W + 2; i++) begin : z  TIELOx1_ASAP7_75t_R u_leaf (.L(zero[i])); end
    assign {ck_h, ck_c} = ck;
    assign {rn_h, rn_c} = rn;
`else
    assign zero         = '0;
    assign {ck_h, ck_c} = {(NC + 1){clk}};
    assign {rn_h, rn_c} = {(NC + 1){q[1] && rst_n}};   // rst_n for the first moment of a simulation only, before anything has cleared q
`endif
endmodule
`default_nettype wire
/* verilator lint_on SYNCASYNCNET */
