// soc_eng: the engine node of the small die with the engine as it stands on the compute die (eng_stack): copies between flash and HBM, writes to flash, pages
// that were lost with their number. Same ports as soc_eng.sv; tb/soc/die/files.py takes one of the two.
`default_nettype none
module soc_eng import soc_small_pkg::*, eng_pkg::*; #(
    parameter int PART_LG  = 5,                     // sizes of the benches of the expert engine (tb/engine/tb_engine.sv)
    parameter int FIFO_LG  = 7,
    parameter int BUF_LG   = 3,
    parameter int BANK_LG  = 5,
    parameter int BLK_LG   = 10,                    // pages of a block of the flash, for the order of the copies (chan_port)
    parameter int CFG_WAIT = 64
) (
    input  wire                         clk,
    input  wire                         rst_n,      // released in step with clk
    input  wire  [3:0]                  x,
    input  wire  [4:0]                  y,
    input  wire                         die,
    input  wire  [NCH-1:0]              links_up,
    // network, second plane
    output wire                         si_valid,
    input  wire                         si_ready,
    output wire  [633:0]                si_d,
    input  wire                         so_valid,
    output wire                         so_ready,
    input  wire  [633:0]                so_d,
    output logic                        err,        // the engine has lost a page
    // copies, from the registers of the DMA (dma_regs)
    input  wire  [NCH-1:0]              cp_valid,
    output wire  [NCH-1:0]              cp_ready,
    input  wire  [75:0]                 cp_d,
    output logic [NCH-1:0]              dn_valid,
    output logic [NCH-1:0][7:0]         dn_tag,
    output logic [NCH-1:0][3:0]         dn_err,
    output wire  [NCH-1:0]              er_valid,
    output wire  [NCH-1:0][21:0]        er_page,
    output wire  [NCH-1:0][1:0]         er_lane,
    output wire  [NCH-1:0][3:0]         er_code,
    input  wire                         win_open,
    input  wire  [15:0]                 win_close_in,
    input  wire  [7:0]                  share,
    input  wire  [15:0]                 cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]                  cfg_open,
    input  wire  [24:0]                 cfg_lo, cfg_hi,
    input  wire  [7:0]                  cfg_erases,
    // HBM port of every channel, as port R of hbm_ctrl
    output wire  [NCH-1:0]              hw_valid,
    input  wire  [NCH-1:0]              hw_ready,
    output wire  [NCH-1:0][24:0]        hw_addr,
    output wire  [NCH-1:0][2047:0]      hw_data,
    output wire  [NCH-1:0]              hr_valid,
    input  wire  [NCH-1:0]              hr_ready,
    output wire  [NCH-1:0][24:0]        hr_addr,
    input  wire  [NCH-1:0]              hd_valid,
    input  wire  [NCH-1:0][2047:0]      hd_data,
    input  wire  [NCH-1:0]              hw_done,    // HBM has stored one more word of this channel
    // flash
    output wire  [NCH-1:0][3:0]         ar_valid,
    input  wire  [NCH-1:0][3:0]         ar_ready,
    output wire  [NCH-1:0][3:0][13:0]   ar_id,
    output wire  [NCH-1:0][3:0][35:0]   ar_addr,
    output wire  [NCH-1:0][3:0][7:0]    ar_len,
    output wire  [NCH-1:0][3:0][8:0]    ar_user,
    input  wire  [NCH-1:0][3:0]         r_valid,
    output wire  [NCH-1:0][3:0]         r_ready,
    input  wire  [NCH-1:0][3:0][13:0]   r_id,
    input  wire  [NCH-1:0][3:0][511:0]  r_data,
    input  wire  [NCH-1:0][3:0][8:0]    r_user,
    output wire  [NCH-1:0][3:0]         aw_valid,
    input  wire  [NCH-1:0][3:0]         aw_ready,
    output wire  [NCH-1:0][3:0][66:0]   aw,         // {id, addr, len, user}
    output wire  [NCH-1:0][3:0]         w_valid,
    input  wire  [NCH-1:0][3:0]         w_ready,
    output wire  [NCH-1:0][3:0][511:0]  w,
    input  wire  [NCH-1:0][3:0]         b_valid,
    input  wire  [NCH-1:0][3:0][25:0]   b
);
    wire [NCH-1:0] lost;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)          err <= 1'b0;
        else if (lost != '0) err <= 1'b1;
    eng_stack #(.NCH(NCH), .ROWS(ENG_ROWS), .BANK_LG(BANK_LG), .SLOT_LG(6), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG), .BLK_LG(BLK_LG),
        .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y({{3{5'd31}}, 5'(PORT_Y)}), .CTL_X(0), .CTL_Y(CTL_Y), .VEC_Y(VEC_Y), .LOW(LOW), .HALF(HALF_LG), .VT(VT_LG), .DIE(DIE_LG), .CFG_WAIT(CFG_WAIT)) u_stack (
        .clk, .rst_n, .my_x(x), .my_y(y), .my_die(die), .my_half(1'b0), .links_up, .si_valid, .si_ready, .si_d, .so_valid, .so_ready, .so_d,
        .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code, .win_open, .win_close_in, .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read,
        .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases, .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data, .hw_done,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user, .aw_valid, .aw_ready, .aw, .w_valid, .w_ready, .w, .b_valid, .b,
        .ev_lost(lost), .ev_fill(), .ev_tile());
endmodule
`default_nettype wire
