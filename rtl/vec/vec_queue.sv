// vec_queue: the words at the end of a pipeline that never stops.
//
// A word gets its place when it enters the pipeline (take), not when it arrives here (put),
// so the pipeline needs no stall wires and "room" comes from a register. With 2**LG places
// the unit runs at full rate as long as its latency plus three is at most 2**LG.
`default_nettype none
module vec_queue #(
    parameter int W  = 72,
    parameter int LG = 5
) (
    input  wire          clk,
    input  wire          rst_n,
    output logic         room,                  // a word may enter the pipeline
    input  wire          take,
    input  wire          put,
    input  wire  [W-1:0] d,
    output logic         valid,
    input  wire          ready,
    output logic [W-1:0] q
);
    logic [(1<<LG)-1:0][W-1:0] mem;
    logic [LG-1:0] wp, rp;
    logic [LG:0]   n, free;                     // words here, places not yet given away
    logic          pull;
    assign pull = n != '0 && (!valid || ready);
    assign room = free != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp    <= '0;
            rp    <= '0;
            n     <= '0;
            free  <= (LG+1)'(1 << LG);
            valid <= 1'b0;
        end else begin
            if (put)  wp <= wp + 1'b1;
            if (pull) rp <= rp + 1'b1;
            n    <= n + (LG+1)'(put) - (LG+1)'(pull);
            free <= free - (LG+1)'(take) + (LG+1)'(pull);
            if (!valid || ready) valid <= n != '0;
        end
    always_ff @(posedge clk) begin
        if (put)  mem[wp] <= d;
        if (pull) q <= mem[rp];
    end
    if (LG < 1) begin : g_size
        $error("size not supported");
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_take: assert property (@(posedge clk) disable iff (!rst_n) take |-> room);
    a_put:  assert property (@(posedge clk) disable iff (!rst_n) put |-> take || n + free < (LG+1)'(1 << LG));
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) valid && !ready |=> valid && $stable(q));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
