// eng_ramq: pointers of a queue whose words lie in a RAM outside (one cycle from re to data).
//
// Places are given away before the words come: "take" reserves, "put" fills the next place. The
// word at the RAM output is the head of the queue; its place in the RAM is free again.
`default_nettype none
module eng_ramq #(parameter int LG = 6) (
    input  wire           clk,
    input  wire           rst_n,
    input  wire           take,
    input  wire  [LG:0]   take_n,
    output logic [LG:0]   free,                 // places not given away
    input  wire           put,                  // also the write enable of the RAM
    output logic [LG-1:0] waddr,
    output logic          re,
    output logic [LG-1:0] raddr,
    output logic          valid,                // the RAM shows a word, until ready
    input  wire           ready
);
    logic [LG:0] n;                             // words in the RAM, without the one at its output
    assign re = n != '0 && (!valid || ready);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            waddr <= '0;
            raddr <= '0;
            n     <= '0;
            free  <= (LG+1)'(1 << LG);
            valid <= 1'b0;
        end else begin
            if (put) waddr <= waddr + 1'b1;
            if (re)  raddr <= raddr + 1'b1;
            n    <= n + (LG+1)'(put) - (LG+1)'(re);
            free <= free - (take ? take_n : '0) + (LG+1)'(re);
            if (!valid || ready) valid <= n != '0;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_take: assert property (@(posedge clk) disable iff (!rst_n) take |-> take_n <= free);
    a_put:  assert property (@(posedge clk) disable iff (!rst_n) put |-> n + free < (LG+1)'(1 << LG));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
