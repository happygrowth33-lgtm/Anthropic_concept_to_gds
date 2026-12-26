// made by flow/ram_macro.py
(* blackbox *) module ram2p_64x121 (input wire clk, input wire we, input wire [5:0] waddr, input wire [120:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [120:0] rdata);
endmodule
(* blackbox *) module ram2p_64x20 (input wire clk, input wire we, input wire [5:0] waddr, input wire [19:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [19:0] rdata);
endmodule
(* blackbox *) module ram2p_32x70 (input wire clk, input wire we, input wire [4:0] waddr, input wire [69:0] wdata,
    input wire re, input wire [4:0] raddr, output wire [69:0] rdata);
endmodule
(* blackbox *) module ram2p_64x67 (input wire clk, input wire we, input wire [5:0] waddr, input wire [66:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [66:0] rdata);
endmodule
(* blackbox *) module ram2p_16x128 (input wire clk, input wire we, input wire [3:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [3:0] raddr, output wire [127:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 6 && DW == 121) begin : m
        wire [120:0] d = wdata;
        wire [120:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x121 u_ram (.clk, .we, .waddr, .wdata(d[121*i +: 121]), .re, .raddr, .rdata(q[121*i +: 121]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 20) begin : m
        wire [19:0] d = wdata;
        wire [19:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x20 u_ram (.clk, .we, .waddr, .wdata(d[20*i +: 20]), .re, .raddr, .rdata(q[20*i +: 20]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 5 && DW == 70) begin : m
        wire [69:0] d = wdata;
        wire [69:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_32x70 u_ram (.clk, .we, .waddr, .wdata(d[70*i +: 70]), .re, .raddr, .rdata(q[70*i +: 70]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 67) begin : m
        wire [66:0] d = wdata;
        wire [66:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x67 u_ram (.clk, .we, .waddr, .wdata(d[67*i +: 67]), .re, .raddr, .rdata(q[67*i +: 67]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 4 && DW == 512) begin : m
        wire [511:0] d = wdata;
        wire [511:0] q;
        for (genvar i = 0; i < 4; i++) begin : col
            ram2p_16x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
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
