// Stand-in for AOU_TPSRAM of the open link core, for synthesis only.
//
// The core instantiates its RAMs itself. Synthesised, they would become flip-flops
// and hide what the logic costs, so this module takes their place: registers at the
// ports and no contents. Paths into and out of the RAM stay visible to the timing
// report, as if the RAM were as fast as a flip-flop. Its own cells are subtracted
// and the RAM bits listed apart in results/link_synth.json.
`default_nettype none
module AOU_TPSRAM #(
    parameter RAM_DATA_WIDTH = 32,
    parameter RAM_ADDR_WIDTH = 16,
    parameter RAM_DEPTH      = 2**RAM_ADDR_WIDTH
) (
    input  wire                      CLKA,
    input  wire                      CENA,
    input  wire [RAM_ADDR_WIDTH-1:0] AA,
    output reg  [RAM_DATA_WIDTH-1:0] QA,
    input  wire                      CLKB,
    input  wire                      CENB,
    input  wire [RAM_ADDR_WIDTH-1:0] AB,
    input  wire [RAM_DATA_WIDTH-1:0] DB
);
    logic                      cena, cenb;
    logic [RAM_ADDR_WIDTH-1:0] aa, ab;
    logic [RAM_DATA_WIDTH-1:0] db;
    always_ff @(posedge CLKA) begin
        {cena, aa}     <= {CENA, AA};
        {cenb, ab, db} <= {CENB, AB, DB};
        QA             <= db ^ {RAM_DATA_WIDTH{cena ^ cenb ^ (^aa) ^ (^ab)}};     // keeps every port connected
    end
endmodule
`default_nettype wire
