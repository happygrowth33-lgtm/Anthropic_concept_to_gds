// soc_eng: the engine node of the small die: adapter, expert engine, and for every flash channel the one order of its two users of the HBM port.
//
//   network <==> eng_adapter ==> eng_act_half ==> expert_engine <==> flash
//                                                  ring  hw/hr/hd ==> chan_mem ==> ring_link ==> port
//                                 store of down results  pw/pr/pd ==> chan_store ==> chan_mem
//
// First version: the engine has the strips inside and no wires for copies, so a copy command is answered with "refused" here (dn_err 2), nothing is written to
// flash, and pages that are lost come without their number. soc_eng_stack.sv is the same module with eng_stack inside, which can all this.
`default_nettype none
module soc_eng import soc_small_pkg::*, eng_pkg::*; #(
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
    // ------------------------------------------------------------ adapter
    logic [E_W:0]            cfg_nf, cfg_nr;
    logic [G_W-1:0]          cfg_first;
    logic [K_W-1:0]          cfg_ktop;
    logic                    cfg_s32;
    logic [1:0][5:0]         cfg_grps, cfg_pad;
    logic [1:0][6:0]         cfg_units;
    logic [1:0][15:0]        cfg_pages;
    logic signed [5:0]       cfg_exp_i, cfg_exp_o, cfg_exp_d;
    logic [HA_W:0]           cfg_ring;
    logic [HM_W-1:0]         cfg_rwords, cfg_rdown;
    logic [1:0][NQ-1:0]      cfg_qmask;
    logic [1:0][NS-1:0]      cfg_smask;
    logic [1:0]              cfg_lead;
    logic [NQ-1:0][XB_W-1:0] cfg_qa;
    logic [NS-1:0][XB_W-1:0] cfg_sa;
    logic                    ly_valid, ly_ready, x_valid, x_ready, xw_valid, c_valid, c_ready, c_last, layer_done;
    logic [PG_W-1:0]         ly_page;
    logic [HM_W-1:0]         ly_res;
    logic [16:0]             x_word;
    logic [575:0]            x_data;
    logic [TOK_W-1:0]        xw_token, c_token;
    logic [LN_W-1:0]         xw_line;
    logic [3:0][71:0]        xw_data;
    logic [K_W-1:0]          c_slot;
    logic [G_W-1:0]          c_expert;
    logic [15:0]             c_gate;
    logic [NCH-1:0]            o_valid, o_ready, o_last;
    logic [NCH-1:0][TOK_W-1:0] o_token;
    logic [NCH-1:0][GD_W+1:0]  o_index;
    logic [NCH-1:0][7:0][31:0] o_data;
    logic [NCH-1:0][3:0]       ev_fatal, ev_refresh, ev_valid;
    logic [NCH-1:0][3:0][26:0] ev_d;
    logic [24:0]               store_base;
    always_comb begin
        ev_valid = ev_fatal | ev_refresh;
        for (int c = 0; c < NCH; c++) for (int l = 0; l < 4; l++) ev_d[c][l] = {ev_fatal[c][l], 26'd0};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                err <= 1'b0;
        else if (ev_fatal != '0)   err <= 1'b1;
    eng_adapter #(.NCH(NCH), .HA_W(HA_W), .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y({{3{5'd31}}, 5'(PORT_Y)}), .CTL_X(0), .CTL_Y(CTL_Y), .VEC_Y(VEC_Y), .LOW(LOW), .HALF(HALF_LG), .VT(VT_LG),
        .DIE(DIE_LG), .CFG_WAIT(CFG_WAIT)) u_adapter (
        .clk, .rst_n, .my_x(x), .my_y(y), .my_die(die), .my_half(1'b0), .links_up, .si_valid, .si_ready, .si_d, .so_valid, .so_ready, .so_d,
        .cfg_nf, .cfg_nr, .cfg_first, .cfg_ktop, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages, .cfg_exp_i, .cfg_exp_o, .cfg_exp_d, .cfg_ring, .cfg_rwords, .cfg_rdown,
        .cfg_qmask, .cfg_smask, .cfg_lead, .cfg_ahead(), .cfg_qa, .cfg_sa, .eng_idle(1'b1),            // one set of constants, written once before the first layer
        .ly_valid, .ly_ready, .ly_page, .ly_res, .x_valid, .x_ready, .x_word, .x_data, .c_valid, .c_ready, .c_token, .c_slot, .c_expert, .c_gate, .c_last, .layer_done,
        .o_valid, .o_ready, .o_token, .o_index, .o_last, .o_data, .ev_valid, .ev_d,
        .cp_valid(), .cp_ready('0), .cp_d(), .dn_valid('0), .dn_tag('0), .dn_err('0), .er_valid('0), .er_page('0), .er_lane('0), .er_code('0), .store_base);
    eng_act_half u_half (.clk, .rst_n, .x_valid, .x_ready, .x_word, .x_data, .xw_valid, .xw_token, .xw_line, .xw_data);

    // ------------------------------------------------------------ engine
    logic [NCH-1:0]             s_hw_valid, s_hw_ready, s_hr_valid, s_hr_ready, s_hd_valid, pw_valid, pw_ready, pr_valid, pr_ready, pd_valid;
    logic [NCH-1:0][HM_W-1:0]   s_hw_addr, s_hr_addr;
    logic [NCH-1:0][2047:0]     s_hw_data, s_hd_data;
    logic [NCH-1:0][PS_W-1:0]   pw_addr, pr_addr;
    logic [NCH-1:0][511:0]      pw_data, pd_data;
    expert_engine #(.NCH(NCH), .ROWS(ENG_ROWS), .BANK_LG(BANK_LG), .SLOT_LG(6), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HAD_W(HM_W), .BUF_LG(BUF_LG)) u_engine (
        .clk, .rst_n, .cfg_nf, .cfg_nr, .cfg_first, .cfg_ktop, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages, .cfg_exp_i, .cfg_exp_o, .cfg_exp_d, .cfg_ring, .cfg_rwords, .cfg_rdown,
        .cfg_qmask, .cfg_smask, .cfg_lead, .cfg_qa, .cfg_sa, .ly_valid, .ly_ready, .ly_page, .ly_res, .xw_valid, .xw_token, .xw_line, .xw_data,
        .c_valid, .c_ready, .c_token, .c_slot, .c_expert, .c_gate, .c_last, .layer_done, .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .hw_valid(s_hw_valid), .hw_ready(s_hw_ready), .hw_addr(s_hw_addr), .hw_data(s_hw_data), .hr_valid(s_hr_valid), .hr_ready(s_hr_ready), .hr_addr(s_hr_addr),
        .hd_valid(s_hd_valid), .hd_data(s_hd_data), .pw_valid, .pw_ready, .pw_addr, .pw_data, .pr_valid, .pr_ready, .pr_addr, .pd_valid, .pd_data,
        .o_valid, .o_ready, .o_token, .o_index, .o_last, .o_data, .ev_fatal, .ev_refresh, .ev_tile());

    // ------------------------------------------------------------ HBM port of every channel
    for (genvar c = 0; c < NCH; c++) begin : g_ch
        logic          cw_valid, cw_ready, cr_valid, cr_ready, cd_valid;
        logic [24:0]   cw_addr, cr_addr;
        logic [2047:0] cw_data, cd_data;
        chan_store #(.A_W(25)) u_store (.clk, .rst_n, .cfg_gd(cfg_grps[1][4:0]), .base(store_base),
            .pw_valid(pw_valid[c]), .pw_ready(pw_ready[c]), .pw_addr(pw_addr[c]), .pw_data(pw_data[c]), .pr_valid(pr_valid[c]), .pr_ready(pr_ready[c]), .pr_addr(pr_addr[c]),
            .pd_valid(pd_valid[c]), .pd_data(pd_data[c]), .cw_valid, .cw_ready, .cw_addr, .cw_data, .cr_valid, .cr_ready, .cr_addr, .cd_valid, .cd_data, .ev_fill());
        chan_mem #(.A_W(25), .HAD_W(HM_W)) u_mem (.clk, .rst_n,
            .s_hw_valid(s_hw_valid[c]), .s_hw_ready(s_hw_ready[c]), .s_hw_addr(s_hw_addr[c]), .s_hw_data(s_hw_data[c]), .s_hr_valid(s_hr_valid[c]), .s_hr_ready(s_hr_ready[c]),
            .s_hr_addr(s_hr_addr[c]), .s_hd_valid(s_hd_valid[c]), .s_hd_data(s_hd_data[c]),
            .cw_valid, .cw_ready, .cw_addr, .cw_data, .soon(1'b0), .cr_valid, .cr_ready, .cr_addr, .cd_valid, .cd_data,
            .hw_valid(hw_valid[c]), .hw_ready(hw_ready[c]), .hw_addr(hw_addr[c]), .hw_data(hw_data[c]), .hr_valid(hr_valid[c]), .hr_ready(hr_ready[c]), .hr_addr(hr_addr[c]),
            .hd_valid(hd_valid[c]), .hd_data(hd_data[c]));
    end

    // ------------------------------------------------------------ copies: refused
    assign cp_ready = '1;
    assign {er_valid, er_page, er_lane, er_code} = '0;
    assign {aw_valid, aw, w_valid, w} = '0;
    assign dn_err   = {NCH{4'd2}};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) dn_valid <= '0;
        else        dn_valid <= cp_valid;
    always_ff @(posedge clk) for (int c = 0; c < NCH; c++) dn_tag[c] <= cp_d[75 -: 8];
endmodule
`default_nettype wire
