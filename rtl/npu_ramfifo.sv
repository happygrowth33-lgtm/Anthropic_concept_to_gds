// npu_ramfifo: pointers of a FIFO whose words lie in a RAM outside (one cycle from re to data). The sender counts the
// places, far away, so nothing here says "full". The word at the output of the RAM is the head of the FIFO;
// a word per cycle can come and go.
`default_nettype none
module npu_ramfifo #(parameter int LG = 6) (
    input  wire           clk,
    input  wire           rst_n,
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
            valid <= 1'b0;
        end else begin
            if (put) waddr <= waddr + 1'b1;
            if (re)  raddr <= raddr + 1'b1;
            n <= n + (LG+1)'(put) - (LG+1)'(re);
            if (!valid || ready) valid <= n != '0;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_put: assert property (@(posedge clk) disable iff (!rst_n) put |-> !n[LG]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
