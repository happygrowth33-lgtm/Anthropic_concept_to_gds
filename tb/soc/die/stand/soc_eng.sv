// Stand-in of the engine node: the ports of rtl/soc/soc_eng.sv; behind the socket a node that replays the reference (nodes.h). It reads no flash and uses no ring.
`default_nettype none
module soc_eng import soc_small_pkg::*; #(
    parameter int PART_LG  = 5,                     // sizes of the benches of the expert engine (tb/engine/tb_engine.sv)
    parameter int FIFO_LG  = 7,
    parameter int BUF_LG   = 3,
    parameter int BANK_LG  = 5,
    parameter int CFG_WAIT = 64
) (
    input  wire                         clk,
    input  wire                         rst_n,      // released in step with clk
    input  wire  [3:0]                  x,
    input  wire  [4:0]                  y,
    input  wire                         die,
    input  wire  [NCH-1:0]              links_up,
    // network, second plane
    output wire                          si_valid,
    input  wire                         si_ready,
    output wire   [633:0]                si_d,
    input  wire                         so_valid,
    output wire                          so_ready,
    input  wire  [633:0]                so_d,
    output wire                         err,        // the engine has lost a page
    // copies, from the registers of the DMA (dma_regs)
    input  wire  [NCH-1:0]              cp_valid,
    output wire   [NCH-1:0]              cp_ready,
    input  wire  [75:0]                 cp_d,
    output wire  [NCH-1:0]              dn_valid,
    output wire  [NCH-1:0][7:0]         dn_tag,
    output wire  [NCH-1:0][3:0]         dn_err,
    output wire   [NCH-1:0]              er_valid,
    output wire   [NCH-1:0][21:0]        er_page,
    output wire   [NCH-1:0][1:0]         er_lane,
    output wire   [NCH-1:0][3:0]         er_code,
    input  wire                         win_open,
    input  wire  [15:0]                 win_close_in,
    input  wire  [7:0]                  share,
    input  wire  [15:0]                 cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]                  cfg_open,
    input  wire  [24:0]                 cfg_lo, cfg_hi,
    input  wire  [7:0]                  cfg_erases,
    // HBM port of every channel, as port R of hbm_ctrl
    output wire   [NCH-1:0]              hw_valid,
    input  wire  [NCH-1:0]              hw_ready,
    output wire   [NCH-1:0][24:0]        hw_addr,
    output wire   [NCH-1:0][2047:0]      hw_data,
    output wire   [NCH-1:0]              hr_valid,
    input  wire  [NCH-1:0]              hr_ready,
    output wire   [NCH-1:0][24:0]        hr_addr,
    input  wire  [NCH-1:0]              hd_valid,
    input  wire  [NCH-1:0][2047:0]      hd_data,
    input  wire  [NCH-1:0]              hw_done,    // HBM has stored one more word of this channel
    // flash
    output wire   [NCH-1:0][3:0]         ar_valid,
    input  wire  [NCH-1:0][3:0]         ar_ready,
    output wire   [NCH-1:0][3:0][13:0]   ar_id,
    output wire   [NCH-1:0][3:0][35:0]   ar_addr,
    output wire   [NCH-1:0][3:0][7:0]    ar_len,
    output wire   [NCH-1:0][3:0][8:0]    ar_user,
    input  wire  [NCH-1:0][3:0]         r_valid,
    output wire   [NCH-1:0][3:0]         r_ready,
    input  wire  [NCH-1:0][3:0][13:0]   r_id,
    input  wire  [NCH-1:0][3:0][511:0]  r_data,
    input  wire  [NCH-1:0][3:0][8:0]    r_user,
    output wire   [NCH-1:0][3:0]         aw_valid,
    input  wire  [NCH-1:0][3:0]         aw_ready,
    output wire   [NCH-1:0][3:0][66:0]   aw,         // {id, addr, len, user}
    output wire   [NCH-1:0][3:0]         w_valid,
    input  wire  [NCH-1:0][3:0]         w_ready,
    output wire   [NCH-1:0][3:0][511:0]  w,
    input  wire  [NCH-1:0][3:0]         b_valid,
    input  wire  [NCH-1:0][3:0][25:0]   b
);
    logic so_go;                                    // it may hold a word of the network
    logic [7:0] hold;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) hold <= 8'd1;
        else        hold <= {hold[6:0], hold[7] ^ hold[5] ^ hold[4] ^ hold[3]};
    assign so_go = hold[1:0] != 2'd3;
    assign so_ready = so_go;
    die_node u_node (.clk, .rst_n, .x, .y, .mi_valid(), .mi_ready(1'b0), .mi_d(), .mo_valid(1'b0), .mo_d('0), .si_valid, .si_ready, .si_d, .so_valid(so_valid && so_go), .so_d);
    assign err = '0;
    assign cp_ready = '0;
    assign dn_valid = '0;
    assign dn_tag = '0;
    assign dn_err = '0;
    assign er_valid = '0;
    assign er_page = '0;
    assign er_lane = '0;
    assign er_code = '0;
    assign hw_valid = '0;
    assign hw_addr = '0;
    assign hw_data = '0;
    assign hr_valid = '0;
    assign hr_addr = '0;
    assign ar_valid = '0;
    assign ar_id = '0;
    assign ar_addr = '0;
    assign ar_len = '0;
    assign ar_user = '0;
    assign r_ready = '0;
    assign aw_valid = '0;
    assign aw = '0;
    assign w_valid = '0;
    assign w = '0;
endmodule
`default_nettype wire
