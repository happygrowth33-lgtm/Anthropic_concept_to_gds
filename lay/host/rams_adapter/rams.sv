// made by flow/ram_macro.py
(* blackbox *) module ram2p_64x127 (input wire clk, input wire we, input wire [5:0] waddr, input wire [126:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [126:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 6 && DW == 2032) begin : m
        wire [2031:0] d = wdata;
        wire [2031:0] q;
        for (genvar i = 0; i < 16; i++) begin : col
            ram2p_64x127 u_ram (.clk, .we, .waddr, .wdata(d[127*i +: 127]), .re, .raddr, .rdata(q[127*i +: 127]));
        end
        assign rdata = q[DW-1:0];
    end
    else $error("no macro for this memory");
endmodule
module hbf_ram_bw #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wmask, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    $error("no macro for this memory");
endmodule
