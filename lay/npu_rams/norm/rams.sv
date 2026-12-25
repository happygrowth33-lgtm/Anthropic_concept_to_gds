// made by flow/ram_macro.py
(* blackbox *) module ram2p_4096x128 (input wire clk, input wire we, input wire [11:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [127:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x80 (input wire clk, input wire we, input wire [9:0] waddr, input wire [79:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [79:0] rdata);
endmodule
(* blackbox *) module ram2p_16x72 (input wire clk, input wire we, input wire [3:0] waddr, input wire [71:0] wdata,
    input wire re, input wire [3:0] raddr, output wire [71:0] rdata);
endmodule
(* blackbox *) module ram2p_64x112 (input wire clk, input wire we, input wire [5:0] waddr, input wire [111:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [111:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 12 && DW == 128) begin : m
        wire [127:0] d = wdata;
        wire [127:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 160) begin : m
        wire [159:0] d = wdata;
        wire [159:0] q;
        for (genvar i = 0; i < 2; i++) begin : col
            ram2p_1024x80 u_ram (.clk, .we, .waddr, .wdata(d[80*i +: 80]), .re, .raddr, .rdata(q[80*i +: 80]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 4 && DW == 72) begin : m
        wire [71:0] d = wdata;
        wire [71:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_16x72 u_ram (.clk, .we, .waddr, .wdata(d[72*i +: 72]), .re, .raddr, .rdata(q[72*i +: 72]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 112) begin : m
        wire [111:0] d = wdata;
        wire [111:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x112 u_ram (.clk, .we, .waddr, .wdata(d[112*i +: 112]), .re, .raddr, .rdata(q[112*i +: 112]));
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
