// hbf_tap: one register for signals that many places need, close to one of them. Synthesis keeps the module, so it cannot
// make one register out of several that hold the same.
`default_nettype none
(* keep_hierarchy *)
module hbf_tap #(
    parameter int W = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q                   // 0 after a reset
);
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) q <= '0; else q <= d;
endmodule
`default_nettype wire
