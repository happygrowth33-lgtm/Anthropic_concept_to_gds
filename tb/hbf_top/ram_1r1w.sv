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
    logic [DW-1:0] mem [1 << AW];
    bit            empty;
    logic [31:0]   seed;                        // one start value per loss of power, the rest is a cheap mix of it
    always_ff @(posedge clk) begin
        if (hbf_top_env::dark) begin
            if (!empty) begin
                seed = $urandom;
                foreach (mem[i]) mem[i] = DW'({(DW/32 + 1){seed ^ (32'(i) * 32'h9E37_79B1)}});
            end
            empty = 1'b1;
        end else begin
            empty = 1'b0;
            if (we) mem[waddr] <= wdata;
        end
        if (re) rdata <= we && raddr == waddr ? ~wdata : mem[raddr];
    end
endmodule
`default_nettype wire
