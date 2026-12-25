// made by flow/ram_macro.py
(* blackbox *) module ram2p_4096x3 (input wire clk, input wire we, input wire [11:0] waddr, input wire [2:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [2:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x31 (input wire clk, input wire we, input wire [11:0] waddr, input wire [30:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [30:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x26 (input wire clk, input wire we, input wire [11:0] waddr, input wire [25:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [25:0] rdata);
endmodule
(* blackbox *) module ram2p_128x37 (input wire clk, input wire we, input wire [6:0] waddr, input wire [36:0] wdata,
    input wire re, input wire [6:0] raddr, output wire [36:0] rdata);
endmodule
(* blackbox *) module ram2p_512x20 (input wire clk, input wire we, input wire [8:0] waddr, input wire [19:0] wdata,
    input wire re, input wire [8:0] raddr, output wire [19:0] rdata);
endmodule
(* blackbox *) module ram2p_512x21 (input wire clk, input wire we, input wire [8:0] waddr, input wire [20:0] wdata,
    input wire re, input wire [8:0] raddr, output wire [20:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x20 (input wire clk, input wire we, input wire [11:0] waddr, input wire [19:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [19:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x21 (input wire clk, input wire we, input wire [11:0] waddr, input wire [20:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [20:0] rdata);
endmodule
(* blackbox *) module ram2p_256x128 (input wire clk, input wire we, input wire [7:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [7:0] raddr, output wire [127:0] rdata);
endmodule
(* blackbox *) module ram2p_2048x129 (input wire clk, input wire we, input wire [10:0] waddr, input wire [128:0] wdata,
    input wire re, input wire [10:0] raddr, output wire [128:0] rdata);
endmodule
(* blackbox *) module ram2p_512x32m (input wire clk, input wire we, input wire [8:0] waddr, input wire [31:0] wdata, input wire [31:0] wmask,
    input wire re, input wire [8:0] raddr, output wire [31:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x27 (input wire clk, input wire we, input wire [11:0] waddr, input wire [26:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [26:0] rdata);
endmodule
(* blackbox *) module ram2p_64x74 (input wire clk, input wire we, input wire [5:0] waddr, input wire [73:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [73:0] rdata);
endmodule
(* blackbox *) module ram2p_2048x128 (input wire clk, input wire we, input wire [10:0] waddr, input wire [127:0] wdata,
    input wire re, input wire [10:0] raddr, output wire [127:0] rdata);
endmodule
(* blackbox *) module ram2p_64x10 (input wire clk, input wire we, input wire [5:0] waddr, input wire [9:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [9:0] rdata);
endmodule
(* blackbox *) module ram2p_256x14 (input wire clk, input wire we, input wire [7:0] waddr, input wire [13:0] wdata,
    input wire re, input wire [7:0] raddr, output wire [13:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x10 (input wire clk, input wire we, input wire [9:0] waddr, input wire [9:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [9:0] rdata);
endmodule
(* blackbox *) module ram2p_256x29 (input wire clk, input wire we, input wire [7:0] waddr, input wire [28:0] wdata,
    input wire re, input wire [7:0] raddr, output wire [28:0] rdata);
endmodule
(* blackbox *) module ram2p_4096x11 (input wire clk, input wire we, input wire [11:0] waddr, input wire [10:0] wdata,
    input wire re, input wire [11:0] raddr, output wire [10:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x9 (input wire clk, input wire we, input wire [9:0] waddr, input wire [8:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [8:0] rdata);
endmodule
(* blackbox *) module ram2p_64x64m (input wire clk, input wire we, input wire [5:0] waddr, input wire [63:0] wdata, input wire [63:0] wmask,
    input wire re, input wire [5:0] raddr, output wire [63:0] rdata);
endmodule
(* blackbox *) module ram2p_64x32 (input wire clk, input wire we, input wire [5:0] waddr, input wire [31:0] wdata,
    input wire re, input wire [5:0] raddr, output wire [31:0] rdata);
endmodule
(* blackbox *) module ram2p_1024x16 (input wire clk, input wire we, input wire [9:0] waddr, input wire [15:0] wdata,
    input wire re, input wire [9:0] raddr, output wire [15:0] rdata);
endmodule
module ram_1r1w #(parameter int AW = 1, parameter int DW = 1) (
    input wire clk, input wire we, input wire [AW-1:0] waddr, input wire [DW-1:0] wdata,
    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);
    if (AW == 12 && DW == 3) begin : m
        wire [2:0] d = wdata;
        wire [2:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x3 u_ram (.clk, .we, .waddr, .wdata(d[3*i +: 3]), .re, .raddr, .rdata(q[3*i +: 3]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 31) begin : m
        wire [30:0] d = wdata;
        wire [30:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x31 u_ram (.clk, .we, .waddr, .wdata(d[31*i +: 31]), .re, .raddr, .rdata(q[31*i +: 31]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 26) begin : m
        wire [25:0] d = wdata;
        wire [25:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x26 u_ram (.clk, .we, .waddr, .wdata(d[26*i +: 26]), .re, .raddr, .rdata(q[26*i +: 26]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 7 && DW == 37) begin : m
        wire [36:0] d = wdata;
        wire [36:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_128x37 u_ram (.clk, .we, .waddr, .wdata(d[37*i +: 37]), .re, .raddr, .rdata(q[37*i +: 37]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 9 && DW == 20) begin : m
        wire [19:0] d = wdata;
        wire [19:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_512x20 u_ram (.clk, .we, .waddr, .wdata(d[20*i +: 20]), .re, .raddr, .rdata(q[20*i +: 20]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 9 && DW == 21) begin : m
        wire [20:0] d = wdata;
        wire [20:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_512x21 u_ram (.clk, .we, .waddr, .wdata(d[21*i +: 21]), .re, .raddr, .rdata(q[21*i +: 21]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 20) begin : m
        wire [19:0] d = wdata;
        wire [19:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x20 u_ram (.clk, .we, .waddr, .wdata(d[20*i +: 20]), .re, .raddr, .rdata(q[20*i +: 20]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 21) begin : m
        wire [20:0] d = wdata;
        wire [20:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x21 u_ram (.clk, .we, .waddr, .wdata(d[21*i +: 21]), .re, .raddr, .rdata(q[21*i +: 21]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 8 && DW == 128) begin : m
        wire [127:0] d = wdata;
        wire [127:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_256x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 11 && DW == 514) begin : m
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
    else if (AW == 6 && DW == 74) begin : m
        wire [73:0] d = wdata;
        wire [73:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x74 u_ram (.clk, .we, .waddr, .wdata(d[74*i +: 74]), .re, .raddr, .rdata(q[74*i +: 74]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 11 && DW == 512) begin : m
        wire [511:0] d = wdata;
        wire [511:0] q;
        for (genvar i = 0; i < 4; i++) begin : col
            ram2p_2048x128 u_ram (.clk, .we, .waddr, .wdata(d[128*i +: 128]), .re, .raddr, .rdata(q[128*i +: 128]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 10) begin : m
        wire [9:0] d = wdata;
        wire [9:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x10 u_ram (.clk, .we, .waddr, .wdata(d[10*i +: 10]), .re, .raddr, .rdata(q[10*i +: 10]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 8 && DW == 14) begin : m
        wire [13:0] d = wdata;
        wire [13:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_256x14 u_ram (.clk, .we, .waddr, .wdata(d[14*i +: 14]), .re, .raddr, .rdata(q[14*i +: 14]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 10) begin : m
        wire [9:0] d = wdata;
        wire [9:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x10 u_ram (.clk, .we, .waddr, .wdata(d[10*i +: 10]), .re, .raddr, .rdata(q[10*i +: 10]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 8 && DW == 29) begin : m
        wire [28:0] d = wdata;
        wire [28:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_256x29 u_ram (.clk, .we, .waddr, .wdata(d[29*i +: 29]), .re, .raddr, .rdata(q[29*i +: 29]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 12 && DW == 11) begin : m
        wire [10:0] d = wdata;
        wire [10:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_4096x11 u_ram (.clk, .we, .waddr, .wdata(d[11*i +: 11]), .re, .raddr, .rdata(q[11*i +: 11]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 9) begin : m
        wire [8:0] d = wdata;
        wire [8:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x9 u_ram (.clk, .we, .waddr, .wdata(d[9*i +: 9]), .re, .raddr, .rdata(q[9*i +: 9]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 6 && DW == 32) begin : m
        wire [31:0] d = wdata;
        wire [31:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x32 u_ram (.clk, .we, .waddr, .wdata(d[32*i +: 32]), .re, .raddr, .rdata(q[32*i +: 32]));
        end
        assign rdata = q[DW-1:0];
    end
    else if (AW == 10 && DW == 16) begin : m
        wire [15:0] d = wdata;
        wire [15:0] q;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_1024x16 u_ram (.clk, .we, .waddr, .wdata(d[16*i +: 16]), .re, .raddr, .rdata(q[16*i +: 16]));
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
    else if (AW == 6 && DW == 64) begin : m
        wire [63:0] d = wdata;
        wire [63:0] q;
        wire [63:0] e = wmask;
        for (genvar i = 0; i < 1; i++) begin : col
            ram2p_64x64m u_ram (.clk, .we, .waddr, .wdata(d[64*i +: 64]), .wmask(e[64*i +: 64]), .re, .raddr, .rdata(q[64*i +: 64]));
        end
        assign rdata = q[DW-1:0];
    end
    else $error("no macro for this memory");
endmodule
