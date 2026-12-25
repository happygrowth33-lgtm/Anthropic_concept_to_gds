// made by flow/ram_macro.py
(* blackbox *) module ram2p_1024x72 (input wire clk, input wire we, input wire [9:0] waddr, input wire [71:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [71:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 10 && DW == 72) begin : m
        wire [71:0] d = wdata;
        wire [71:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x72 u_ram (.clk, .we, .waddr, .wdata(d[72*i +: 72]), .re, .raddr, .rdata(q[72*i +: 72]));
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
