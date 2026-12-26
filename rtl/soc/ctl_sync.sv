// ctl_sync: two registers for levels that come from another clock; a bundle must not be read as one number unless its bits change one at a time.
`default_nettype none
module ctl_sync #(
    parameter int W = 1
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire  [W-1:0] d,
    output logic [W-1:0] q
);
    logic [W-1:0] m;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, m} <= '0;
        else        {q, m} <= {m, d};
endmodule
`default_nettype wire
