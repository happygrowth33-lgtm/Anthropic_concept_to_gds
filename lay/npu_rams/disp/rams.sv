// made by flow/ram_macro.py
(* blackbox *) module ram2p_128x24 (input wire clk, input wire we, input wire [6:0] waddr, input wire [23:0] wdata,
    input wire re, input wire [6:0] raddr, output wire [23:0] rdata);
endmodule
(* blackbox *) module ram2p_8192x30 (input wire clk, input wire we, input wire [12:0] waddr, input wire [29:0] wdata,
    input wire re, input wire [12:0] raddr, output wire [29:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x4 (input wire clk, input wire we, input wire [9:0] waddr, input wire [3:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [3:0] rdata);
endmodule
(* blackbox *) module ram2p_256x13 (input wire clk, input wire we, input wire [7:0] waddr, input wire [12:0] wdata,
    input wire re, input wire [7:0] raddr, output wire [12:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 7 && DW == 24) begin : m
        wire [23:0] d = wdata;
        wire [23:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_128x24 u_ram (.clk, .we, .waddr, .wdata(d[24*i +: 24]), .re, .raddr, .rdata(q[24*i +: 24]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 13 && DW == 30) begin : m
        wire [29:0] d = wdata;
        wire [29:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_8192x30 u_ram (.clk, .we, .waddr, .wdata(d[30*i +: 30]), .re, .raddr, .rdata(q[30*i +: 30]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 4) begin : m
        wire [3:0] d = wdata;
        wire [3:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x4 u_ram (.clk, .we, .waddr, .wdata(d[4*i +: 4]), .re, .raddr, .rdata(q[4*i +: 4]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 8 && DW == 13) begin : m
        wire [12:0] d = wdata;
        wire [12:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_256x13 u_ram (.clk, .we, .waddr, .wdata(d[13*i +: 13]), .re, .raddr, .rdata(q[13*i +: 13]));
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
