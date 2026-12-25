// made by flow/ram_macro.py
(* blackbox *) module ram2p_128x32 (input wire clk, input wire we, input wire [6:0] waddr, input wire [31:0] wdata,
    input wire re, input wire [6:0] raddr, output wire [31:0] rdata);
endmodule
(* blackbox *) module ram2p_128x52 (input wire clk, input wire we, input wire [6:0] waddr, input wire [51:0] wdata,
    input wire re, input wire [6:0] raddr, output wire [51:0] rdata);
endmodule
(* blackbox *) module ram2p_64x64 (input wire clk, input wire we, input wire [5:0] waddr, input wire [63:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [63:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 7 && DW == 32) begin : m
        wire [31:0] d = wdata;
        wire [31:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_128x32 u_ram (.clk, .we, .waddr, .wdata(d[32*i +: 32]), .re, .raddr, .rdata(q[32*i +: 32]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 7 && DW == 52) begin : m
        wire [51:0] d = wdata;
        wire [51:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_128x52 u_ram (.clk, .we, .waddr, .wdata(d[52*i +: 52]), .re, .raddr, .rdata(q[52*i +: 52]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 64) begin : m
        wire [63:0] d = wdata;
        wire [63:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x64 u_ram (.clk, .we, .waddr, .wdata(d[64*i +: 64]), .re, .raddr, .rdata(q[64*i +: 64]));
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
