// attn_spine: narrow column of the attention tile beside two groups of rows, one above the other: clock and reset for both. Every second column of
// the tile is mirrored top to bottom, and the pins of its groups stand at other heights: outputs [0] for a column as it is, [1] for a mirrored one.
/* verilator lint_off SYNCASYNCNET */           // assertions in the blocks read their reset
`default_nettype none
module attn_spine (
    input  wire         clk,
    input  wire         rst_n,
    output logic [1:0]  ck_u,             // upper group
    output logic [1:0]  rn_u,
    output logic [1:0]  ck_l,              // lower group
    output logic [1:0]  rn_l
);
`ifdef NPU_KIT_CELLS
    logic [3:0] ck, rn;
    for (genvar i = 0; i < 4; i++) begin : c  BUFx12f_ASAP7_75t_R u_leaf (.A(clk), .Y(ck[i])); end
    for (genvar i = 0; i < 4; i++) begin : r  BUFx12f_ASAP7_75t_R u_leaf (.A(rst_n), .Y(rn[i])); end
    assign {ck_u, ck_l} = ck;
    assign {rn_u, rn_l} = rn;
`else
    assign {ck_u, ck_l} = {4{clk}};
    assign {rn_u, rn_l} = {4{rst_n}};
`endif
endmodule
`default_nettype wire
/* verilator lint_on SYNCASYNCNET */
