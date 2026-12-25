// made by flow/ram_macro.py
(* blackbox *) module ram2p_4096x128 (input wire clk, input wire we, input wire [11:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [127:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 12 && DW == 512) begin : m
        wire [511:0] d = wdata;
        wire [511:0] q;
        for (genvar i = 0; i < 4; i++) begin : col
            ram2p_4096x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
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
