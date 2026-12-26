// attn_head: what the rows of the attention tile have in common: sequencer, loads, key/value buffer, way out of the sums, drain with its
// dividers, and their RAMs. One core of the layout; to the first group of rows it shows the edge of a group (attn_group).
`default_nettype none
module attn_head import attn_pkg::*; #(
    parameter int ROWS    = 128,
    parameter int SLOT_LG = 3,                  // see attn_tile
    parameter int BANK_LG = 6,
    parameter int HA_W    = 21,
    parameter int HT_W    = 5,
    parameter int TAG_W   = 8,
    parameter int OUT_W   = 16,
    parameter int NR      = 64,
    parameter int YF_LG   = 7,
    parameter int GN      = 8,                  // rows per group
    localparam int NP     = ROWS > NR ? ROWS / NR : 1,
    localparam int R_W    = $clog2(ROWS),
    localparam int G_W    = ROWS > 8 ? $clog2(ROWS / 8) : 1,
    localparam int YR_W   = $clog2(NR)
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [15:0]                     cfg_c,      // attention scale, on its way to the groups
    input  wire  [5:0]                      cfg_k,
    // operands: 64 E4M3 numbers of one row. Inputs 64*addr.. of a matrix product, or a query (addr 0..3)
    input  wire                             x_valid,
    output logic                            x_ready,
    input  wire                             x_bank,
    input  wire  [R_W-1:0]                  x_row,
    input  wire  [XA_W-1:0]                 x_addr,
    input  wire  [NM*8-1:0]                 x_data,
    output logic [1:0]                      x_busy,     // bank in use, do not load
    // jobs, see attn_seq
    input  wire                             job_valid,
    output logic                            job_ready,
    input  wire                             job_att,
    input  wire                             job_bank,
    input  wire  [TOK_W-1:0]                job_tok,
    input  wire  [TAG_W-1:0]                job_tag,
    input  wire  [HA_W-1:0]                 job_addr,
    input  wire  [7:0]                      job_beats,
    input  wire  [OUT_W-1:0]                job_outs,
    input  wire                             job_psum,
    input  wire                             blk_valid,
    output logic                            blk_ready,
    input  wire  [HA_W-1:0]                 blk_addr,
    input  wire  [4:0]                      blk_len,
    input  wire                             blk_last,
    // memory port: blocks of 16 words, words of a block in order, blocks in any order
    output logic                            kr_valid,
    input  wire                             kr_ready,
    output logic [HA_W-1:0]                 kr_addr,
    output logic [HT_W-1:0]                 kr_tag,
    input  wire                             kd_valid,
    input  wire  [HT_W-1:0]                 kd_tag,
    input  wire  [2047:0]                   kd_data,
    // sums of matrix products, units of 2**-18, one port per 64 rows; partial sums to be added
    input  wire  [NP-1:0]                   p_valid,
    output logic [NP-1:0]                   p_ready,
    input  wire  [NP-1:0][Y_W-1:0]          p_data,
    output logic [NP-1:0]                   y_valid,
    input  wire  [NP-1:0]                   y_ready,
    output logic [NP-1:0][TAG_W-1:0]        y_tag,
    output logic [NP-1:0][OUT_W-1:0]        y_out,
    output logic [NP-1:0][YR_W-1:0]         y_row,      // within the port
    output logic [NP-1:0]                   y_last,
    output logic [NP-1:0][Y_W-1:0]          y_data,
    // results of attention jobs, BF16, row by row, four dimensions per word
    output logic                            o_valid,
    input  wire                             o_ready,
    output logic [TAG_W-1:0]                o_tag,
    output logic [R_W-1:0]                  o_row,
    output logic [5:0]                      o_word,
    output logic                            o_last,
    output logic [NG-1:0][15:0]             o_data,
    // to the first group, and back from it; sums from the first group of every result port
    output logic [G_W-1:0]                  num,        // number of the first group: 0
    output logic [15:0]                     cfg_c_o,
    output logic [5:0]                      cfg_k_o,
    output logic                            beat,       // the same as v, for counters outside
    output logic                            v,
    output beat_t                           b,
    output logic [NM-1:0][UN_W-1:0]         w,          // of the beat of two cycles ago
    output logic                            ld_v,
    output logic                            ld_bank,
    output logic [R_W-1:0]                  ld_row,
    output logic [XA_W-1:0]                 ld_addr,
    output logic [NM*8-1:0]                 ld_data,
    output logic                            dr_v,
    output logic                            dr_bank,
    output logic [R_W-1:0]                  dr_row,
    output logic [XA_W-1:0]                 dr_addr,
    input  wire                             da_v,
    input  wire  [AW_W-1:0]                 da,
    input  wire  [NP-1:0]                   g_v,
    input  wire  [NP-1:0][Y_W-1:0]          g_y         // zero without g_v
);
    localparam int NGR   = ROWS / GN;           // groups of rows
    localparam int OF_LG = 6;                   // words on their way from the last group are among them
    assign num  = '0;
    assign beat = v;
    assign {cfg_c_o, cfg_k_o} = {cfg_c, cfg_k};
    // The end of a reset reaches the registers of the tile up to four cycles apart (attn_trunk). Nothing is taken until all of them are awake.
    logic [5:0]                 up;
    logic                       xi_valid, xi_ready, ji_valid, ji_ready, bi_valid, bi_ready;
    logic [NP-1:0]              pi_valid, pi_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) up <= '0;
        else        up <= {up[4:0], 1'b1};
    assign {xi_valid, ji_valid, bi_valid, pi_valid}     = {x_valid, job_valid, blk_valid, p_valid} & {(3 + NP){up[5]}};
    assign {x_ready, job_ready, blk_ready, p_ready}     = {xi_ready, ji_ready, bi_ready, pi_ready} & {(3 + NP){up[5]}};

    // ----------------------------------------------------- sequencer and buffer
    logic                       rd_v, rd_vp;
    logic [SLOT_LG-1:0]         rd_slot;
    logic [5:0]                 rd_beat;
    logic [NP-1:0]              yi_valid, yi_ready, room;
    logic [TAG_W-1:0]           yi_tag;
    logic [OUT_W-1:0]           yi_outs;
    logic                       yi_psum, rsv;
    logic [NP-1:0][YR_W:0]      yi_rows, rsv_n;
    logic                       nj_valid, nj_bank;
    logic [TOK_W-1:0]           nj_tok;
    logic [TAG_W-1:0]           nj_tag;
    logic [1:0]                 nj_done, ld_pend;
    attn_seq #(.ROWS(ROWS), .SLOT_LG(SLOT_LG), .HA_W(HA_W), .HT_W(HT_W), .TAG_W(TAG_W), .OUT_W(OUT_W), .BANK_LG(BANK_LG), .NR(NR)) u_seq (
        .clk, .rst_n, .job_valid(ji_valid), .job_ready(ji_ready), .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs, .job_psum,
        .x_busy, .ld_pend, .blk_valid(bi_valid), .blk_ready(bi_ready), .blk_addr, .blk_len, .blk_last,
        .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag,
        .rd_v, .rd_vp, .rd_slot, .rd_beat, .v, .b,
        .yi_valid, .yi_ready, .yi_tag, .yi_outs, .yi_psum, .yi_rows, .rsv, .rsv_n, .room,
        .nj_valid, .nj_bank, .nj_tok, .nj_tag, .nj_done);

    logic                           kb_we;
    logic [SLOT_LG+3:0]             kb_waddr;
    logic [3:0][NT-1:0][31:0]       kb_wdata, kb_rdata;
    logic [3:0]                     kb_re;
    logic [NT-1:0][SLOT_LG+3:0]     kb_raddr;
    attn_kvbuf #(.SLOT_LG(SLOT_LG)) u_kv (
        .clk, .rst_n, .kd_v(kd_valid), .kd_slot(kd_tag[SLOT_LG-1:0]), .kd_data,
        .rd_v, .rd_vp, .rd_slot, .rd_beat,
        .m_we(kb_we), .m_waddr(kb_waddr), .m_wdata(kb_wdata), .m_re(kb_re), .m_raddr(kb_raddr), .m_rdata(kb_rdata), .w);
    for (genvar q = 0; q < 4; q++) begin : g_kq
        for (genvar i = 0; i < NT; i++) begin : g_kb
            ram_1r1w #(.AW(SLOT_LG + 4), .DW(32)) u_m (
                .clk, .we(kb_we), .waddr(kb_waddr), .wdata(kb_wdata[q][i]), .re(kb_re[q]), .raddr(kb_raddr[i]), .rdata(kb_rdata[q][i]));
        end
    end

    // ---------------------------------------------------------------- operands
    // Number 4*u + j of a word meets number 16*j + u of a beat (see attn_kvbuf).
    logic [NM*8-1:0]                x_perm;
    always_comb
        for (int u = 0; u < NT; u++)
            for (int j = 0; j < NG; j++) x_perm[(j*NT + u)*8 +: 8] = x_data[(u*NG + j)*8 +: 8];
    attn_load #(.ROWS(ROWS), .GN(GN)) u_load (
        .clk, .rst_n, .x_valid(xi_valid), .x_ready(xi_ready), .x_bank, .x_row, .x_addr, .x_data(x_perm), .vbeat(v && b.vp),
        .pend(ld_pend), .ld_v, .ld_bank, .ld_row, .ld_addr, .ld_data);

    // ----------------------------------------------------------------- results
    for (genvar i = 0; i < NP; i++) begin : g_yport
        logic               f_we, f_re;
        logic [YF_LG-1:0]   f_waddr, f_raddr;
        logic [Y_W-1:0]     f_wdata, f_rdata;
        attn_yport #(.NGR(1), .NR(NR), .TAG_W(TAG_W), .OUT_W(OUT_W), .F_LG(YF_LG)) u_y (
            .clk, .rst_n, .i_valid(yi_valid[i]), .i_ready(yi_ready[i]), .i_tag(yi_tag), .i_outs(yi_outs), .i_rows(yi_rows[i]), .i_psum(yi_psum),
            .rsv, .rsv_n(rsv_n[i]), .room(room[i]), .g_v(g_v[i]), .g_y(g_y[i]),
            .m_we(f_we), .m_waddr(f_waddr), .m_wdata(f_wdata), .m_re(f_re), .m_raddr(f_raddr), .m_rdata(f_rdata),
            .p_valid(pi_valid[i]), .p_ready(pi_ready[i]), .p_data(p_data[i]),
            .y_valid(y_valid[i]), .y_ready(y_ready[i]), .y_tag(y_tag[i]), .y_out(y_out[i]), .y_row(y_row[i]), .y_last(y_last[i]), .y_data(y_data[i]));
        ram_1r1w #(.AW(YF_LG), .DW(Y_W)) u_f (.clk, .we(f_we), .waddr(f_waddr), .wdata(f_wdata), .re(f_re), .raddr(f_raddr), .rdata(f_rdata));
    end
    logic                   q_we, q_re;
    logic [OF_LG-1:0]       q_waddr, q_raddr;
    logic [NG*16-1:0]       q_wdata, q_rdata;
    attn_norm #(.ROWS(ROWS), .TAG_W(TAG_W), .NGR(NGR), .F_LG(OF_LG)) u_norm (
        .clk, .rst_n, .j_valid(nj_valid), .j_bank(nj_bank), .j_tok(nj_tok), .j_tag(nj_tag), .done(nj_done),
        .dr_v, .dr_bank, .dr_row, .dr_addr, .da_v, .da,
        .m_we(q_we), .m_waddr(q_waddr), .m_wdata(q_wdata), .m_re(q_re), .m_raddr(q_raddr), .m_rdata(q_rdata),
        .o_valid, .o_ready, .o_tag, .o_row, .o_word, .o_last, .o_data);
    ram_1r1w #(.AW(OF_LG), .DW(NG*16)) u_of (.clk, .we(q_we), .waddr(q_waddr), .wdata(q_wdata), .re(q_re), .raddr(q_raddr), .rdata(q_rdata));

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_free: assert property (@(posedge clk) disable iff (!rst_n) x_valid && x_ready |-> !x_busy[x_bank]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
