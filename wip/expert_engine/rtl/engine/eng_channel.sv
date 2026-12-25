// eng_channel: what stands beside one HBF channel. The slice with its two tiles, this channel's station on the chain,
// the activation function, the rounding of the down results and the sums over the experts of a token.
//
// A wrapper that also holds the RAMs, so it is not synthesised as a whole.
`default_nettype none
module eng_channel import eng_pkg::*; #(
    parameter int NCH     = 16,
    parameter int ROWS    = 32,
    parameter int BANK_LG = 5,                  // see m4_slice
    parameter int SLOT_LG = 6,
    parameter int XA_W    = 12,                 // activation RAM of a token row: 2**XA_W words in 4 banks
    parameter int PART_LG = 7,                  // 128 parts: a ring of half a layer holds 96 of them
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    parameter int HAD_W   = HM_W,               // HBM address
    parameter int BUF_LG  = 5,                  // down results on their way back from the store
    localparam int CH_W   = $clog2(NCH)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch,             // constants: number of the channel, end of the chain
    input  wire                 last,
    input  wire  [HA_W:0]       cfg_ring,
    input  wire                 cfg_s32,
    input  wire  [1:0][5:0]     cfg_grps,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  signed [5:0]   cfg_exp_i, cfg_exp_o, cfg_exp_d,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    // chain, side of the dispatcher
    input  wire  [3:0]          dn_v_i,
    input  wire  [3:0][ROW_W-1:0] dn_row_i,
    input  wire  [3:0][XB_W-1:0] dn_addr_i,
    input  wire  [3:0][71:0]    dn_data_i,
    input  wire                 cm_v_i,
    input  op_t                 cm_op_i,
    input  wire  [CM_W-1:0]     cm_d_i,
    output logic [3:0]          up_v_o,
    output logic [3:0][Q_W-1:0] up_q_o,
    output logic [3:0][ROW_W-1:0] up_row_o,
    output logic [3:0][XB_W-1:0] up_addr_o,
    output logic [3:0][71:0]    up_data_o,
    output logic [EV_W-1:0]     ev_o,
    // chain, far side
    output logic [3:0]          dn_v_o,
    output logic [3:0][ROW_W-1:0] dn_row_o,
    output logic [3:0][XB_W-1:0] dn_addr_o,
    output logic [3:0][71:0]    dn_data_o,
    output logic                cm_v_o,
    output op_t                 cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
    // HBF, four AXI read ports
    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][8:0]     r_user,
    // HBM: the weights that wait and those that stay
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HAD_W-1:0]    hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HAD_W-1:0]    hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,
    // store of the down results, 32 x BF16 per word; reads in order, a read after a write returns the new word
    output logic                pw_valid,
    input  wire                 pw_ready,
    output logic [PS_W-1:0]     pw_addr,
    output logic [511:0]        pw_data,
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    input  wire                 pd_valid,
    input  wire  [511:0]        pd_data,
    // sums of this channel's outputs, FP32
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [7:0][31:0]    o_data,
    // for the observer
    output logic [3:0]          ev_fatal,
    output logic [3:0]          ev_refresh,
    output logic [1:0]          ev_tile
);
    localparam int RQ_LG = $clog2(ROWS) + 1, SD_W = 1 + Q_W + 6 + ROW_W, TAG_W = 1 + Q_W;
    logic pt_valid, pt_ready, tk_valid, tk_ready, rj_valid, rj_ready, rd_valid, rd_ready, ev_part;
    pt_t  pt;
    tk_t  tk;
    rj_t  rj;
    rd_t  rd;
    logic [NQ-1:0] ev_down;
    logic          g_valid, g_ready;
    logic [1:0]    g_lane;
    logic [Q_W-1:0] g_q;
    logic [ROW_W-1:0] g_row;
    logic [XB_W-1:0] g_addr;
    logic [71:0]   g_data;
    eng_xnet #(.PART_LG(PART_LG)) u_station (.*);

    // ------------------------------------------------------------- slice
    logic [1:0]             y_room, yg_valid, y_valid, y_kind;
    logic [1:0][6:0]        yg_tok, y_row;
    logic [1:0][TAG_W:0]    y_tag;
    logic [1:0][Q_W-1:0]    y_q;
    logic [1:0][5:0]        y_grp;
    logic [1:0][3:0][7:0][57:0] y_data;
    logic [3:0][$clog2(ROWS)-1:0] x_row;
    logic [3:0][XA_W-3:0]   x_addr;
    always_comb
        for (int l = 0; l < 4; l++) begin
            x_row[l]  = dn_row_o[l][$clog2(ROWS)-1:0];
            x_addr[l] = dn_addr_o[l][XA_W-3:0];
        end
    m4_slice #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .ROWS(ROWS), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HM_W(HAD_W), .TAG_W(TAG_W)) u_slice (
        .clk, .rst_n, .cfg_stage(1'b1), .cfg_ring, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages,
        .pt_valid, .pt_ready, .pt_kind(pt.kind), .pt_layer(pt.layer), .pt_page(pt.page), .pt_slot(),
        .tk_valid, .tk_ready, .tk_slot(tk.part[PART_LG-1:0]), .tk_tag({tk.kind, tk.q}), .tk_tok(7'(tk.tok)), .tk_x(XA_W'({tk.x, 2'b00})), .tk_last(tk.last),
        .nx_valid(), .nx_slot(),
        .rj_valid, .rj_ready, .rj_tag({rj.kind, rj.q}), .rj_kind(rj.kind), .rj_layer(rj.layer), .rj_addr(rj.addr[HAD_W-1:0]), .rj_tok(7'(rj.tok)), .rj_x(XA_W'({rj.x, 2'b00})),
        .x_we(dn_v_o), .x_row, .x_addr, .x_data(dn_data_o),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data,
        .y_room, .yg_valid, .yg_tok, .y_valid, .y_tag, .y_grp, .y_row, .y_data, .ev_fatal, .ev_refresh, .ev_part, .ev_tile);

    // ------------------------------------------------------------- results
    logic [1:0][RQ_LG-1:0]  r_waddr, r_raddr;
    logic [1:0][SD_W-1:0]   r_wside, r_side;
    logic [1:0]             r_re;
    logic [1:0][3:0][7:0][57:0] r_data_y;
    logic                   d_valid, d_ready;
    logic [Q_W-1:0]         d_q;
    logic [GD_W-1:0]        d_grp;
    logic [ROW_W-1:0]       d_row;
    logic [3:0][7:0][57:0]  d_data;
    for (genvar t = 0; t < 2; t++) begin : tile
        assign {y_kind[t], y_q[t]} = y_tag[t][TAG_W-1:0];
        ram_1r1w #(.AW(RQ_LG), .DW(SD_W + 4*8*58)) u_rows (.clk, .we(y_valid[t]), .waddr(r_waddr[t]), .wdata({r_wside[t], y_data[t]}),
                                                          .re(r_re[t]), .raddr(r_raddr[t]), .rdata({r_side[t], r_data_y[t]}));
    end
    eng_gather #(.NCH(NCH), .ROWS(ROWS)) u_gather (.clk, .rst_n, .ch, .cfg_exp_i, .cfg_exp_o, .cfg_qa, .y_room, .yg_valid, .yg_tok, .y_valid, .y_kind, .y_q, .y_grp, .y_row,
        .r_waddr, .r_wside, .r_re, .r_raddr, .r_side, .r_data(r_data_y), .d_valid, .d_ready, .d_q, .d_grp, .d_row, .d_data,
        .g_valid, .g_ready, .g_lane, .g_q, .g_row, .g_addr, .g_data);
    // Empty lots have no number. A job's results may come before the job is taken, so it counts from the moment it is offered.
    eng_out u_out (.clk, .rst_n, .cfg_exp_d, .cfg_gd(cfg_grps[1][GD_W:0]), .lt_valid({rj_valid, tk_valid && tk_ready && tk.tok != '0}), .lt_q({rj.q, tk.q}), .lt_tok({rj.tok, tk.tok}), .lt_row({rj.row, tk.row}),
        .i_valid(d_valid), .i_ready(d_ready), .i_q(d_q), .i_grp(d_grp), .i_row(d_row), .i_data(d_data), .pw_valid, .pw_ready, .pw_addr, .pw_data, .ev_down);

    // ------------------------------------------------------------- sums
    logic [BUF_LG-1:0] b_waddr, b_raddr;
    logic              b_re;
    logic [511:0]      b_data;
    ram_1r1w #(.AW(BUF_LG), .DW(512)) u_buf (.clk, .we(pd_valid), .waddr(b_waddr), .wdata(pd_data), .re(b_re), .raddr(b_raddr), .rdata(b_data));
    eng_reduce #(.BUF_LG(BUF_LG)) u_reduce (.clk, .rst_n, .cfg_gd(cfg_grps[1][GD_W:0]), .rd_valid, .rd_ready, .rd, .pr_valid, .pr_ready, .pr_addr, .pd_valid,
        .b_waddr, .b_re, .b_raddr, .b_data, .o_valid, .o_ready, .o_token, .o_index, .o_last, .o_data);
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_live: assert property (@(posedge clk) disable iff (!rst_n) ev_fatal == '0);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
