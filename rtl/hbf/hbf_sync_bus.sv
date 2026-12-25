// hbf_sync_bus: a number that changes slowly, for a reader with another clock.
//
// The reader always holds a value that the number really had, some cycles ago. Changes that come faster than
// one round trip (about four cycles of either clock) are left out, the last one arrives.
// Both sides belong to the same reset: a reader that is reset alone would wait for the next change.
`default_nettype none
module hbf_sync_bus #(
    parameter int           W   = 8,
    parameter logic [W-1:0] RST = '0
) (
    input  wire             s_clk,
    input  wire             s_rst_n,
    input  wire  [W-1:0]    s_d,
    input  wire             d_clk,
    input  wire             d_rst_n,
    output logic [W-1:0]    d_q
);
    logic         s_req, s_ack, d_req, d_req_q;
    logic [W-1:0] s_hold;

    hbf_sync u_ack (.clk(s_clk), .rst_n(s_rst_n), .d(d_req_q), .q(s_ack));
    hbf_sync u_req (.clk(d_clk), .rst_n(d_rst_n), .d(s_req), .q(d_req));

    always_ff @(posedge s_clk or negedge s_rst_n)
        if (!s_rst_n) begin
            s_req  <= 1'b0;
            s_hold <= RST;
        end else if (s_req == s_ack && s_hold != s_d) begin
            s_req  <= !s_req;
            s_hold <= s_d;
        end
    always_ff @(posedge d_clk or negedge d_rst_n)
        if (!d_rst_n) begin
            d_req_q <= 1'b0;
            d_q     <= RST;
        end else begin
            d_req_q <= d_req;
            if (d_req != d_req_q) d_q <= s_hold;
        end
endmodule
`default_nettype wire
