// RAM of the tests of the whole channel, takes the place of rtl/ram_1r1w.sv. Without power it loses its contents,
// and a word that is read in the cycle in which it is written comes out wrong, as from many macros.
`default_nettype none
package hbf_top_env;
    bit dark;                                   // no power; set by tb_hbf_top
endpackage
module ram_1r1w #(parameter int AW = 12, parameter int DW = 512) (
    input  wire            clk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
endmodule
`default_nettype wire
