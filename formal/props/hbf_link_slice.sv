// hbf_link_slice: see stream.sv; two places, and the input stops only if the output stood still one cycle before.
`default_nettype none
module slice_props #(parameter int W = 1) (
    input wire         clk, rst_n, i_valid, i_ready, o_valid, o_ready, s_valid,
    input wire [W-1:0] i_data, o_data, s_data
);
    logic [15:0]  held, ahead;
    logic         m_v, seen, stood;
    logic [W-1:0] m_d;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) stood <= 1'b0;
        else        stood <= o_valid && !o_ready;
    stream_check #(.W(W), .MAX(2)) u_s (.*);
    always @(posedge clk) if (seen && rst_n) begin
        a_flow:  assert (i_ready || stood);
        a_shows: assert (o_valid == (held != '0));
        h_held:  assert (held == 16'(o_valid) + 16'(s_valid));
        h_out:   assert (!(m_v && ahead == '0) || o_data == m_d);
        h_sec:   assert (!(m_v && ahead == 16'd1) || s_data == m_d);
    end
endmodule
bind hbf_link_slice slice_props #(.W(W)) u_props (.*);
`default_nettype wire
