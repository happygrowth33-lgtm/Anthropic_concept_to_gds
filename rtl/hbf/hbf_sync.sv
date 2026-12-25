// hbf_sync: levels from another clock, each bit on its own.
//
// d has to come from a flip-flop, or from one behind an hbf_sync_iso gate. Two bits that change together may
// arrive a cycle apart: never use it for a number.
`default_nettype none
module hbf_sync #(
    parameter int           W      = 1,
    parameter int           STAGES = 2,
    parameter logic [W-1:0] RST    = '0
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    logic [STAGES-1:0][W-1:0] s;
    logic [W-1:0]             d_seen;           // d as the first flip-flop sees it
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) s <= {STAGES{RST}};
        else        s <= {s[STAGES-2:0], d_seen};
    assign q = s[STAGES-1];

`ifdef HBF_CDC_RANDOM
    // Simulation: a bit that has just changed is seen at once or a cycle later, by chance, as in a real flip-flop
    // whose input changes at its clock edge.
    logic [W-1:0] held, chance;
    always_ff @(posedge clk) begin
        held   <= d ^ d_seen;
        chance <= W'($urandom());
    end
    assign d_seen = d ^ ((d ^ s[0]) & chance & ~held);
`else
    assign d_seen = d;
`endif
endmodule
`default_nettype wire
