// hbf_mcu: the processor of the base die: the core of the compute die (ctl_core, without its packet interface), a ROM, two images, a RAM for data, and
// hbf_mcu_mid with everything else. One per stack, in the reference clock: 100 to 200 MHz are plenty for what it does, and the clock is there as
// long as the always-on supply is.
//
// It does what has no hurry and no circuit: it reads the temperatures of the core dies, watches all channels, tests registers and memories, keeps a
// log and takes new programs. No read, write, reset, throttling or alarm of the die waits for it (docs/design/hbf_ctl.md).
//
//   core: 0x0200_0000 ROM 4 KiB; 0x1000_0000 image in use, like a ROM; + 2**BANK_LG data; 0x3000_0000 registers of hbf_mcu_mid
`default_nettype none
module hbf_mcu
    import hbf_die_pkg::*;
#(
    parameter int NCH      = 16,
    parameter int LEFT     = NCH / 2,                   // as in hbf_die_aon
    parameter int FAR      = 8,
    parameter int NTS      = 16,                        // sensors of the core dies
    parameter int BANK_LG  = 15,                        // bytes of an image, and of the RAM for data
    parameter int UP_LG    = 2,                         // hbf_mcu_ch
    parameter int LIMIT    = 2048,                      // hbf_mcu_link
    parameter int LIFE     = 10_000_000,                // hbf_mcu_heat
    parameter int WD_START = 1 << 22,                   // cycles after which the watchdog bites the first time; the second time it starts the core again
    parameter int UART_DIV = 868,                       // 115,200 baud at 100 MHz
    localparam int AW      = BANK_LG - 2
) (
    input  wire                     refclk,
    input  wire                     por_n,
    input  wire                     vdd_ok,
    input  wire  [3:0]              strap,
    // heat, pins of the stack
    input  wire  [7:0]              tj,
    output logic [7:0]              tj_aon,             // for hbf_die_aon in place of tj
    input  wire  [NTS-1:0][9:0]     ts,
    input  wire                     ready,
    input  wire                     cattrip_aon,        // of hbf_die_aon
    output logic                    cattrip,            // for the pin
    input  wire  [1:0]              temp_range,
    // between hbf_die_aon (a) and the bands (b), [0] left, [1] right
    /* verilator lint_off SYNCASYNCNET */               // a bundle with a reset in it
    input  all_t [1:0]              a_all,
    /* verilator lint_on SYNCASYNCNET */
    output all_t [1:0]              b_all,
    input  cmd_t [1:0][FAR-1:0]     a_cmd,
    input  rsp_t [1:0][FAR-1:0]     b_rsp,
    output logic [1:0][FAR-1:0]     b_dn,
    input  wire  [1:0][FAR-1:0]     b_up,
    // test port: JTAG of the debug module (pins of the DA port), console
    input  wire                     test_en,
    input  wire                     tck,
    input  wire                     tms,
    /* verilator lint_off SYNCASYNCNET */               // an assertion of the open debug module samples it
    input  wire                     trst_n,
    /* verilator lint_on SYNCASYNCNET */
    input  wire                     tdi,
    output logic                    tdo,
    output logic                    tdo_oe,
    input  wire                     uart_rx,
    output logic                    uart_tx
);
    logic                   core_rst_n, hang;
    logic [15:0]            core_strap;
    logic [5:0]             irq;
    logic                   reg_valid, reg_ready, reg_write;
    logic [23:0]            reg_addr;
    logic [31:0]            reg_wdata, reg_rdata;
    logic [3:0]             reg_strb;
    logic                   rom_re;
    logic [9:0]             rom_a;
    logic [31:0]            rom_q;
    logic [1:0]             ram_ce, ram_we;             // [0] image, [1] data
    logic [1:0][3:0]        ram_be;
    logic [1:0][AW-1:0]     ram_a;
    logic [1:0][31:0]       ram_d, ram_q;
    logic [1:0]             m_ce, m_we;
    logic [1:0][3:0]        m_be;
    logic [1:0][AW-1:0]     m_a;
    logic [1:0][31:0]       m_d, m_q;

    hbf_mcu_mid #(.NCH(NCH), .LEFT(LEFT), .FAR(FAR), .NTS(NTS), .BANK_LG(BANK_LG), .UP_LG(UP_LG), .LIMIT(LIMIT), .LIFE(LIFE)) u_mid (.clk(refclk), .por_n, .vdd_ok,
        .strap, .tj, .tj_aon, .ts, .ready, .cattrip_aon, .cattrip, .temp_range, .a_all, .b_all, .a_cmd, .b_rsp, .b_dn, .b_up,
        .core_rst_n, .hang, .core_strap, .irq, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata,
        .c_ce(ram_ce[0]), .c_we(ram_we[0]), .c_be(ram_be[0]), .c_a(ram_a[0]), .c_d(ram_d[0]), .c_q(ram_q[0]), .m_ce, .m_we, .m_be, .m_a, .m_d, .m_q);

    ctl_core #(.PKT(1'b0), .NSTK(1), .RAM_LG(BANK_LG + 1), .BANK_LG(1), .UART_DIV(UART_DIV), .WD_START(WD_START), .REG_LIMIT(3 * LIMIT)) u_ctl (
        .clk(refclk), .rst_n(core_rst_n), .strap(core_strap), .test_en, .tck, .tms, .trst_n, .tdi, .tdo, .tdo_oe,
        .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q,
        .pkm_we(), .pkm_wa(), .pkm_d(), .pkm_re(), .pkm_ra(), .pkm_q('0), .uart_rx, .uart_tx,
        .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .irq_i({9'd0, irq}),
        .st_resetsb_n(), .st_resetbd_n(), .st_refclk_en(), .st_strap(), .st_chipid(), .st_ready(1'b0), .st_cattrip(1'b0), .st_temp('0),
        .si_valid(), .si_ready(1'b0), .si_d(), .so_valid(1'b0), .so_d('0), .hang, .sleeping());

    hbf_mcu_rom u_rom (.clk(refclk), .re(rom_re), .a(rom_a), .q(rom_q));
    for (genvar b = 0; b < 3; b++) begin : ram              // two images, data
        logic           ce, we;
        logic [3:0]     be;
        logic [AW-1:0]  ad;
        logic [31:0]    d, q;
        if (b < 2) begin : g
            assign {ce, we, be, ad, d} = {m_ce[b], m_we[b], m_be[b], m_a[b], m_d[b]};
            assign m_q[b] = q;
        end else begin : g
            assign {ce, we, be, ad, d} = {ram_ce[1], ram_we[1], ram_be[1], ram_a[1], ram_d[1]};
            assign ram_q[1] = q;
        end
        for (genvar i = 0; i < 4; i++) begin : byt          // one port in the layout: never read and written at once
            ram_1r1w #(.AW(AW), .DW(8)) u_ram (.clk(refclk), .we(ce && we && be[i]), .waddr(ad), .wdata(d[8*i +: 8]), .re(ce && !we), .raddr(ad), .rdata(q[8*i +: 8]));
        end
    end
endmodule
`default_nettype wire
