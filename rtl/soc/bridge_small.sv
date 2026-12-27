// Small-packet plane of the compute bridge. The upper link receives and
// the lower one sends. The remote die is turned 180 degrees. Each streaming
// flit carries 0..3 packets, plus a count of freed receive slots for the peer.
// A credit-only flit never consumes a receive slot.
`default_nettype none
module bridge_small #(parameter int LG=5) (
    input wire clk, rst_n,
    input wire tx_valid,
    input wire [633:0] tx_data,
    output wire tx_ready,
    output wire rx_valid,
    output wire [633:0] rx_data,
    input wire rx_ready,
    output wire send,
    output wire [2047:0] frame,
    input wire accepted,
    input wire receive, cancel,
    input wire [2047:0] incoming,
    output logic fault
);
    localparam int DEPTH = 1 << LG;
    logic [LG:0] credits, freed, used;
    logic [LG-1:0] rp, wp;
    logic [633:0] queue [DEPTH];
    logic [2:0][633:0] group_q;
    logic [1:0] count;
    logic pause_q;
    logic [1999:0] offered;
    logic offering;
    logic valid_q;
    logic [1999:0] payload;
    wire commit = valid_q && !cancel;
    wire [1:0] arrivals = commit ? payload[1903:1902] : 0;
    wire [LG:0] refunded = commit ? payload[1904+:LG+1] : 0;
    wire can_send = !offering || accepted;
    wire issue = can_send && ((count != 0 && (count == 3 || pause_q || credits == 0)) || freed != 0);
    assign send = offering;
    assign frame = {16'd0, offered[1999:992], 16'd0, offered[991:0], 16'h00c0};
    assign tx_ready = credits != 0 && (count != 3 || issue);
    assign rx_valid = used != 0;
    assign rx_data = queue[rp];
    wire push = tx_valid && tx_ready;
    wire pop = rx_valid && rx_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {offering, valid_q, count, pause_q, fault, used, rp, wp, freed} <= '0;
            credits <= (LG+1)'(DEPTH);
        end else begin
            valid_q <= receive && incoming[7:6] == 2'b11;
            if (receive) payload <= {incoming[2031:1024], incoming[1007:16]};
            if (issue) begin
                offered <= 2000'({freed, count, group_q});
                offering <= 1;
            end else if (accepted) offering <= 0;
            pause_q <= !push;
            if (push) group_q[issue ? 0 : count] <= tx_data;
            count <= (issue ? 0 : count) + 2'(push);
            credits <= credits + refunded - (LG+1)'(push);
            freed <= (issue ? 0 : freed) + (LG+1)'(pop);
            if (int'(used) + int'(arrivals) > DEPTH || int'(credits) + int'(refunded) > DEPTH) fault <= 1;
            for (int k=0; k<3; k++) if (k < arrivals) begin
                // Strip the far bit at the receiving edge.
                queue[LG'(wp+k)] <= {payload[634*k+604+:30], 1'b0, payload[634*k+:603]};
            end
            wp <= wp + LG'(arrivals);
            rp <= rp + LG'(pop);
            used <= used + (LG+1)'(arrivals) - (LG+1)'(pop);
        end
endmodule
`default_nettype wire
