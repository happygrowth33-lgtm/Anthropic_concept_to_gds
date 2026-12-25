// made by flow/ram_macro.py
(* blackbox *) module ram2p_64x128 (input wire clk, input wire we, input wire [5:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [127:0] rdata);
endmodule
(* blackbox *) module ram2p_512x128 (input wire clk, input wire we, input wire [8:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [8:0] raddr, output wire [127:0] rdata);
endmodule
(* blackbox *) module ram2p_64x125 (input wire clk, input wire we, input wire [5:0] waddr, input wire [124:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [124:0] rdata);
endmodule
(* blackbox *) module ram2p_32x128 (input wire clk, input wire we, input wire [4:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [4:0] raddr, output wire [127:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 6 && DW == 512) begin : m
        wire [511:0] d = wdata;
        wire [511:0] q;
        for (genvar i = 0; i < 4; i++) begin : col
            ram2p_64x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 9 && DW == 2048) begin : m
        wire [2047:0] d = wdata;
        wire [2047:0] q;
        for (genvar i = 0; i < 16; i++) begin : col
            ram2p_512x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 1871) begin : m
        wire [1874:0] d = {4'b0, wdata};
        wire [1874:0] q;
        for (genvar i = 0; i < 15; i++) begin : col
            ram2p_64x125 u_ram (.clk, .we, .waddr, .wdata(d[125*i +: 125]), .re, .raddr, .rdata(q[125*i +: 125]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 5 && DW == 128) begin : m
        wire [127:0] d = wdata;
        wire [127:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_32x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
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
