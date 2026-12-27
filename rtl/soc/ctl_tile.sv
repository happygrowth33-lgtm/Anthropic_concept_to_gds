// ctl_tile: the controller of a compute die with everything that belongs to it: ctl_core, its memories, the way of the register bus into the clock of the
// strips, the registers of the DMA for both flash stacks and the two register chains to the 32 flash links. The mesh socket and the pins of the base dies
// come out as they are at ctl_core (clock of the controller).
`default_nettype none
module ctl_tile #(
    parameter     ROM_FILE   = "rom.hex",
    parameter int NC         = 32,                  // flash channels, 16 per stack
    parameter int NSTK       = 2,
    parameter int UART_DIV   = 4340,
    parameter int WD_START   = 1 << 26,
    parameter int REG_LIMIT  = 4096,
    parameter int SEND_LIMIT = 1 << 20,
    parameter int READ_LIMIT = 1 << 16,
    parameter int XN         = 10,                  // shape of the mesh and of the memory, see pkt_if; here the chip's
    parameter int YN         = 13,
    parameter logic [9:0]  ATT_X = 10'h1FE,
    parameter logic [16:0] ATT_Y = 17'h0_0F1E,
    parameter logic [9:0]  VEC_X = 10'h1FE,
    parameter logic [16:0] VEC_Y = 17'h0_0040,
    parameter logic [16:0] ENG_Y = 17'h0_0110,
    parameter int MY_Y       = 6,
    parameter int NEAR0      = 5,
    parameter int FAR0       = 0,
    parameter int NEAR1      = 7,
    parameter int FAR1       = 12,
    parameter int PORT_LG    = 4,
    localparam int NW        = (NC + 15) / 16
) (
    input  wire                 clk,                // 500 MHz
    input  wire                 rst_n,
    input  wire                 s_clk,              // clock of the strips, 1 GHz
    input  wire                 s_rst_n,
    input  wire  [15:0]         strap,
    input  wire                 tck, tms, trst_n, tdi,
    output logic                tdo, tdo_oe,
    input  wire                 uart_rx,
    output logic                uart_tx,
    input  wire  [14:0]         irq_i,              // free lines of the core, see docs/design/ctl.md; 2, 3 and 6 are made here
    // base dies
    output logic [NSTK-1:0]      st_resetsb_n, st_resetbd_n, st_refclk_en,
    output logic [NSTK-1:0][3:0] st_strap,
    output logic [NSTK-1:0][2:0] st_chipid,
    input  wire  [NSTK-1:0]      st_ready, st_cattrip,
    input  wire  [NSTK-1:0][1:0] st_temp,
    // mesh
    output logic                si_valid,
    input  wire                 si_ready,
    output logic [633:0]        si_d,
    input  wire                 so_valid,
    input  wire  [633:0]        so_d,
    // clock of the strips: DMA of every channel
    output logic [NC-1:0]       cp_valid,
    input  wire  [NC-1:0]       cp_ready,
    output logic [75:0]         cp_d,
    input  wire  [NC-1:0]       dn_valid,
    input  wire  [NC-1:0][7:0]  dn_tag,
    input  wire  [NC-1:0][3:0]  dn_err,
    input  wire  [NC-1:0]       er_valid,
    input  wire  [NC-1:0][21:0] er_page,
    input  wire  [NC-1:0][1:0]  er_lane,
    input  wire  [NC-1:0][3:0]  er_code,
    output logic [NW-1:0]       win_open,
    output logic [NW-1:0][15:0] win_close_in,
    output logic [7:0]          share,
    output logic [15:0]         cfg_t_prog, cfg_t_erase, cfg_t_read,
    output logic [7:0]          cfg_open,
    output logic [24:0]         cfg_lo, cfg_hi,
    output logic [7:0]          cfg_erases,
    // clock of the strips: register chain of the flash links of each stack
    output logic [NW-1:0]       ch_v,
    output logic [NW-1:0][52:0] ch_o,
    input  wire  [NW-1:0]       ca_v,
    input  wire  [NW-1:0][31:0] ca_i,
    input  wire  [NW-1:0]       link_irq,

    output logic                hang,
    output logic                sleeping
);
    logic              rom_re, pkm_we, pkm_re;
    logic [9:0]        rom_a;
    logic [31:0]       rom_q;
    logic [3:0]        ram_ce, ram_we;
    logic [3:0][3:0]   ram_be;
    logic [3:0][12:0]  ram_a;
    logic [3:0][31:0]  ram_d, ram_q;
    logic [6:0]        pkm_wa, pkm_ra;
    logic [604:0]      pkm_d, pkm_q;
    logic              reg_valid, reg_ready, reg_write, dma_irq;
    logic [23:0]       reg_addr;
    logic [31:0]       reg_wdata, reg_rdata;
    logic [3:0]        reg_strb;
    ctl_core #(.PKT(1'b1), .NSTK(NSTK), .UART_DIV(UART_DIV), .WD_START(WD_START), .REG_LIMIT(REG_LIMIT), .SEND_LIMIT(SEND_LIMIT), .READ_LIMIT(READ_LIMIT),
        .XN(XN), .YN(YN), .ATT_X(ATT_X), .ATT_Y(ATT_Y), .VEC_X(VEC_X), .VEC_Y(VEC_Y), .ENG_Y(ENG_Y), .MY_Y(MY_Y), .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1), .PORT_LG(PORT_LG)) u_core (
        .clk, .rst_n, .strap, .test_en(1'b0), .tck, .tms, .trst_n, .tdi, .tdo, .tdo_oe, .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q,
        .pkm_we, .pkm_wa, .pkm_d, .pkm_re, .pkm_ra, .pkm_q, .uart_rx, .uart_tx, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata,
        .irq_i({irq_i[14:7], dma_irq, irq_i[5:4], 2'(link_irq), irq_i[1:0]}),      // straight into the synchronisers of the core, no gate before them
        .st_resetsb_n, .st_resetbd_n, .st_refclk_en, .st_strap, .st_chipid, .st_ready, .st_cattrip, .st_temp, .si_valid, .si_ready, .si_d, .so_valid, .so_d, .hang, .sleeping);
    ctl_mem #(.ROM_FILE(ROM_FILE)) u_mem (.clk, .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q, .pkm_we, .pkm_wa, .pkm_d, .pkm_re, .pkm_ra, .pkm_q);

    // register bus in the clock of the strips: slot 0 registers of the DMA, 1 and 2 the chains; every other slot answers 0
    logic              b_valid, b_ready, b_write, d_ready, nobody;
    logic [23:0]       b_addr;
    logic [31:0]       b_wdata, b_rdata, d_rdata;
    logic [3:0]        b_strb;
    logic [NW-1:0]     c_ready;
    logic [NW-1:0][31:0] c_rdata;
    reg_cdc u_cdc (.a_clk(clk), .a_rst_n(rst_n), .a_valid(reg_valid), .a_ready(reg_ready), .a_write(reg_write), .a_addr(reg_addr), .a_wdata(reg_wdata), .a_strb(reg_strb),
        .a_rdata(reg_rdata), .b_clk(s_clk), .b_rst_n(s_rst_n), .b_valid, .b_ready, .b_write, .b_addr, .b_wdata, .b_strb, .b_rdata);
    dma_regs #(.NC(NC)) u_dma (.clk(s_clk), .rst_n(s_rst_n), .reg_valid(b_valid && b_addr[23:20] == 4'd0), .reg_ready(d_ready), .reg_write(b_write), .reg_addr(b_addr[19:0]),
        .reg_wdata(b_wdata), .reg_strb(b_strb), .reg_rdata(d_rdata), .irq(dma_irq), .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code,
        .win_open, .win_close_in, .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases);
    for (genvar w = 0; w < NW; w++) begin : chain
        csr_chain u_chain (.clk(s_clk), .rst_n(s_rst_n), .reg_valid(b_valid && b_addr[23:20] == 4'(w + 1)), .reg_ready(c_ready[w]), .reg_write(b_write), .reg_addr(b_addr[19:0]),
            .reg_wdata(b_wdata), .reg_rdata(c_rdata[w]), .ch_v(ch_v[w]), .ch_o(ch_o[w]), .ca_v(ca_v[w]), .ca_i(ca_i[w]), .lost());
    end
    always_ff @(posedge s_clk or negedge s_rst_n)
        if (!s_rst_n) nobody <= 1'b0;
        else          nobody <= b_valid && int'(b_addr[23:20]) > NW && !nobody;
    always_comb begin
        b_ready = nobody || (d_ready && b_addr[23:20] == 4'd0);
        b_rdata = b_addr[23:20] == 4'd0 ? d_rdata : '0;
        for (int w = 0; w < NW; w++) if (b_addr[23:20] == 4'(w + 1)) {b_ready, b_rdata} = {c_ready[w], c_rdata[w]};
    end
endmodule
`default_nettype wire
