// made by flow/ram_macro.py
(* blackbox *) module ram2p_2048x129 (input wire clk, input wire we, input wire [10:0] waddr, input wire [128:0] wdata,
    input wire re, input wire [10:0] raddr, output wire [128:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x27 (input wire clk, input wire we, input wire [11:0] waddr, input wire [26:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [26:0] rdata);
endmodule
(* blackbox *) module ram2p_512x32m (input wire clk, input wire we, input wire [8:0] waddr, input wire [31:0] wdata, input wire [31:0] wmask,
    input wire re, input wire [8:0] raddr, output wire [31:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 11 && DW == 514) begin : m
        wire [515:0] d = {2'b0, wdata};
        wire [515:0] q;
        for (genvar i = 0; i < 4; i++) begin : col
            ram2p_2048x129 u_ram (.clk, .we, .waddr, .wdata(d[129*i +: 129]), .re, .raddr, .rdata(q[129*i +: 129]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 27) begin : m
        wire [26:0] d = wdata;
        wire [26:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x27 u_ram (.clk, .we, .waddr, .wdata(d[27*i +: 27]), .re, .raddr, .rdata(q[27*i +: 27]));
        end
        assign rdata = q[DW-1:0];
    end
    else $error("no macro for this memory");
endmodule
module hbf_ram_bw #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wmask, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 9 && DW == 32) begin : m
        wire [31:0] d = wdata;
        wire [31:0] q;
        wire [31:0] e = wmask;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_512x32m u_ram (.clk, .we, .waddr, .wdata(d[32*i +: 32]), .wmask(e[32*i +: 32]), .re, .raddr, .rdata(q[32*i +: 32]));
        end
        assign rdata = q[DW-1:0];
    end
    else $error("no macro for this memory");
endmodule
