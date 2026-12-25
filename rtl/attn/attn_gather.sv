// attn_gather: joins the result wires of a few neighbouring rows, one register deep.
// At most one row delivers a sum, and at most one an accumulator word, per cycle.
`default_nettype none
module attn_gather import attn_pkg::*; #(parameter int N = 8) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [N-1:0]            y_v,        // sums that leave the tile
    input  wire  [N-1:0][Y_W-1:0]   y,
    input  wire  [N-1:0][AW_W-1:0]  dr,         // zero unless the row was asked
    output logic                    g_v,
    output logic [Y_W-1:0]          g_y,        // zero without g_v
    output logic [AW_W-1:0]         g_dr
);
    logic [Y_W-1:0]  yo;
    logic [AW_W-1:0] dro;
    always_comb begin
        yo  = '0;
        dro = '0;
        for (int i = 0; i < N; i++) begin
            yo  |= y[i] & {Y_W{y_v[i]}};
            dro |= dr[i];
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) g_v <= 1'b0;
        else        g_v <= |y_v;
    always_ff @(posedge clk) begin
        g_y  <= yo;
        g_dr <= dro;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one: assert property (@(posedge clk) disable iff (!rst_n) $onehot0(y_v));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
