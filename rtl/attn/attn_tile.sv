// attn_tile: FP8 matrix and attention tile of the NPU, 64 multipliers in each of ROWS rows.
//
//   jobs, block list --> attn_seq --beats--> row 0 --> row 1 --> ... --> row ROWS-1
//                          ^  |                |          |
//   memory port <--------- |  +- attn_kvbuf ---+          |      each row: 2 operand RAMs
//   (4 KiB blocks) --------+     (4-byte skewed RAMs)     |
//   operands --> attn_load ------------------> RAMs       |      four rows: one attn_exp
//                                              |          |      (scores -> probabilities)
//                    attn_gather (8 rows each), ORs       |
//                      |                 |                |
//   sums   <-- attn_yport (64 rows)    attn_norm --> attention results, BF16
//
// This level holds wires, the RAMs and one AND gate per row. Everything else can be hardened.
`default_nettype none
module attn_tile import attn_pkg::*; #(
    parameter int ROWS    = 128,                // multiple of 4, from 8 on of 8, from NR on of NR
    parameter int SLOT_LG = 3,                  // 4 KiB blocks in the KV buffer, log2
    parameter int BANK_LG = 7,                  // operand words per bank, log2; 6 halves the operand RAM (see attn_seq)
    parameter int HA_W    = 21,
    parameter int HT_W    = 5,
    parameter int TAG_W   = 8,
    parameter int OUT_W   = 16,
    parameter int NR      = 64,                 // rows per result port: 8, 16, 32 or 64
    parameter int YF_LG   = 7,                  // result FIFO per port, log2; 2 NR results, or sums of short products leave gaps
    localparam int NP     = ROWS > NR ? ROWS / NR : 1,
    localparam int R_W    = $clog2(ROWS),
    localparam int YR_W   = $clog2(NR)
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // attention scale: log2 of a probability = (dot product - reference) * c * 2**(6 - k); constant while jobs run
    input  wire  [15:0]                     cfg_c,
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
    output logic                            beat        // a beat enters row 0: for counters
);
    localparam int GN   = ROWS < 8 ? ROWS : 8;  // rows per gather unit
    localparam int NGR  = ROWS / GN;
    localparam int NGP  = NGR / NP;             // of them per result port
    localparam int GL   = 32;                   // rows per copy of the load bus
    localparam int NL   = (ROWS + GL - 1) / GL;
    localparam int OF_LG = 5;

    if (ROWS % 4 != 0 || (ROWS > 8 && ROWS % 8 != 0) || (ROWS > NR && ROWS % NR != 0) || ROWS > 128 || BANK_LG < 6 || BANK_LG > XA_W ||
        NR < 8 || NR > 64 || NR != 1 << $clog2(NR) || (1 << YF_LG) < NR) begin : g_size
        $error("size not supported");
    end

    // ----------------------------------------------------- sequencer and buffer
    logic                       rd_v, rd_vp;
    logic [SLOT_LG-1:0]         rd_slot;
    logic [5:0]                 rd_beat;
    logic [ROWS:0]              v;                              // into row r
    beat_t [ROWS:0]             b;
    logic [ROWS:0][NM-1:0][UN_W-1:0] w;
    logic [NP-1:0]              yi_valid, yi_ready, room;
    logic [TAG_W-1:0]           yi_tag;
    logic [OUT_W-1:0]           yi_outs;
    logic                       yi_psum, rsv;
    logic [NP-1:0][YR_W:0]      yi_rows, rsv_n;
    logic                       nj_valid, nj_bank;
    logic [TOK_W-1:0]           nj_tok;
    logic [TAG_W-1:0]           nj_tag;
    logic [1:0]                 nj_done, ld_pend;
    assign beat = v[0];
    attn_seq #(.ROWS(ROWS), .SLOT_LG(SLOT_LG), .HA_W(HA_W), .HT_W(HT_W), .TAG_W(TAG_W), .OUT_W(OUT_W), .BANK_LG(BANK_LG), .NR(NR)) u_seq (
        .clk, .rst_n, .job_valid, .job_ready, .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs, .job_psum,
        .x_busy, .ld_pend, .blk_valid, .blk_ready, .blk_addr, .blk_len, .blk_last,
        .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag,
        .rd_v, .rd_vp, .rd_slot, .rd_beat, .v(v[0]), .b(b[0]),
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
        .m_we(kb_we), .m_waddr(kb_waddr), .m_wdata(kb_wdata), .m_re(kb_re), .m_raddr(kb_raddr), .m_rdata(kb_rdata), .w(w[0]));
    for (genvar q = 0; q < 4; q++) begin : g_kq
        for (genvar i = 0; i < NT; i++) begin : g_kb
            ram_1r1w #(.AW(SLOT_LG + 4), .DW(32)) u_m (
                .clk, .we(kb_we), .waddr(kb_waddr), .wdata(kb_wdata[q][i]), .re(kb_re[q]), .raddr(kb_raddr[i]), .rdata(kb_rdata[q][i]));
        end
    end

    // ---------------------------------------------------------------- operands
    // Number 4*u + j of a word meets number 16*j + u of a beat (see attn_kvbuf).
    logic [NM*8-1:0]                x_perm;
    logic [ROWS-1:0]                ld_we;
    logic [NL-1:0]                  ld_bank;
    logic [NL-1:0][XA_W-1:0]        ld_addr;
    logic [NL-1:0][NM*8-1:0]        ld_data;
    always_comb
        for (int u = 0; u < NT; u++)
            for (int j = 0; j < NG; j++) x_perm[(j*NT + u)*8 +: 8] = x_data[(u*NG + j)*8 +: 8];
    attn_load #(.ROWS(ROWS), .GR(GL)) u_load (
        .clk, .rst_n, .x_valid, .x_ready, .x_bank, .x_row, .x_addr, .x_data(x_perm), .vbeat(v[0] && b[0].vp),
        .pend(ld_pend), .ld_we, .ld_bank, .ld_addr, .ld_data);

    // -------------------------------------------------------------------- rows
    logic [ROWS-1:0]                y_v, y_att, y_j0, y_msk;
    logic [ROWS-1:0][Y_W-1:0]       y;
    logic [ROWS-1:0]                dr_re;
    logic                           dr_bank;
    logic [XA_W-1:0]                dr_addr;
    logic [ROWS-1:0][AW_W-1:0]      dr;
    logic [ROWS-1:0][NT-1:0][P_W-1:0] prob;
    logic [ROWS-1:0][D_W-1:0]       rise;
    logic [ROWS-1:0][DEN_W-1:0]     den;
    for (genvar r = 0; r < ROWS; r++) begin : row
        logic [1:0]                 m_re, m_we;
        logic [1:0][XA_W-1:0]       m_raddr;
        logic [1:0][NM*8-1:0]       m_rdata;
        logic [XA_W-1:0]            m_waddr;
        logic [AW_W-1:0]            m_wdata;
        fp8_row u_row (
            .clk, .rst_n, .v_i(v[r]), .b_i(b[r]), .w_i(w[r]), .v_o(v[r+1]), .b_o(b[r+1]), .w_o(w[r+1]),
            .dr_re(dr_re[r]), .dr_bank, .dr_addr, .dr_data(dr[r]),
            .ld_we(ld_we[r]), .ld_bank(ld_bank[r/GL]), .ld_addr(ld_addr[r/GL]), .ld_data(ld_data[r/GL][AW_W-1:0]), .wb(),
            .m_re, .m_raddr, .m_rdata, .m_we, .m_waddr, .m_wdata,
            .p_i(prob[r]), .d_i(rise[r]), .den_i(den[r]),
            .y_v(y_v[r]), .y_att(y_att[r]), .y_j0(y_j0[r]), .y_msk(y_msk[r]), .y(y[r]));
        for (genvar k = 0; k < 2; k++) begin : bank
            ram_1r1w #(.AW(BANK_LG), .DW(NM*8)) u_x (
                .clk, .we(m_we[k]), .waddr(m_waddr[BANK_LG-1:0]), .wdata({ld_data[r/GL][NM*8-1:AW_W], m_wdata}),
                .re(m_re[k]), .raddr(m_raddr[k][BANK_LG-1:0]), .rdata(m_rdata[k]));
        end
    end
    for (genvar g = 0; g < ROWS / 4; g++) begin : g_exp
        logic [3:0][N_W-1:0] n;
        always_comb for (int i = 0; i < 4; i++) n[i] = y[4*g + i][N_W-1:0];
        attn_exp u_exp (
            .clk, .rst_n, .cfg_c, .cfg_k, .n_v(y_v[4*g +: 4] & y_att[4*g +: 4]), .n, .n_j0(y_j0[4*g]), .n_msk(y_msk[4*g]),
            .p(prob[4*g +: 4]), .d(rise[4*g +: 4]), .den(den[4*g +: 4]));
    end

    // ----------------------------------------------------------------- results
    logic [NGR-1:0]             g_v;
    logic [NGR-1:0][Y_W-1:0]    g_y;
    logic [NGR-1:0][AW_W-1:0]   g_dr;
    for (genvar g = 0; g < NGR; g++) begin : g_gather
        attn_gather #(.N(GN)) u_g (
            .clk, .rst_n, .y_v(y_v[g*GN +: GN] & ~y_att[g*GN +: GN]), .y(y[g*GN +: GN]), .dr(dr[g*GN +: GN]),
            .g_v(g_v[g]), .g_y(g_y[g]), .g_dr(g_dr[g]));
    end
    for (genvar i = 0; i < NP; i++) begin : g_yport
        logic               f_we, f_re;
        logic [YF_LG-1:0]   f_waddr, f_raddr;
        logic [Y_W-1:0]     f_wdata, f_rdata;
        attn_yport #(.NGR(NGP), .NR(NR), .TAG_W(TAG_W), .OUT_W(OUT_W), .F_LG(YF_LG)) u_y (
            .clk, .rst_n, .i_valid(yi_valid[i]), .i_ready(yi_ready[i]), .i_tag(yi_tag), .i_outs(yi_outs), .i_rows(yi_rows[i]), .i_psum(yi_psum),
            .rsv, .rsv_n(rsv_n[i]), .room(room[i]), .g_v(g_v[i*NGP +: NGP]), .g_y(g_y[i*NGP +: NGP]),
            .m_we(f_we), .m_waddr(f_waddr), .m_wdata(f_wdata), .m_re(f_re), .m_raddr(f_raddr), .m_rdata(f_rdata),
            .p_valid(p_valid[i]), .p_ready(p_ready[i]), .p_data(p_data[i]),
            .y_valid(y_valid[i]), .y_ready(y_ready[i]), .y_tag(y_tag[i]), .y_out(y_out[i]), .y_row(y_row[i]), .y_last(y_last[i]), .y_data(y_data[i]));
        ram_1r1w #(.AW(YF_LG), .DW(Y_W)) u_f (.clk, .we(f_we), .waddr(f_waddr), .wdata(f_wdata), .re(f_re), .raddr(f_raddr), .rdata(f_rdata));
    end
    logic                   q_we, q_re;
    logic [OF_LG-1:0]       q_waddr, q_raddr;
    logic [NG*16-1:0]       q_wdata, q_rdata;
    attn_norm #(.ROWS(ROWS), .TAG_W(TAG_W), .NGR(NGR), .F_LG(OF_LG)) u_norm (
        .clk, .rst_n, .j_valid(nj_valid), .j_bank(nj_bank), .j_tok(nj_tok), .j_tag(nj_tag), .done(nj_done),
        .dr_re, .dr_bank, .dr_addr, .g_dr,
        .m_we(q_we), .m_waddr(q_waddr), .m_wdata(q_wdata), .m_re(q_re), .m_raddr(q_raddr), .m_rdata(q_rdata),
        .o_valid, .o_ready, .o_tag, .o_row, .o_word, .o_last, .o_data);
    ram_1r1w #(.AW(OF_LG), .DW(NG*16)) u_of (.clk, .we(q_we), .waddr(q_waddr), .wdata(q_wdata), .re(q_re), .raddr(q_raddr), .rdata(q_rdata));

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_free: assert property (@(posedge clk) disable iff (!rst_n) x_valid && x_ready |-> !x_busy[x_bank]);
    for (genvar r = 0; r < ROWS; r++) begin : g_use
        // A row reads its RAM one cycle after the beat came; until then the bank is taken.
        a_use: assert property (@(posedge clk) disable iff (!rst_n) v[r] |=> x_busy[$past(b[r].bank)]);
    end
    /* verilator lint_on SYNCASYNCNET */
    // When a row takes its probabilities, those of exactly this block must be complete, and
    // the exponential unit must not have begun with the next block.
    for (genvar r = 0; r < ROWS; r++) begin : chk
        logic [5:0] n_take, n_begun, n_done;
        logic       t1, take;                   // as in the row: two cycles after the beat came
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {take, t1} <= '0;
                n_take     <= '0;
                n_begun    <= '0;
                n_done     <= '0;
            end else begin
                {take, t1} <= {t1, v[r] && b[r].vp && b[r].first};
                if (take) n_take <= n_take + 1'b1;
                if (g_exp[r/4].u_exp.e_v && g_exp[r/4].u_exp.e_r == 2'(r % 4)) n_begun <= n_begun + 1'b1;
                // the unit also works for rows that are not in use
                if (g_exp[r/4].u_exp.q_v[r%4] && !g_exp[r/4].u_exp.w_v[r%4] && n_begun != n_done) n_done <= n_done + 1'b1;
            end
        /* verilator lint_off SYNCASYNCNET */
        a_prob: assert property (@(posedge clk) disable iff (!rst_n) take |-> n_done == n_take + 1'b1 && n_begun == n_done);
        /* verilator lint_on SYNCASYNCNET */
    end
`endif
endmodule
`default_nettype wire
