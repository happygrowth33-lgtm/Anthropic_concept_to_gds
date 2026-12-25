// hbf_link_fifo: a FIFO in a two-port memory.
//
// The output register of the memory holds the word on offer, so no multiplexer
// follows the memory; a word is on offer two cycles after it was pushed. Nothing
// here looks for a full FIFO: the credits of the link never let more than 2**AW
// words in.
`default_nettype none
module hbf_link_fifo #(
    parameter int AW = 4,
    parameter int DW = 8
) (
    input  wire           clk,
    input  wire           rst_n,
    input  wire           we,                   // store the word,
    input  wire           push,                 // and keep it (may come late; only together with we)
    input  wire  [DW-1:0] din,
    output logic          valid,
    input  wire           pop,
    output logic [DW-1:0] dout,
    input  wire           stop,                 // offer no further word
    output logic          fetch                 // a word leaves the memory: its place is free
);
    logic [AW:0] wp, rp;
    assign fetch = (pop || !valid) && wp != rp && !stop;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp    <= '0;
            rp    <= '0;
            valid <= 1'b0;
        end else begin
            if (push)  wp <= wp + 1'b1;
            if (fetch) rp <= rp + 1'b1;
            if (pop || !valid) valid <= fetch;
        end

    ram_1r1w #(.AW(AW), .DW(DW)) u_ram (.clk, .we, .waddr(wp[AW-1:0]), .wdata(din), .re(fetch), .raddr(rp[AW-1:0]), .rdata(dout));

`ifndef SYNTHESIS
    a_full:  assert property (@(posedge clk) disable iff (!rst_n) push |-> we && (AW+1)'(wp - rp) != (AW+1)'(1 << AW));
    a_empty: assert property (@(posedge clk) disable iff (!rst_n) pop |-> valid);
`endif
endmodule
`default_nettype wire
