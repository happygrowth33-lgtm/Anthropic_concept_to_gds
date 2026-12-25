// hbf_fifo: see stream.sv, and what makes it a FIFO of 2**LG places without a lost cycle.
`default_nettype none
module fifo_props #(parameter int W = 1, parameter int LG = 1) (
    input wire         clk, rst_n, i_valid, i_ready, o_valid, o_ready,
    input wire [W-1:0] i_data, o_data,
    input wire [LG:0]  wp, rp,
    input wire [W-1:0] mem [1 << LG]
);
    localparam int N = 1 << LG;
    logic [15:0]  held, ahead;
    logic         m_v, seen;
    logic [W-1:0] m_d;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    stream_check #(.W(W), .MAX(N)) u_s (.*);

    wire [LG-1:0] at = rp[LG-1:0] + ahead[LG-1:0];
    always @(posedge clk) if (seen && rst_n) begin
        a_ready: assert (i_ready == (held != 16'(N)));          // takes a word whenever there is room
        a_valid: assert (o_valid == (held != '0));              // shows one whenever there is one
        // helps the induction
        h_held:  assert (16'((LG+1)'(wp - rp)) == held);
        h_mark:  assert (!m_v || mem[at] == m_d);
    end
endmodule
bind hbf_fifo fifo_props #(.W(W), .LG(LG)) u_props (.*);
`default_nettype wire
