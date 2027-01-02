// eng_stack: the expert engine of one flash stack as it stands on the compute die: adapter, dispatcher, activation store and the channels with their copies (docs/design/soc.md, 11).
//
//   network <==> eng_adapter ==> activation store ==> npu_disp ==> chain ==> strip 0 ==> strip 1 ==> ...
//                     ^  sums of the channels, events                        |  ^ flash (AXI)
//                     +<=====================================================+  v
//                                                              chan_end (copies, down results) ==> HBM port of the channel (ring link)
//
// The same blocks as in expert_engine, with what that one ties off: the wires for copies, the writes to flash and the number of a page that was lost. The activation store takes a whole
// packet of 128 numbers in a cycle: two RAMs side by side, of which the dispatcher reads one at a time. So the adapter never makes the network wait.
// Settings go from strip to strip through a register each, as on the die; the adapter waits CFG_WAIT cycles after it has changed them.
`default_nettype none
module eng_stack import eng_pkg::*; #(
    parameter int NCH      = 16,                // sizes of the engine, see expert_engine
    parameter int ROWS     = 32,
    parameter int BANK_LG  = 5,
    parameter int SLOT_LG  = 6,
    parameter int XA_W     = 12,
    parameter int PART_LG  = 7,
    parameter int HA_W     = 20,
    parameter int FIFO_LG  = 9,
    parameter int BUF_LG   = 5,
    parameter int C_LG     = 3,
    parameter int BLK_LG   = 10,                // see chan_port
    parameter int PORT_LG  = 4,                 // place in the network, see eng_adapter
    parameter int COL_LG   = 3,
    parameter logic [3:0][4:0] ROW_Y = {5'd12, 5'd7, 5'd0, 5'd5},
    parameter int CTL_X    = 0,
    parameter int CTL_Y    = 6,
    parameter int VEC_Y    = 6,
    parameter int LOW      = 2,
    parameter int HALF     = 1,
    parameter int VT       = 3,
    parameter int DIE      = 1,
    parameter int CFG_WAIT = 64,
    parameter int EV_PLACE = 4
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  [3:0]                  my_x,
    input  wire  [4:0]                  my_y,
    input  wire                         my_die,
    input  wire                         my_half,
    input  wire  [NCH-1:0]              links_up,
    // network, second plane
    output logic                        si_valid,
    input  wire                         si_ready,
    output logic [633:0]                si_d,
    input  wire                         so_valid,
    output logic                        so_ready,
    input  wire  [633:0]                so_d,
    // copies: commands of dma_regs, its settings
    input  wire  [NCH-1:0]              cp_valid,
    output logic [NCH-1:0]              cp_ready,
    input  wire  [75:0]                 cp_d,
    output logic [NCH-1:0]              dn_valid,
    output logic [NCH-1:0][7:0]         dn_tag,
    output logic [NCH-1:0][3:0]         dn_err,
    output logic [NCH-1:0]              er_valid,
    output logic [NCH-1:0][21:0]        er_page,
    output logic [NCH-1:0][1:0]         er_lane,
    output logic [NCH-1:0][3:0]         er_code,
    input  wire                         win_open,
    input  wire  [15:0]                 win_close_in,
    input  wire  [7:0]                  share,
    input  wire  [15:0]                 cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]                  cfg_open, cfg_erases,
    input  wire  [24:0]                 cfg_lo, cfg_hi,
    // HBM port of every channel, by way of its ring link
    output logic [NCH-1:0]              hw_valid,
    input  wire  [NCH-1:0]              hw_ready,
    output logic [NCH-1:0][24:0]        hw_addr,
    output logic [NCH-1:0][2047:0]      hw_data,
    output logic [NCH-1:0]              hr_valid,
    input  wire  [NCH-1:0]              hr_ready,
    output logic [NCH-1:0][24:0]        hr_addr,
    input  wire  [NCH-1:0]              hd_valid,
    input  wire  [NCH-1:0][2047:0]      hd_data,
    input  wire  [NCH-1:0]              hw_done,
    // flash
    output logic [NCH-1:0][3:0]         ar_valid,
    input  wire  [NCH-1:0][3:0]         ar_ready,
    output logic [NCH-1:0][3:0][13:0]   ar_id,
    output logic [NCH-1:0][3:0][35:0]   ar_addr,
    output logic [NCH-1:0][3:0][7:0]    ar_len,
    output logic [NCH-1:0][3:0][8:0]    ar_user,
    input  wire  [NCH-1:0][3:0]         r_valid,
    output logic [NCH-1:0][3:0]         r_ready,
    input  wire  [NCH-1:0][3:0][13:0]   r_id,
    input  wire  [NCH-1:0][3:0][511:0]  r_data,
    input  wire  [NCH-1:0][3:0][8:0]    r_user,
    output logic [NCH-1:0][3:0]         aw_valid,
    input  wire  [NCH-1:0][3:0]         aw_ready,
    output logic [NCH-1:0][3:0][66:0]   aw,         // {id, addr, len, user}
    output logic [NCH-1:0][3:0]         w_valid,
    input  wire  [NCH-1:0][3:0]         w_ready,
    output logic [NCH-1:0][3:0][511:0]  w,
    input  wire  [NCH-1:0][3:0]         b_valid,
    input  wire  [NCH-1:0][3:0][25:0]   b,
    // for the observer
    output logic [NCH-1:0]              ev_lost,    // a page was lost: the sums of this layer are wrong
    output logic [NCH-1:0]              ev_fill,    // see chan_store
    output logic [NCH-1:0][1:0]         ev_tile
);
    localparam int CH_W = $clog2(NCH);
    localparam int CF_W = HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W;     // see npu_strip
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
    logic [HM_W-1:0]         cfg_rwords, cfg_rdown, ly_res;
    logic [1:0][NQ-1:0]      cfg_qmask;
    logic [1:0][NS-1:0]      cfg_smask;
    logic [1:0]              cfg_lead;
    logic [NQ-1:0][XB_W-1:0] cfg_qa;
    logic [NS-1:0][XB_W-1:0] cfg_sa;
    logic                    eng_idle, ly_valid, ly_ready, x_valid, c_valid, c_ready, c_last, layer_done;
    logic [PG_W-1:0]         ly_page;
    logic [16:0]             x_word;
    logic [575:0]            x_data;
    logic [TOK_W-1:0]        c_token;
    logic [K_W-1:0]          c_slot;
    logic [G_W-1:0]          c_expert;
    logic [15:0]             c_gate;
    logic [NCH-1:0]            o_valid, o_ready, o_last;
    logic [NCH-1:0][TOK_W-1:0] o_token;
    logic [NCH-1:0][GD_W+1:0]  o_index;
    logic [NCH-1:0][7:0][31:0] o_data;
    logic [NCH-1:0][3:0]       ev_valid;
    logic [NCH-1:0][3:0][26:0] ev_d;                // {lost, status, page}
    logic [NCH-1:0]            e_cp_valid, e_cp_ready, e_dn_valid, e_er_valid;
    logic [75:0]               e_cp_d;
    logic [24:0]               store_base;
    eng_adapter #(.NCH(NCH), .HA_W(HA_W), .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y(ROW_Y), .CTL_X(CTL_X), .CTL_Y(CTL_Y), .VEC_Y(VEC_Y), .LOW(LOW), .HALF(HALF), .VT(VT), .DIE(DIE),
        .CFG_WAIT(CFG_WAIT), .EV_PLACE(EV_PLACE)) u_adapter (.x_ready(1'b1), .cfg_ahead(), .cp_valid(e_cp_valid), .cp_ready(e_cp_ready), .cp_d(e_cp_d), .dn_valid(e_dn_valid), .er_valid(e_er_valid), .*);

    // ------------------------------------------------------------ activation store: a packet at a time in, a line of four words out
    logic                    as_valid, ad_valid, ad_up;
    logic [TOK_W+LN_W-1:0]   as_addr;
    logic [1:0][3:0][71:0]   ad;
    for (genvar h = 0; h < 2; h++) begin : act
        ram_1r1w #(.AW(TOK_W+LN_W-1), .DW(288)) u_ram (.clk, .we(x_valid), .waddr(x_word[TOK_W+LN_W-2:0]), .wdata(x_data[288*h +: 288]), .re(as_valid && as_addr[0] == 1'(h)), .raddr(as_addr[TOK_W+LN_W-1:1]), .rdata(ad[h]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ad_valid <= 1'b0;
        else        ad_valid <= as_valid;
    always_ff @(posedge clk) ad_up <= as_addr[0];

    // ------------------------------------------------------------ chain: [i] is the side of the dispatcher of channel i
    logic [NCH:0][3:0]              dn_v, up_v;
    logic [NCH:0][3:0][ROW_W-1:0]   dn_row, up_row;
    logic [NCH:0][3:0][XB_W-1:0]    dn_addr, up_addr;
    logic [NCH:0][3:0][71:0]        dn_data, up_data;
    logic [NCH:0]                   cm_v, last;
    logic [NCH:0][1:0]              cm_op;
    logic [NCH:0][CM_W-1:0]         cm_d;
    logic [NCH:0][3:0][Q_W-1:0]     up_q;
    logic [NCH:0][EV_W-1:0]         ev;
    logic [NCH:0][CH_W-1:0]         no;             // number of a strip
    logic [NCH:0][CF_W-1:0]         cfg;
    npu_disp #(.ROWS(ROWS), .C_LG(C_LG)) u_disp (.ad_data(ad[ad_up]),
        .dn_v(dn_v[0]), .dn_row(dn_row[0]), .dn_addr(dn_addr[0]), .dn_data(dn_data[0]), .cm_v(cm_v[0]), .cm_op(cm_op[0]), .cm_d(cm_d[0]),
        .up_v(up_v[0]), .up_q(up_q[0]), .up_row(up_row[0]), .up_addr(up_addr[0]), .up_data(up_data[0]), .ev(ev[0]), .*);
    assign {up_v[NCH], up_q[NCH], up_row[NCH], up_addr[NCH], up_data[NCH], ev[NCH]} = '0;
    assign no[0]     = '0;
    assign last[NCH] = 1'b1;
    assign cfg[0]    = {cfg_ring, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_qa};
    // parts that are still to come from flash: two of every expert of a layer that was announced
    logic [E_W+4:0]          parts;
    assign eng_idle = parts == '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) parts <= '0;
        else        parts <= parts + (ly_valid && ly_ready ? (E_W+5)'({cfg_nf, 1'b0}) : '0) - (E_W+5)'(ev[0][EV_PART]);

    for (genvar i = 0; i < NCH; i++) begin : ch
        // -------------------------------------------------------- flash end: here at the AXI ports; on the die npu_flash_end with the link to the base die
        logic [3:0]        l_v, lb, wr_v, wr_fa, wr_fw;
        logic [3:0][511:0] l_d;
        logic [3:0][128:0] wr;
        logic [3:0][1:0]   wr_free;
        logic [7:0]        cs_f, cs;
        logic [327:0]      dm;
        always_comb for (int p = 0; p < 4; p++) wr_free[p] = {wr_fw[p], wr_fa[p]};
        assign r_ready[i] = '1;
        for (genvar p = 0; p < 4; p++) begin : lane
            npu_host_wr u_wr (.clk, .rst_n, .v(wr_v[p]), .a(wr[p][128]), .d(wr[p][127:0]), .free_a(wr_fa[p]), .free_w(wr_fw[p]),
                .aw_valid(aw_valid[i][p]), .aw_ready(aw_ready[i][p]), .aw(aw[i][p]), .w_valid(w_valid[i][p]), .w_ready(w_ready[i][p]), .w(w[i][p]));
        end
        npu_rd_core #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) u_rd (.clk, .rst_n, .lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]), .cs(cs_f),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ar_addr[i]), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(r_valid[i]), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]), .l_v, .l_d, .lb, .wr_v, .wr, .wb_v(b_valid[i]), .wb(b[i]), .wr_free, .ev_v(ev_valid[i]), .ev(ev_d[i]));
        always_comb begin
            ev_lost[i] = 1'b0;
            for (int p = 0; p < 4; p++) ev_lost[i] |= ev_valid[i][p] && ev_d[i][p][26];
        end
        // -------------------------------------------------------- strip
        logic              s_hw_valid, s_hw_ready, s_hr_valid, s_hr_ready, s_hd_valid, fw_valid, fw_ready, cu_ready, pw_valid, pw_ready, pr_valid, pr_ready, pd_valid;
        logic [HM_W-1:0]   s_hw_addr, s_hr_addr;
        logic [2047:0]     s_hw_data, s_hd_data;
        logic [2:0]        cu_k;
        logic [127:0]      cu_d;
        logic [PS_W-1:0]   pw_addr, pr_addr;
        logic [511:0]      pw_data, pd_data;
        npu_strip #(.NCH(NCH), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .HAD_W(HM_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG)) u_strip (.clk, .rst_n,
            .ch_i(no[i]), .ch_o(no[i+1]), .last_i(last[i+1]), .last_o(last[i]), .clk_f(), .rst_f_n(), .cfg_i(cfg[i]), .cfg_o(cfg[i+1]),
            .dn_v_i(dn_v[i]), .dn_row_i(dn_row[i]), .dn_addr_i(dn_addr[i]), .dn_data_i(dn_data[i]), .cm_v_i(cm_v[i]), .cm_op_i(cm_op[i]), .cm_d_i(cm_d[i]),
            .up_v_o(up_v[i]), .up_q_o(up_q[i]), .up_row_o(up_row[i]), .up_addr_o(up_addr[i]), .up_data_o(up_data[i]), .ev_o(ev[i]),
            .dn_v_o(dn_v[i+1]), .dn_row_o(dn_row[i+1]), .dn_addr_o(dn_addr[i+1]), .dn_data_o(dn_data[i+1]), .cm_v_o(cm_v[i+1]), .cm_op_o(cm_op[i+1]), .cm_d_o(cm_d[i+1]),
            .up_v_i(up_v[i+1]), .up_q_i(up_q[i+1]), .up_row_i(up_row[i+1]), .up_addr_i(up_addr[i+1]), .up_data_i(up_data[i+1]), .ev_i(ev[i+1]),
            .ul_v_i(l_v), .ul_d_i(l_d), .um_i(136'({cs_f, lb})), .dl_v_o(), .dl_d_o(), .dm_o(dm), .fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs,
            .hw_valid(s_hw_valid), .hw_ready(s_hw_ready), .hw_addr(s_hw_addr), .hw_data(s_hw_data), .hr_valid(s_hr_valid), .hr_ready(s_hr_ready), .hr_addr(s_hr_addr),
            .hd_valid(s_hd_valid), .hd_data(s_hd_data), .pw_valid, .pw_ready, .pw_addr, .pw_data, .pr_valid, .pr_ready, .pr_addr, .pd_valid, .pd_data,
            .o_valid(o_valid[i]), .o_ready(o_ready[i]), .o_token(o_token[i]), .o_index(o_index[i]), .o_last(o_last[i]), .o_data(o_data[i]), .ev_tile(ev_tile[i]));
        // -------------------------------------------------------- its way to HBM
        chan_end #(.BLK_LG(BLK_LG), .BANK_LG(BANK_LG), .BUF_LG(BUF_LG)) u_end (.clk, .rst_n, .cfg_gd(cfg_grps[1][GD_W:0]), .store_base, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_erases,
            .cfg_lo, .cfg_hi, .win_open, .win_close_in, .share, .cp_valid({e_cp_valid[i], cp_valid[i]}), .cp_ready({e_cp_ready[i], cp_ready[i]}), .cp_d({e_cp_d, cp_d}),
            .dn_valid({e_dn_valid[i], dn_valid[i]}), .dn_tag(dn_tag[i]), .dn_err(dn_err[i]), .er_valid({e_er_valid[i], er_valid[i]}), .er_page(er_page[i]), .er_lane(er_lane[i]), .er_code(er_code[i]),
            .s_hw_valid, .s_hw_ready, .s_hw_addr, .s_hw_data, .s_hr_valid, .s_hr_ready, .s_hr_addr, .s_hd_valid, .s_hd_data, .fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs,
            .pw_valid, .pw_ready, .pw_addr, .pw_data, .pr_valid, .pr_ready, .pr_addr, .pd_valid, .pd_data,
            .hw_valid(hw_valid[i]), .hw_ready(hw_ready[i]), .hw_addr(hw_addr[i]), .hw_data(hw_data[i]), .hr_valid(hr_valid[i]), .hr_ready(hr_ready[i]), .hr_addr(hr_addr[i]),
            .hd_valid(hd_valid[i]), .hd_data(hd_data[i]), .hw_done(hw_done[i]), .ev_fill(ev_fill[i]));
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_parts: assert property (@(posedge clk) disable iff (!rst_n) ev[0][EV_PART] |-> parts != '0) else $error("eng_stack: a part that nobody has announced");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
