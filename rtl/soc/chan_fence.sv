// chan_fence: a copy is over only when all its words are in HBM (soc.md, decision D5). The DMA answers when the port beside it has taken its last word; behind that port is
// a ring link. So an answer waits here until every write that was taken before it has been stored. In front of all who hear the DMA.
`default_nettype none
module chan_fence #(
    parameter int LG = 3                        // log2 of the answers that may wait: 4 commands of the program (DQ of dma_regs) and 4 of the adapter are open on a channel at most
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 w_take,         // the link takes a write
    input  wire                 w_done,         // HBM has taken one
    input  wire                 i_valid,        // answer of the DMA: pulses
    input  wire  [7:0]          i_tag,
    input  wire  [3:0]          i_err,
    output logic                o_valid,
    output logic [7:0]          o_tag,
    output logic [3:0]          o_err
);
    logic [6:0]        a, z;                    // numbers of the last write taken, of the last one stored
    logic              v, rdy, ok;
    logic [6:0]        n;
    logic [7:0]        tag;
    logic [3:0]        err;
    logic [6:0]        d;
    eng_fifo #(.W(19), .LG(LG)) u_q (.clk, .rst_n, .i_valid, .i_ready(rdy), .i_data({a + 7'(w_take), i_tag, i_err}), .o_valid(v), .o_ready(ok), .o_data({n, tag, err}));
    assign d  = z - n;                          // at most 63 are on the way, and an answer leaves as soon as it can
    assign ok = v && !d[6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {a, z}  <= '0;
            o_valid <= 1'b0;
        end else begin
            a       <= a + 7'(w_take);
            z       <= z + 7'(w_done);
            o_valid <= ok;
        end
    always_ff @(posedge clk) {o_tag, o_err} <= {tag, err};
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) i_valid |-> rdy) else $error("chan_fence: more answers than places");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
