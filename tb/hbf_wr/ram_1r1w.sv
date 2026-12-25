// RAM of these tests, takes the place of rtl/ram_1r1w.sv: a word that is read in the cycle in which it is written comes
// out wrong, as from many macros. The contents are random at the start (--x-initial unique).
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
        if (re) rdata <= we && raddr == waddr ? ~wdata : mem[raddr];
    end
endmodule
`default_nettype wire
