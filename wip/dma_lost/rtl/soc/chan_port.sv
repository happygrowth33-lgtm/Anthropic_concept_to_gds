// chan_port: what stands between a channel strip and its HBM port: the DMA of the channel (chan_dma), its memories, and the one order of all clients
// of the port (chan_mem). With no command given every wire of the strip's HBM side passes through as if this block were not there.
//
//   npu_strip  hw/hr/hd ======================> chan_mem ==> HBM port
//              fw  words of a copy ==> chan_dma ==>|           (flash -> HBM)
//              cu  <================== chan_dma <==|           (HBM -> flash: orders, addresses and data on the wires of the down results)
//              cs  answers, places ==> chan_dma
`default_nettype none
module chan_port #(
    parameter int A_W     = 25,                 // words of 256 bytes in the port
    parameter int HAD_W   = 24,                 // address of the strip
    parameter int BLK_LG  = 10,                 // pages of a block
    parameter int BANK_LG = 5,                  // planes of a lane
    parameter int RT_LG   = 10                  // reads of the strip that may be under way in HBM
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // level: the compute die's end of the link is in reset (!link_rst_n of npu_link_csr), as fast as cs comes down the strip. Pages for the flash that are under
    // way end with er_code 14, the others follow when it is over. What is read from the flash is asked for again by the read lanes, not here
    input  wire                 lost,
    // settings, stand still while commands are under way; times in units of 64 cycles like win_close_in
    input  wire  [15:0]         cfg_t_prog,     // a page may start only if the window is open for longer than this: program + way there
    input  wire  [15:0]         cfg_t_erase,    // page 0 of a block needs this on top
    input  wire  [15:0]         cfg_t_read,     // the same for an order of pages to read
    input  wire  [7:0]          cfg_open,       // pages sent to the flash and not answered, 1 .. 128; the base die has room for 64
    input  wire  [7:0]          cfg_erases,     // pages 0 among them, which erase a block first; the base die lets 16 planes do that at a time
    input  wire  [A_W-1:0]      cfg_lo, cfg_hi, // copies and lists may touch the words cfg_lo <= word < cfg_hi of HBM
    // commands
    input  wire                 cp_valid,
    output logic                cp_ready,
    input  wire  [75:0]         cp_d,           // {tag 8, win, list, write, page 22, lane 2, word 25, count 16}
    input  wire                 win_open,
    input  wire  [15:0]         win_close_in,
    input  wire  [7:0]          share,
    output logic                dn_valid,
    output logic [7:0]          dn_tag,
    output logic [3:0]          dn_err,         // 0 good, 1 pages have failed, 2 refused, nothing was done
    output logic                er_valid,       // a page that failed, before the dn_valid of its command
    output logic [21:0]         er_page,
    output logic [1:0]          er_lane,
    output logic [3:0]          er_code,        // status of the base die; 14: the link was lost before its answer; 15: this item of a list was refused here
    // strip: its HBM port
    input  wire                 s_hw_valid,
    output logic                s_hw_ready,
    input  wire  [HAD_W-1:0]    s_hw_addr,
    input  wire  [2047:0]       s_hw_data,
    input  wire                 s_hr_valid,
    output logic                s_hr_ready,
    input  wire  [HAD_W-1:0]    s_hr_addr,
    output logic                s_hd_valid,
    output logic [2047:0]       s_hd_data,
    // strip: copies
    input  wire                 fw_valid,       // s_hw_data is a word of a copy, a beat of lanes 3, 2, 1, 0; never together with s_hw_valid
    output logic                fw_ready,
    output logic [2:0]          cu_k,           // 0 nothing, 1 address, 2 order, 3 question, 4 .. 7 data for lane 0 .. 3; taken when cu_ready
    output logic [127:0]        cu_d,
    input  wire                 cu_ready,       // does not depend on cu_k
    input  wire  [7:0]          cs,             // {4 bits of a message, a beat has left the lane 3, 2, 1, 0}
    // HBM
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [A_W-1:0]      hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [A_W-1:0]      hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data
);
    localparam int PL_LG = BANK_LG + 2, P_W = 9 + 22 - BANK_LG + A_W;
    logic             cw_valid, cw_ready, soon, cr_valid, cr_ready, cd_valid, t_we, t_re, p_we, p_re;
    logic [A_W-1:0]   cw_addr, cr_addr;
    logic [2047:0]    cw_data, cd_data;
    logic [5:0]       w_wa, w_ra;
    logic [3:0]       w_re, t_ra;
    logic [3:0][3:0]  t_wa;
    logic [3:0][511:0] t_wd, t_rd, w_rd;
    logic [PL_LG-1:0] p_wa, p_ra;
    logic [P_W-1:0]   p_wd, p_rd;
    chan_dma #(.A_W(A_W), .BLK_LG(BLK_LG), .BANK_LG(BANK_LG)) u_dma (.fw_data(s_hw_data), .*);
    chan_mem #(.A_W(A_W), .HAD_W(HAD_W), .RT_LG(RT_LG)) u_mem (.*);
    for (genvar b = 0; b < 4; b++) begin : bank
        ram_1r1w #(.AW(6), .DW(512)) u_w (.clk, .we(cd_valid), .waddr(w_wa), .wdata(cd_data[512*b +: 512]), .re(w_re[b]), .raddr(w_ra), .rdata(w_rd[b]));    // HBM -> flash, lists
        ram_1r1w #(.AW(4), .DW(512)) u_t (.clk, .we(t_we), .waddr(t_wa[b]), .wdata(t_wd[b]), .re(t_re), .raddr(t_ra), .rdata(t_rd[b]));                       // flash -> HBM
    end
    ram_1r1w #(.AW(PL_LG), .DW(P_W)) u_p (.clk, .we(p_we), .waddr(p_wa), .wdata(p_wd), .re(p_re), .raddr(p_ra), .rdata(p_rd));
endmodule
`default_nettype wire
