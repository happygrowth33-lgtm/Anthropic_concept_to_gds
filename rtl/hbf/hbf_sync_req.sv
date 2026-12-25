// hbf_sync_req: a request and its answer between two clocks, one at a time.
//
// s_q goes over with a toggle that the other side synchronises; it is copied there two to three cycles after it
// was sent, when it has long been still. The answer comes back in the same way.
// Both sides belong to the same reset: one side alone must never be reset.
`default_nettype none
module hbf_sync_req #(
    parameter int QW = 32,                      // width of a request
    parameter int AW = 32                       // width of an answer
) (
    input  wire             s_clk,
    input  wire             s_rst_n,
    input  wire             s_valid,            // stands with s_q until s_done
    input  wire  [QW-1:0]   s_q,
    output logic            s_done,             // one cycle, with s_a
    output logic [AW-1:0]   s_a,

    input  wire             d_clk,
    input  wire             d_rst_n,
    output logic            d_valid,            // stands with d_q until d_ack
    output logic [QW-1:0]   d_q,
    input  wire             d_ack,              // one cycle, with d_a
    input  wire  [AW-1:0]   d_a
);
    logic          s_req, s_ack, s_ack_q, s_busy;       // s_req turns with every request, d_rsp with every answer
    logic          d_req, d_req_q, d_rsp;
    logic [QW-1:0] s_hold;
    logic [AW-1:0] d_hold;

    hbf_sync u_ack (.clk(s_clk), .rst_n(s_rst_n), .d(d_rsp), .q(s_ack));
    hbf_sync u_req (.clk(d_clk), .rst_n(d_rst_n), .d(s_req), .q(d_req));

    always_ff @(posedge s_clk or negedge s_rst_n)
        if (!s_rst_n) begin
            s_req <= 1'b0; s_ack_q <= 1'b0; s_busy <= 1'b0; s_done <= 1'b0;
        end else begin
            s_ack_q <= s_ack;
            s_done  <= s_ack != s_ack_q;
            if (s_valid && !s_busy) begin       // still busy in the cycle of s_done: there the old request stands
                s_req  <= !s_req;
                s_busy <= 1'b1;
            end else if (s_done) s_busy <= 1'b0;
        end
    always_ff @(posedge s_clk) begin
        if (!s_busy) s_hold <= s_q;
        if (s_ack != s_ack_q) s_a <= d_hold;
    end

    always_ff @(posedge d_clk or negedge d_rst_n)
        if (!d_rst_n) begin
            d_req_q <= 1'b0; d_valid <= 1'b0; d_rsp <= 1'b0;
        end else begin
            d_req_q <= d_req;
            if (d_req != d_req_q) d_valid <= 1'b1;
            else if (d_ack)       d_valid <= 1'b0;
            if (d_valid && d_ack) d_rsp <= !d_rsp;
        end
    always_ff @(posedge d_clk) begin
        if (d_req != d_req_q) d_q <= s_hold;
        if (d_valid && d_ack) d_hold <= d_a;
    end
endmodule
`default_nettype wire
