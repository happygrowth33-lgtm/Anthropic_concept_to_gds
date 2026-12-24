// noc_wire: a bus of W bits from the left edge of a long, narrow block to the right edge,
// with a register at both ends. Laid out only to measure what moving a bit over the die
// costs: the difference between two lengths is wire and repeaters, without the registers.
`default_nettype none
module noc_wire #(
    parameter int W = 128
) (
    input  wire          clk,
    input  wire  [W-1:0] d_i,
    output logic [W-1:0] d_o
);
    logic [W-1:0] a;
    always_ff @(posedge clk) begin
        a   <= d_i;
        d_o <= a;
    end
endmodule
`default_nettype wire
