// soc_sync: the only places of the network where a signal of one clock meets a register of another one, and the release of a reset.
`default_nettype none

// soc_sync_ff: the first two registers of one bit from another clock. The first may hang between 0 and 1 when d changes at its edge and has
// the time up to the next edge to decide. A module of its own that synthesis keeps: nothing is shared or added in here, and the layout
// finds the pairs by the names meta and q.
(* keep_hierarchy *)
module soc_sync_ff (
    input  wire  clk,
    input  wire  rst_n,
    input  wire  d,                             // from a register
    output logic q
);
    logic meta;
`ifdef SOC_CDC_RANDOM
    // Simulation: a bit that changed less than 100 ps before the edge is seen at once or a cycle later, by chance. Older changes are always
    // seen: a register that has had its set-up time does not miss a bit, and the start of ss_port counts on that.
    realtime t_d;
    always @(posedge d or negedge d) t_d = $realtime;                   // not @(d): the body does not read d, so the simulator would run it once
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, meta} <= 2'b00;
        else begin
            q <= meta;
            if (d == meta || ($realtime - t_d) / 1ps >= 100.0 || 1'($urandom())) meta <= d;
        end
`else
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, meta} <= 2'b00;
        else        {q, meta} <= {meta, d};
`endif
endmodule

// soc_sync3: bits from another clock through three registers each. For numbers only as Gray code.
module soc_sync3 #(
    parameter int W = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    wire [W-1:0] s;
    for (genvar i = 0; i < W; i++) begin : g_bit
        soc_sync_ff u_ff (.clk, .rst_n, .d(d[i]), .q(s[i]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) q <= '0;
        else        q <= s;
endmodule

// soc_rst: a reset that begins at once and ends in step with the clock.
module soc_rst (
    input  wire  clk,
    input  wire  rst_ni,
    output wire  rst_no
);
    soc_sync_ff u_ff (.clk, .rst_n(rst_ni), .d(1'b1), .q(rst_no));
endmodule
`default_nettype wire
