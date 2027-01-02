// Top of the board trial, for the block design of Vivado 2022.2 (a module reference there must be Verilog).
// One clock, one synchronous reset, AXI4-Lite in, AXI4 out. Response with error, ID and the unused signals: README.md.
`default_nettype none
module xs_copy_top #(
    parameter integer CHUNK_LG = 21,
    parameter integer ENT_LG   = 8,
    parameter integer PA_W     = 40
) (
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 clk CLK" *)
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axi:m_axi, ASSOCIATED_RESET rst_n" *)
    input  wire             clk,
    (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 rst_n RST" *)
    (* X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *)
    input  wire             rst_n,

    input  wire             s_axi_awvalid,
    output wire             s_axi_awready,
    input  wire [15:0]      s_axi_awaddr,
    input  wire [2:0]       s_axi_awprot,
    input  wire             s_axi_wvalid,
    output wire             s_axi_wready,
    input  wire [31:0]      s_axi_wdata,
    input  wire [3:0]       s_axi_wstrb,
    output wire             s_axi_bvalid,
    input  wire             s_axi_bready,
    output wire [1:0]       s_axi_bresp,
    input  wire             s_axi_arvalid,
    output wire             s_axi_arready,
    input  wire [15:0]      s_axi_araddr,
    input  wire [2:0]       s_axi_arprot,
    output wire             s_axi_rvalid,
    input  wire             s_axi_rready,
    output wire [31:0]      s_axi_rdata,
    output wire [1:0]       s_axi_rresp,

    output wire             m_axi_awvalid,
    input  wire             m_axi_awready,
    output wire [PA_W-1:0]  m_axi_awaddr,
    output wire [7:0]       m_axi_awlen,
    output wire [2:0]       m_axi_awsize,
    output wire [1:0]       m_axi_awburst,
    output wire             m_axi_awlock,
    output wire [3:0]       m_axi_awcache,
    output wire [2:0]       m_axi_awprot,
    output wire [3:0]       m_axi_awqos,
    output wire             m_axi_wvalid,
    input  wire             m_axi_wready,
    output wire [127:0]     m_axi_wdata,
    output wire [15:0]      m_axi_wstrb,
    output wire             m_axi_wlast,
    input  wire             m_axi_bvalid,
    output wire             m_axi_bready,
    input  wire [1:0]       m_axi_bresp,
    output wire             m_axi_arvalid,
    input  wire             m_axi_arready,
    output wire [PA_W-1:0]  m_axi_araddr,
    output wire [7:0]       m_axi_arlen,
    output wire [2:0]       m_axi_arsize,
    output wire [1:0]       m_axi_arburst,
    output wire             m_axi_arlock,
    output wire [3:0]       m_axi_arcache,
    output wire [2:0]       m_axi_arprot,
    output wire [3:0]       m_axi_arqos,
    input  wire             m_axi_rvalid,
    output wire             m_axi_rready,
    input  wire [127:0]     m_axi_rdata,
    input  wire [1:0]       m_axi_rresp,
    input  wire             m_axi_rlast
);
    wire        reg_valid, reg_ready, reg_write, late, quiet;
    wire [23:0] reg_addr;
    wire [31:0] reg_wdata, reg_rdata;
    wire [3:0]  reg_strb;

    assign m_axi_awsize  = 3'd4;        // 16 bytes per beat
    assign m_axi_arsize  = 3'd4;
    assign m_axi_awburst = 2'b01;       // INCR
    assign m_axi_arburst = 2'b01;
    assign m_axi_awlock  = 1'b0;
    assign m_axi_arlock  = 1'b0;
    assign m_axi_awcache = 4'b0011;     // normal memory, not cached, may be buffered
    assign m_axi_arcache = 4'b0011;
    assign m_axi_awprot  = 3'b000;
    assign m_axi_arprot  = 3'b000;
    assign m_axi_awqos   = 4'd0;
    assign m_axi_arqos   = 4'd0;

    xs_axil #(.ADDR_W(16)) u_axil (
        .clk(clk), .rst_n(rst_n),
        .s_awvalid(s_axi_awvalid), .s_awready(s_axi_awready), .s_awaddr(s_axi_awaddr),
        .s_wvalid(s_axi_wvalid), .s_wready(s_axi_wready), .s_wdata(s_axi_wdata), .s_wstrb(s_axi_wstrb),
        .s_bvalid(s_axi_bvalid), .s_bready(s_axi_bready), .s_bresp(s_axi_bresp),
        .s_arvalid(s_axi_arvalid), .s_arready(s_axi_arready), .s_araddr(s_axi_araddr),
        .s_rvalid(s_axi_rvalid), .s_rready(s_axi_rready), .s_rdata(s_axi_rdata), .s_rresp(s_axi_rresp),
        .reg_valid(reg_valid), .reg_ready(reg_ready), .reg_write(reg_write), .reg_addr(reg_addr),
        .reg_wdata(reg_wdata), .reg_strb(reg_strb), .reg_rdata(reg_rdata), .late(late));

    xs_copy #(.CHUNK_LG(CHUNK_LG), .ENT_LG(ENT_LG), .PA_W(PA_W)) u_copy (
        .clk(clk), .rst_n(rst_n),
        .reg_valid(reg_valid), .reg_ready(reg_ready), .reg_write(reg_write), .reg_addr(reg_addr),
        .reg_wdata(reg_wdata), .reg_strb(reg_strb), .reg_rdata(reg_rdata), .reg_late(late), .quiet(quiet),
        .m_arvalid(m_axi_arvalid), .m_arready(m_axi_arready), .m_araddr(m_axi_araddr), .m_arlen(m_axi_arlen),
        .m_rvalid(m_axi_rvalid), .m_rready(m_axi_rready), .m_rdata(m_axi_rdata), .m_rresp(m_axi_rresp), .m_rlast(m_axi_rlast),
        .m_awvalid(m_axi_awvalid), .m_awready(m_axi_awready), .m_awaddr(m_axi_awaddr), .m_awlen(m_axi_awlen),
        .m_wvalid(m_axi_wvalid), .m_wready(m_axi_wready), .m_wdata(m_axi_wdata), .m_wstrb(m_axi_wstrb), .m_wlast(m_axi_wlast),
        .m_bvalid(m_axi_bvalid), .m_bready(m_axi_bready), .m_bresp(m_axi_bresp));
endmodule
`default_nettype wire
