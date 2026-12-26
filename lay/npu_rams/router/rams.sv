// made by flow/ram_macro.py
(* blackbox *) module ram2p_64x96 (input wire clk, input wire we, input wire [5:0] waddr, input wire [95:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [95:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x35 (input wire clk, input wire we, input wire [9:0] waddr, input wire [34:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [34:0] rdata);
endmodule
(* blackbox *) module ram2p_8192x12 (input wire clk, input wire we, input wire [12:0] waddr, input wire [11:0] wdata,
    input wire re, input wire [12:0] raddr, output wire [11:0] rdata);
endmodule
(* blackbox *) module ram2p_8192x16 (input wire clk, input wire we, input wire [12:0] waddr, input wire [15:0] wdata,
    input wire re, input wire [12:0] raddr, output wire [15:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 6 && DW == 192) begin : m
        wire [191:0] d = wdata;
        wire [191:0] q;
        for (genvar i = 0; i < 2; i++) begin : col
            ram2p_64x96 u_ram (.clk, .we, .waddr, .wdata(d[96*i +: 96]), .re, .raddr, .rdata(q[96*i +: 96]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 35) begin : m
        wire [34:0] d = wdata;
        wire [34:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x35 u_ram (.clk, .we, .waddr, .wdata(d[35*i +: 35]), .re, .raddr, .rdata(q[35*i +: 35]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 13 && DW == 12) begin : m
        wire [11:0] d = wdata;
        wire [11:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_8192x12 u_ram (.clk, .we, .waddr, .wdata(d[12*i +: 12]), .re, .raddr, .rdata(q[12*i +: 12]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 13 && DW == 16) begin : m
        wire [15:0] d = wdata;
        wire [15:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_8192x16 u_ram (.clk, .we, .waddr, .wdata(d[16*i +: 16]), .re, .raddr, .rdata(q[16*i +: 16]));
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
