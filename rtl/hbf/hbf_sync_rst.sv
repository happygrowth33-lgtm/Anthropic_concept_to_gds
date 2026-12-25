// hbf_sync_rst: root of a reset domain in the clock domain of clk.
//
// arst_n starts the reset at once, also while clk stands still: for the power-up. srst_n starts it in step with clk:
// for all resets in operation, so that a memory word which is just being written is not torn and no register sees
// another one change at an odd moment. Either way it ends in step with clk.
//
// Every reset domain of the die has exactly one of these at its root.
`default_nettype none
module hbf_sync_rst (
    input  wire   clk,
    input  wire   arst_n,                       // both from flip-flops: no spikes
    input  wire   srst_n,                       // any clock; low for more than two cycles of clk
    output logic  rst_n
);
    logic s;
    hbf_sync_ff u_ff (.clk, .rst_n(arst_n), .d(srst_n), .q(s));     // in hbf_sync.sv
    always_ff @(posedge clk or negedge arst_n)
        if (!arst_n) rst_n <= 1'b0;
        else         rst_n <= s;                // a third one, because everything hangs on it
endmodule
`default_nettype wire
