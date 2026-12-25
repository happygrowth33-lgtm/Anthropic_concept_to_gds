// Behavioural 1-read/1-write RAM. Replace with an SRAM macro per process.
`default_nettype none
module ram_1r1w #(parameter int AW = 12, parameter int DW = 512) (
    input  wire            clk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    logic [DW-1:0] mem [1 << AW];
    always_ff @(posedge clk) begin
        if (we) mem[waddr] <= wdata;
        if (re) rdata <= mem[raddr];
    end
endmodule
`default_nettype wire
