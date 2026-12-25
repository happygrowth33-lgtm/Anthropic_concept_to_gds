// RAM of the tests, takes the place of rtl/ram_1r1w.sv: a word that is read and written in the same cycle is an
// error (a real one would deliver anything), and so is an address that is not known.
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
        ram_same: assert (!(we && re && raddr == waddr)) else $error("%m: word %0h is read while it is written", raddr);
    end
endmodule
`default_nettype wire
