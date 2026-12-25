// hbf_fifo: first in, first out, in flip-flops. Both sides see registered state only.
`default_nettype none
module hbf_fifo #(
    parameter int W  = 8,
    parameter int LG = 1                        // 2**LG entries
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             i_valid,
    output logic            i_ready,
    input  wire  [W-1:0]    i_data,
    output logic            o_valid,
    input  wire             o_ready,
    output logic [W-1:0]    o_data
);
    logic [W-1:0] mem [1 << LG];
    logic [LG:0]  wp, rp;                       // one bit more than the address: full and empty differ
    assign i_ready = wp != {~rp[LG], rp[LG-1:0]};
    assign o_valid = wp != rp;
    assign o_data  = mem[rp[LG-1:0]];

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp <= '0;
            rp <= '0;
        end else begin
            if (i_valid && i_ready) wp <= wp + 1'b1;
            if (o_valid && o_ready) rp <= rp + 1'b1;
        end
    always_ff @(posedge clk) if (i_valid && i_ready) mem[wp[LG-1:0]] <= i_data;
endmodule
`default_nettype wire
