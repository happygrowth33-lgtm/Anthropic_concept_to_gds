// npu_spine: the narrow column at the left of a channel strip. It brings the clock and the reset from the middle of the strip to every block and
// tells each segment of activations its number. In the layout every output has a cell of its own at its pin (NPU_KIT_CELLS), and the lines and
// branches in front of these cells are made such that the registers of all blocks tick at the same time, however deep their own trees are
// (flow/npu_spine_clock.tcl).
/* verilator lint_off SYNCASYNCNET */           // assertions in the blocks read their reset
`default_nettype none
module npu_spine (
    input  wire                 clk,
    input  wire                 rst_n,
    output logic [1:0][3:0]     ck_s, rn_s,     // [tile][segment]
    output logic [1:0]          ck_t,           // the tiles have their reset from npu_edge_a, npu_edge_b
    output logic                ck_a, rn_a,     // npu_edge_a
    output logic                ck_b, rn_b,     // npu_edge_b
    output logic                ck_m, rn_m,     // npu_mid_core
    output logic                ck_h, rn_h,     // npu_hbm_end
    output logic                ck_f, rn_f,     // npu_flash_end, at the upper end
    output logic [1:0][3:0][1:0] grp
);
    localparam logic [1:0][3:0][1:0] GRP = {2{8'b11_10_01_00}};
    // The reset begins at once and ends with a clock edge, up to 2.5 ns later at the ends of the strip than in the middle: every register has
    // four cycles for it, and the first word on a chain waits 16.
    logic [1:0]  q;
    logic [14:0] ck;
    logic [12:0] rn;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) q <= '0;
        else        q <= {q[0], 1'b1};
    assign {ck_s, ck_t, ck_a, ck_b, ck_m, ck_h, ck_f} = ck;
    assign {rn_s, rn_a, rn_b, rn_m, rn_h, rn_f}       = rn;
`ifdef NPU_KIT_CELLS
    for (genvar i = 0; i < 15; i++) begin : c  BUFx12f_ASAP7_75t_R u_leaf (.A(clk), .Y(ck[i])); end
    for (genvar i = 0; i < 13; i++) begin : r  BUFx12f_ASAP7_75t_R u_leaf (.A(q[1]), .Y(rn[i])); end
    for (genvar i = 0; i < 16; i++) begin : g
        if (GRP[i>>3][(i>>1)&3][i&1]) begin : one  TIEHIx1_ASAP7_75t_R u_leaf (.H(grp[i>>3][(i>>1)&3][i&1])); end
        else                          begin : zero TIELOx1_ASAP7_75t_R u_leaf (.L(grp[i>>3][(i>>1)&3][i&1])); end
    end
`else
    assign ck  = {15{clk}};
    assign rn  = {13{q[1]}};
    assign grp = GRP;
`endif
endmodule
`default_nettype wire
/* verilator lint_on SYNCASYNCNET */
