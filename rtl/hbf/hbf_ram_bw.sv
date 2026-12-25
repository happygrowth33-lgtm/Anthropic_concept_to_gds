// hbf_ram_bw: behavioural 1-read/1-write RAM with a write enable per bit.
// Replace with an SRAM macro per process, like ram_1r1w. Many macros return garbage for a
// word that is read while it is being written, so this one does it, too.
`default_nettype none
module hbf_ram_bw #(parameter int AW = 9, parameter int DW = 32) (
    input  wire            clk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wmask,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    logic [DW-1:0] mem [1 << AW];
    always_ff @(posedge clk) begin
        if (we) mem[waddr] <= (mem[waddr] & ~wmask) | (wdata & wmask);
        if (re) rdata <= we && waddr == raddr ? ~mem[raddr] : mem[raddr];
    end
endmodule
`default_nettype wire
