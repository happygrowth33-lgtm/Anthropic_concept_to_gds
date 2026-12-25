// hbf_sync: levels from another clock, each bit on its own.
//
// d has to come from a flip-flop, or from one behind an hbf_sync_iso gate. Two bits that change together may
// arrive a cycle apart: never use it for a number.
`default_nettype none
module hbf_sync #(
    parameter int           W   = 1,
    parameter logic [W-1:0] RST = '0
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    for (genvar i = 0; i < W; i++) begin : g_bit
        hbf_sync_ff #(.RST(RST[i])) u_ff (.clk, .rst_n, .d(d[i]), .q(q[i]));
    end
endmodule

// hbf_sync_ff: the two flip-flops of one bit. The first may hang between 0 and 1 when d changes at its clock edge, and has the time
// up to the next edge to decide; every ps of wire between the two is missing for that. So this is a module of its own that is kept
// through synthesis: nothing is shared, doubled, moved or added in here, and the layout finds the pairs by the name `meta` of the first
// flip-flop and puts them side by side (lay/flow/sync_pairs.tcl).
(* keep_hierarchy *)
module hbf_sync_ff #(
    parameter logic RST = 1'b0
) (
    input  wire  clk,
    input  wire  rst_n,
    input  wire  d,
    output logic q
);
    logic meta, seen;                           // seen: d as the first flip-flop sees it
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, meta} <= {2{RST}};
        else        {q, meta} <= {meta, seen};

`ifdef HBF_CDC_RANDOM
    // Simulation: a bit that has just changed is seen at once or a cycle later, by chance, as in a real flip-flop
    // whose input changes at its clock edge.
    logic held, chance;
    always_ff @(posedge clk) begin
        held   <= d ^ seen;
        chance <= 1'($urandom());
    end
    assign seen = d ^ ((d ^ meta) & chance & !held);
`else
    assign seen = d;
`endif
endmodule
`default_nettype wire
