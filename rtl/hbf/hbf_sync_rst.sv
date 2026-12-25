// hbf_sync_rst: root of a reset domain in the clock domain of clk.
//
// arst_n starts the reset at once, also while clk stands still: for the power-up. srst_n starts it in step with clk:
// for all resets in operation, so that a memory word which is just being written is not torn and no register sees
// another one change at an odd moment. Either way it ends in step with clk.
//
// Every reset domain of the die has exactly one of these at its root.
`default_nettype none
module hbf_sync_rst #(
    parameter int STAGES = 3
) (
    input  wire   clk,
    input  wire   arst_n,                       // both from flip-flops: no spikes
    input  wire   srst_n,                       // any clock; low for more than two cycles of clk
    output logic  rst_n
);
    logic [STAGES-2:0] s;
    logic              seen;                    // srst_n as the first flip-flop sees it
    always_ff @(posedge clk or negedge arst_n)
        if (!arst_n) {rst_n, s} <= '0;
        else         {rst_n, s} <= {s, seen};

`ifdef HBF_CDC_RANDOM
    logic held, chance;                         // as in hbf_sync
    always_ff @(posedge clk) begin
        held   <= srst_n ^ seen;
        chance <= 1'($urandom());
    end
    assign seen = srst_n ^ ((srst_n ^ s[0]) & chance & !held);
`else
    assign seen = srst_n;
`endif
endmodule
`default_nettype wire
