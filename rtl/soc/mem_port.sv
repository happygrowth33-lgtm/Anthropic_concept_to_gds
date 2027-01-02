// mem_port: a whole memory port: mem_node, mem_end and hbm_ctrl with all their RAMs, and the near link between the halves if NEAR = 1.
//
// NEAR = 0: node and end stand in one tile and run with one clock, clk; clk_e is not used. NEAR = 1: clk is the clock of the node, clk_e that of the end
// and of the HBM PHY; the link passes REPS stations each way and writes the read buffer and the word store with the clock that comes with the words.
// HBM_PIECES: hbm_ctrl takes the mask of the words that are wanted (kr_mask, kd_word); without it whole blocks are read.
`default_nettype none
module mem_port import mesh_pkg::*, mem_pkg::*, hbm_pkg::*; #(
    parameter int MD    = 2048,
    parameter bit NEAR  = 1'b0,
    parameter int REPS  = 28,
    parameter int GI_W  = 15,
    parameter int RQ_LG = 9,
    parameter int Y_MID = Y_MID_DEF,
    parameter int X_BR  = 9,
    parameter int AGE   = 32,
    parameter int N_SID = 3,
`ifdef HBM_PIECES
    parameter bit WHOLE = 1'b0,
`else
    parameter bit WHOLE = 1'b1,
`endif
    localparam int BA_N = A_W - BLK_LG,
    localparam int QW   = MD / 4,
    localparam int MW   = HDR_MEM + MD,
    localparam int SW   = HDR_SEC + EXTRA_W + 512
) (
    input  wire                     clk,
    input  wire                     rst_n,      // released in step with clk
    input  wire                     clk_e,
    input  wire                     rst_e_ni,   // from anywhere
    input  wire  [3:0]              x,
    input  wire  [4:0]              y,
    input  wire                     die,
    input  wire hbm_cfg_t           cfg_def,
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_sent,
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_blocked,
    output wire                     err,
    output wire                     up,         // the near link runs; always 1 without it
    // network
    output wire                     mi_valid,
    input  wire                     mi_ready,
    output wire  [MW-1:0]           mi_d,
    input  wire                     mo_valid,
    input  wire  [MW-1:0]           mo_d,
    output wire                     si_valid,
    input  wire                     si_ready,
    output wire  [SW-1:0]           si_d,
    input  wire                     so_valid,
    input  wire  [SW-1:0]           so_d,
    // ring link, clock of the end
    input  wire                     hw_valid,
    output wire                     hw_ready,
    input  wire  [A_W-1:0]          hw_addr,
    input  wire  [MD-1:0]           hw_data,
    input  wire                     hr_valid,
    output wire                     hr_ready,
    input  wire  [A_W-1:0]          hr_addr,
    output wire                     hd_valid,
    output wire  [MD-1:0]           hd_data,
    // HBM PHY, clock of the end
    input  wire  [2:0]              ph_nck,
    output wire                     ph_col_v,
    output wire  [1:0]              ph_col_p,
    output wire                     ph_col_wr,
    output wire                     ph_col_ap,
    output wire  [PB_W-1:0]         ph_col_pb,
    output wire  [COL_W-1:0]        ph_col_col,
    output wire  [1:0]              ph_col_m,
    output wire                     ph_row_v,
    output row_op_e                 ph_row_op,
    output wire                     ph_row_lane,
    output wire  [PB_W-1:0]         ph_row_pb,
    output wire  [ROW_W-1:0]        ph_row_row,
    output wire                     ph_wd_v,
    output wire  [2*MD-1:0]         ph_wd,
    input  wire                     ph_rd_v,
    input  wire  [2*MD-1:0]         ph_rd,
    output hbm_stat_t               stat
);
    // ------------------------------------------------------------ node
    wire                up_valid, up_ready, up_ok, kq_valid, kq_ready, dn_valid, dn_last;
    wire  [UP_W-1:0]    up_d;
    wire  [BA_N-1:0]    kq_block;
    wire  [TAG_W-1:0]   kq_tag, dn_tag;
    wire  [15:0]        kq_mask;
    wire  [3:0]         dn_word;
    wire  [MD-1:0]      dn_d;

    wire                rq_we, rq_re, gc_we, gc_re, rb_we, rb_re, wp_we, wq_we, wq_re;
    wire  [RQ_LG-1:0]   rq_waddr, rq_raddr;
    wire  [FIELD_W-1:0] rq_wdata, rq_rdata;
    wire  [GI_W-1:0]    gc_waddr, gc_raddr;
    wire  [6:0]         gc_wdata, gc_rdata;
    wire  [TAG_W+3:0]   rb_waddr, rb_raddr;
    wire  [MD-1:0]      rb_wdata, rb_rdata, wp_wdata;
    wire  [WP_LG-1:0]   wp_waddr, wp_raddr, wq_waddr, wq_raddr;
    wire  [3:0]         wp_re, cw_we, cw_re;
    wire  [3:0][QW-1:0] wp_rdata, cw_wdata, cw_rdata;
    wire  [WP_LG+A_W-1:0] wq_wdata, wq_rdata;
    wire  [3:0][CW_LG-1:0] cw_waddr;
    wire  [CW_LG-1:0]   cw_raddr;
    wire  [1:0]         cq_we, cq_re;
    wire  [1:0][CW_LG-1:0] cq_waddr, cq_raddr;
    wire  [47:0]        cq_wdata;
    wire  [1:0][47:0]   cq_rdata;
    mem_node #(.MD(MD), .GI_W(GI_W), .RQ_LG(RQ_LG), .Y_MID(Y_MID), .X_BR(X_BR), .WHOLE(WHOLE)) u_node (.*);

    ram_1r1w #(.AW(RQ_LG), .DW(FIELD_W)) u_rq (.clk, .we(rq_we), .waddr(rq_waddr), .wdata(rq_wdata), .re(rq_re), .raddr(rq_raddr), .rdata(rq_rdata));
    ram_1r1w #(.AW(GI_W), .DW(7)) u_gc (.clk, .we(gc_we), .waddr(gc_waddr), .wdata(gc_wdata), .re(gc_re), .raddr(gc_raddr), .rdata(gc_rdata));
    ram_1r1w #(.AW(WP_LG), .DW(WP_LG+A_W)) u_wq (.clk, .we(wq_we), .waddr(wq_waddr), .wdata(wq_wdata), .re(wq_re), .raddr(wq_raddr), .rdata(wq_rdata));
    for (genvar b = 0; b < 4; b++) begin : g_quarter
        ram_1r1w #(.AW(WP_LG), .DW(QW)) u_wp (.clk, .we(wp_we), .waddr(wp_waddr), .wdata(wp_wdata[b*QW +: QW]),
            .re(wp_re[b]), .raddr(wp_raddr), .rdata(wp_rdata[b]));
        ram_1r1w #(.AW(CW_LG), .DW(QW)) u_cw (.clk, .we(cw_we[b]), .waddr(cw_waddr[b]), .wdata(cw_wdata[b]),
            .re(cw_re[b]), .raddr(cw_raddr), .rdata(cw_rdata[b]));
    end
    for (genvar i = 0; i < 2; i++) begin : g_order
        ram_1r1w #(.AW(CW_LG), .DW(48)) u_cq (.clk, .we(cq_we[i]), .waddr(cq_waddr[i]), .wdata(cq_wdata),
            .re(cq_re[i]), .raddr(cq_raddr[i]), .rdata(cq_rdata[i]));
    end

    // ------------------------------------------------------------ way between the halves
    wire                e_clk, e_rst_n;
    wire                e_up_valid, e_up_ready, e_up_ok, e_kq_valid, e_kq_ready, e_dn_valid, e_dn_last;
    wire  [UP_W-1:0]    e_up_d;
    wire  [BA_N-1:0]    e_kq_block;
    wire  [TAG_W-1:0]   e_kq_tag, e_dn_tag;
    wire  [15:0]        e_kq_mask;
    wire  [3:0]         e_dn_word;
    wire  [MD-1:0]      e_dn_d;
    wire                ws_re;
    wire  [3:0]         ws_we;
    wire  [WO_LG-1:0]   ws_waddr, ws_raddr;
    wire  [QW+6:0]      ws_wdata;
    wire  [3:0][QW+6:0] ws_rdata;
    if (NEAR) begin : g_near
        localparam int SB = TAG_W + 1 + 4;
        localparam int NW = 1 + KQ_W + 1 + UP_W, EW = 3 + SB + 7 * MD / 8;
        wire [REPS:0]           u_clk, u_v, u_cr, d_clk, d_v, d_cr;
        wire [REPS:0][NW-1:0]   u_d;
        wire [REPS:0][EW-1:0]   d_d;
        assign e_clk = clk_e;
        soc_rst u_rst (.clk(clk_e), .rst_ni(rst_e_ni), .rst_no(e_rst_n));
        for (genvar i = 0; i < REPS; i++) begin : g_rep
            link_rep #(.W(NW)) u_up (.rst_ni(rst_n), .ci_clk(u_clk[i]), .ci_v(u_v[i]), .ci_cr(u_cr[i]), .ci_d(u_d[i]),
                .co_clk(u_clk[i+1]), .co_v(u_v[i+1]), .co_cr(u_cr[i+1]), .co_d(u_d[i+1]));
            link_rep #(.W(EW)) u_down (.rst_ni(rst_e_ni), .ci_clk(d_clk[i]), .ci_v(d_v[i]), .ci_cr(d_cr[i]), .ci_d(d_d[i]),
                .co_clk(d_clk[i+1]), .co_v(d_v[i+1]), .co_cr(d_cr[i+1]), .co_d(d_d[i+1]));
        end
        // node side: the words go into the read buffer, the node hears of the last one of a tag
        wire                    l_we;
        wire [TAG_W+3:0]        l_waddr;
        wire [MD-1:0]           l_wdata;
        mem_link_n #(.MD(MD)) u_n (.clk, .rst_n, .up, .up_valid, .up_ready, .up_d, .up_ok, .kq_valid, .kq_ready, .kq_block, .kq_tag, .kq_mask, .dn_valid, .dn_tag,
            .rb_we(l_we), .rb_waddr(l_waddr), .rb_wdata(l_wdata), .lo_clk(u_clk[0]), .lo_v(u_v[0]), .lo_cr(u_cr[0]), .lo_d(u_d[0]),
            .li_clk(d_clk[REPS]), .li_v(d_v[REPS]), .li_cr(d_cr[REPS]), .li_d(d_d[REPS]));
        assign {dn_word, dn_last, dn_d} = {4'd0, 1'b1, MD'(0)};
        mem_ram_2c #(.AW(TAG_W+4), .DW(MD)) u_rb (.wclk(d_clk[REPS]), .we(l_we), .waddr(l_waddr), .wdata(l_wdata),
            .rclk(clk), .re(rb_re), .raddr(rb_raddr), .rdata(rb_rdata));
        // end side: the quarters go into the word store, the end hears of a complete word
        wire                    df_we, df_re;
        wire [5:0]              df_waddr, df_raddr;
        wire [MD+SB-1:0]        df_wdata, df_rdata;
        wire [3:0]              s_we;
        wire [WO_LG-1:0]        s_waddr;
        wire [QW+6:0]           s_wdata;
        assign e_up_d = '0;
        mem_link_e #(.MD(MD)) u_e (.clk(clk_e), .rst_n(e_rst_n), .up_valid(e_up_valid), .up_ok(e_up_ok),
            .kq_valid(e_kq_valid), .kq_block(e_kq_block), .kq_tag(e_kq_tag), .kq_mask(e_kq_mask),
            .dn_valid(e_dn_valid), .dn_tag(e_dn_tag), .dn_word(e_dn_word), .dn_last(e_dn_last), .dn_d(e_dn_d),
            .ws_we(s_we), .ws_waddr(s_waddr), .ws_wdata(s_wdata), .lo_clk(d_clk[0]), .lo_v(d_v[0]), .lo_cr(d_cr[0]), .lo_d(d_d[0]),
            .li_clk(u_clk[REPS]), .li_v(u_v[REPS]), .li_cr(u_cr[REPS]), .li_d(u_d[REPS]), .df_we, .df_waddr, .df_wdata, .df_re, .df_raddr, .df_rdata);
        ram_1r1w #(.AW(6), .DW(MD+SB)) u_df (.clk(clk_e), .we(df_we), .waddr(df_waddr), .wdata(df_wdata), .re(df_re), .raddr(df_raddr), .rdata(df_rdata));
        for (genvar b = 0; b < 4; b++) begin : g_store
            mem_ram_2c #(.AW(WO_LG), .DW(QW+7)) u_ws (.wclk(u_clk[REPS]), .we(s_we[b]), .waddr(s_waddr), .wdata(s_wdata),
                .rclk(clk_e), .re(ws_re), .raddr(ws_raddr), .rdata(ws_rdata[b]));
        end
    end else begin : g_far
        assign e_clk    = clk;
        assign e_rst_n  = rst_n;
        assign up       = 1'b1;
        assign {e_up_valid, e_up_d, up_ready, up_ok}                    = {up_valid, up_d, e_up_ready, e_up_ok};
        assign {e_kq_valid, e_kq_block, e_kq_tag, e_kq_mask, kq_ready}  = {kq_valid, kq_block, kq_tag, kq_mask, e_kq_ready};
        assign {dn_valid, dn_tag, dn_word, dn_last, dn_d}               = {e_dn_valid, e_dn_tag, e_dn_word, e_dn_last, e_dn_d};
        ram_1r1w #(.AW(TAG_W+4), .DW(MD)) u_rb (.clk, .we(rb_we), .waddr(rb_waddr), .wdata(rb_wdata), .re(rb_re), .raddr(rb_raddr), .rdata(rb_rdata));
        for (genvar b = 0; b < 4; b++) begin : g_store
            ram_1r1w #(.AW(WO_LG), .DW(QW+7)) u_ws (.clk, .we(ws_we[b]), .waddr(ws_waddr), .wdata(ws_wdata), .re(ws_re), .raddr(ws_raddr), .rdata(ws_rdata[b]));
        end
    end

    // ------------------------------------------------------------ end
    hbm_cfg_t           cfg;
    wire                m_hw_valid, m_hw_ready, m_hr_valid, m_hr_ready, m_kr_valid, m_kr_ready, m_kd_valid, m_kd_last;
    wire  [A_W-1:0]     m_hw_addr;
    wire  [MD-1:0]      m_hw_data, m_kd_data;
    wire  [BA_N-1:0]    m_kr_addr;
    wire  [TAG_W-1:0]   m_kr_tag, m_kd_tag;
    wire  [15:0]        m_kr_mask;
    wire  [3:0]         m_kd_word;
    mem_end #(.MD(MD), .AGE(AGE), .WHOLE(WHOLE), .NEAR(NEAR)) u_end (.clk(e_clk), .rst_n(e_rst_n), .cfg_def, .cfg,
        .up_valid(e_up_valid), .up_ready(e_up_ready), .up_d(e_up_d), .up_ok(e_up_ok),
        .kq_valid(e_kq_valid), .kq_ready(e_kq_ready), .kq_block(e_kq_block), .kq_tag(e_kq_tag), .kq_mask(e_kq_mask),
        .dn_valid(e_dn_valid), .dn_tag(e_dn_tag), .dn_word(e_dn_word), .dn_last(e_dn_last), .dn_d(e_dn_d),
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready,
        .m_hw_valid, .m_hw_ready, .m_hw_addr, .m_hw_data, .m_hr_valid, .m_hr_ready, .m_kr_valid, .m_kr_ready, .m_kr_addr, .m_kr_tag, .m_kr_mask,
        .m_kd_valid, .m_kd_last, .m_kd_tag, .m_kd_word, .m_kd_data, .ws_we, .ws_waddr, .ws_wdata, .ws_re, .ws_raddr, .ws_rdata);
    hbm_ctrl_ram #(.N_PC(MD / 256), .N_SID(N_SID)) u_hbm (.clk(e_clk), .rst_n(e_rst_n), .cfg,
        .hw_valid(m_hw_valid), .hw_ready(m_hw_ready), .hw_addr(m_hw_addr), .hw_data(m_hw_data),
        .hr_valid(m_hr_valid), .hr_ready(m_hr_ready), .hr_addr, .hd_valid, .hd_data,
        .kr_valid(m_kr_valid), .kr_ready(m_kr_ready), .kr_addr(m_kr_addr), .kr_tag(m_kr_tag),
        .kd_valid(m_kd_valid), .kd_last(m_kd_last), .kd_tag(m_kd_tag), .kd_data(m_kd_data),
`ifdef HBM_PIECES
        .kr_mask(m_kr_mask), .kd_word(m_kd_word),
`endif
        .ph_nck, .ph_col_v, .ph_col_p, .ph_col_wr, .ph_col_ap, .ph_col_pb, .ph_col_col, .ph_col_m, .ph_row_v, .ph_row_op, .ph_row_lane, .ph_row_pb, .ph_row_row,
        .ph_wd_v, .ph_wd, .ph_rd_v, .ph_rd, .stat);
`ifndef HBM_PIECES
    assign m_kd_word = '0;
`endif
endmodule

// mem_ram_2c: RAM with one write and one read port, each with a clock of its own. Replace with a macro per process. Nobody reads a place that is written at
// this moment: the reader hears of a word two of his cycles after it was written.
module mem_ram_2c #(parameter int AW = 5, parameter int DW = 512) (
    input  wire            wclk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wdata,
    input  wire            rclk,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    logic [DW-1:0] mem [1 << AW];
    always_ff @(posedge wclk) if (we) mem[waddr] <= wdata;
    always_ff @(posedge rclk) if (re) rdata <= mem[raddr];
endmodule
`default_nettype wire
