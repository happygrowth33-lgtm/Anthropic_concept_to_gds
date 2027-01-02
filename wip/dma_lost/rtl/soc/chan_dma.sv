// chan_dma: the DMA of a flash channel on the compute die: copies between the flash and the HBM port of the same strip. It stands at the HBM end, where
// lists and data are; what it needs of the flash goes over wires that the strip has already (docs/design/dma.md).
//
//   commands --> 4 places --> chan_dma_ctx, one per kind {write, win} --> chan_dma_rd   orders of groups, words, lost pages     flash -> HBM
//                                                                    \-> chan_dma_wr   pages, planes, lanes, answers           HBM -> flash
// Here: the places for commands, who may use the HBM port, the buffer and the wires up the strip, and the messages that come down.
// Memories stand outside (chan_port). A read of them takes one cycle.
`default_nettype none
module chan_dma #(
    parameter int A_W     = 25,
    parameter int BLK_LG  = 10,                 // pages of a block
    parameter int BANK_LG = 5,                  // planes of a lane
    localparam int PL_LG  = BANK_LG + 2,
    localparam int P_W    = 9 + 22 - BANK_LG + A_W
) (
    input  wire              clk,
    input  wire              rst_n,
    input  wire              lost,              // see chan_port
    input  wire  [15:0]      cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]       cfg_open,
    input  wire  [7:0]       cfg_erases,
    input  wire  [A_W-1:0]   cfg_lo, cfg_hi,
    input  wire              cp_valid,
    output logic             cp_ready,
    input  wire  [75:0]      cp_d,              // {tag 8, win, list, write, page 22, lane 2, word 25, count 16}
    input  wire              win_open,
    input  wire  [15:0]      win_close_in,
    input  wire  [7:0]       share,
    output logic             dn_valid,
    output logic [7:0]       dn_tag,
    output logic [3:0]       dn_err,
    output logic             er_valid,
    output logic [21:0]      er_page,
    output logic [1:0]       er_lane,
    output logic [3:0]       er_code,
    // strip
    input  wire              fw_valid,
    output logic             fw_ready,
    input  wire  [2047:0]    fw_data,
    output logic [2:0]       cu_k,
    output logic [127:0]     cu_d,
    input  wire              cu_ready,
    input  wire  [7:0]       cs,
    // HBM, through chan_mem
    output logic             cw_valid,
    input  wire              cw_ready,
    output logic [A_W-1:0]   cw_addr,
    output logic [2047:0]    cw_data,
    output logic             soon,             // see chan_mem
    output logic             cr_valid,
    input  wire              cr_ready,
    output logic [A_W-1:0]   cr_addr,
    input  wire              cd_valid,          // the word goes from there into the buffer in this cycle
    // buffer 64 x 2,048: 8 words for each lane, one of each list; four banks at the output
    output logic [5:0]       w_wa,
    output logic [3:0]       w_re,
    output logic [5:0]       w_ra,
    input  wire  [3:0][511:0] w_rd,
    // sets, four banks of 16 x 512
    output logic             t_we,
    output logic [3:0][3:0]  t_wa,
    output logic [3:0][511:0] t_wd,
    output logic             t_re,
    output logic [3:0]       t_ra,
    input  wire  [3:0][511:0] t_rd,
    // a line per plane
    output logic             p_we,
    output logic [PL_LG-1:0] p_wa,
    output logic [P_W-1:0]   p_wd,
    output logic             p_re,
    output logic [PL_LG-1:0] p_ra,
    input  wire  [P_W-1:0]   p_rd
);
    // ------------------------------------------------------------- commands wait in the order in which they came; each goes when the context of its kind is free
    typedef struct packed {logic [7:0] tag; logic win, list, write; logic [21:0] page; logic [1:0] lane; logic [A_W-1:0] word; logic [15:0] count;} cmd_t;
    cmd_t [3:0]      cq;
    logic [3:0]      cv, idle, tk, old;         // old: the link was lost while this command waited or came; it only ends
    logic [1:0]      ci;
    logic            cg, put, off, cut;         // off: after a loss, no copy to flash begins
    assign cp_ready = !cv[3];
    assign put      = cp_valid && cp_ready;
    always_comb begin
        ci = '0; cg = 1'b0;
        for (int i = 3; i >= 0; i--) if (cv[i] && idle[{cq[i].write, cq[i].win}] && (old[i] || lost || !(off && cq[i].write))) begin ci = 2'(i); cg = 1'b1; end
        tk = 4'(cg) << {cq[ci].write, cq[ci].win};
    end
    // the free places are at the top: place i takes what stands in place i + 1 if one below or at i goes, a new one goes into the first free place
    logic [3:0] nv;                             // places taken without the one that goes
    always_comb for (int i = 0; i < 4; i++) nv[i] = cg && 2'(i) >= ci ? i < 3 && cv[(i+1) & 3] : cv[i];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cv <= '0;
        else        cv <= nv | (put ? ~nv & (4'(nv << 1) | 4'd1) : 4'd0);
    always_ff @(posedge clk)
        for (int i = 0; i < 4; i++)
            if (nv[i]) begin
                old[i] <= lost || (cg && 2'(i) >= ci ? old[(i+1) & 3] : old[i]);
                if (cg && 2'(i) >= ci) cq[i] <= cq[(i+1) & 3];
            end else if (put) {old[i], cq[i]} <= {lost, cp_d};

    // ------------------------------------------------------------- contexts: 0 read, 1 read in the window, 2 write, 3 write in the window
    logic [3:0]            ru_v, ru_grp, ad_v, dec, bad, lr_v, lr_r, lr_here, ir_v, ir_r, rf_v, rf_r, rf_lost, fi_v, fi_r;
    logic [3:0][21:0]      ru_page, rf_page;
    logic [3:0][1:0]       ru_lane, rf_lane, fi_err;
    logic [3:0][15:0]      ru_left;
    logic [3:0][A_W-1:0]   ru_gb, lr_a;
    logic [3:0][4:0]       ir_i;
    logic [3:0][7:0]       fi_tag;
    logic [3:0]            ad_g;
    logic [63:0]           it_d;
    for (genvar c = 0; c < 4; c++) begin : ctx
        chan_dma_ctx #(.A_W(A_W)) u_c (.clk, .rst_n, .write(1'(c / 2)), .cfg_lo, .cfg_hi, .idle(idle[c]), .tk_v(tk[c]), .tk_tag(cq[ci].tag), .tk_list(cq[ci].list),
            .tk_page(cq[ci].page), .tk_lane(cq[ci].lane), .tk_word(cq[ci].word), .tk_count(cq[ci].count), .tk_old(old[ci] || lost), .cut(cut && 1'(c / 2)),
            .ru_v(ru_v[c]), .ru_page(ru_page[c]), .ru_lane(ru_lane[c]), .ru_left(ru_left[c]), .ru_gb(ru_gb[c]), .ru_grp(ru_grp[c]),
            .ad_v(ad_v[c]), .ad_g, .dec(dec[c]), .bad(bad[c]), .lr_v(lr_v[c]), .lr_a(lr_a[c]), .lr_r(lr_r[c]), .lr_here(lr_here[c]),
            .ir_v(ir_v[c]), .ir_i(ir_i[c]), .ir_r(ir_r[c]), .it_d, .rf_v(rf_v[c]), .rf_page(rf_page[c]), .rf_lane(rf_lane[c]), .rf_lost(rf_lost[c]), .rf_r(rf_r[c]),
            .fi_v(fi_v[c]), .fi_tag(fi_tag[c]), .fi_err(fi_err[c]), .fi_r(fi_r[c]));
    end

    // time that is left in the window
    logic        win_r, win_p, win_e;
    logic [16:0] t_both;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {win_r, win_p, win_e} <= '0;
        else begin
            win_r <= win_open && win_close_in > cfg_t_read;
            win_p <= win_open && win_close_in > cfg_t_prog;
            win_e <= win_open && {1'b0, win_close_in} > t_both;
        end
    always_ff @(posedge clk) t_both <= {1'b0, cfg_t_prog} + {1'b0, cfg_t_erase};

    // ------------------------------------------------------------- messages from the flash end, see npu_wr_back
    logic [7:0]  cs_q;
    logic [2:0]  m_n;                           // words that still come
    logic        m_ev, over;
    logic [1:0]  m_l;
    logic [27:0] sh;
    logic        an_v, ev_v;
    logic [11:0] re_q;                          // a reply waits until the events before it have been looked at
    logic [3:0]  fr_a, m_i;
    assign m_i = cs_q[7:4];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cs_q <= '0;
            m_n  <= '0;
            m_ev <= 1'b0;
            {an_v, ev_v, over, re_q, fr_a} <= '0;
        end else begin
            cs_q <= cs;
            an_v <= m_n == 3'd1 && !m_ev;
            ev_v <= m_n == 3'd1 && m_ev;
            over <= m_n == '0 && m_i == 4'b0010;
            re_q <= {re_q[10:0], m_n == '0 && m_i == 4'b0001};
            fr_a <= 4'(m_n == '0 && m_i[3:2] == 2'b01) << m_i[1:0];
            if (m_n != '0)     m_n <= m_n - 1'b1;
            else if (m_i[3]) begin
                m_n  <= m_i[2] ? 3'd7 : 3'd3;
                m_ev <= m_i[2];
            end
        end
    logic [1:0] m_lq;                           // a new message may begin while the last one is handed on
    always_ff @(posedge clk) begin
        if (m_n == '0) m_l <= m_i[1:0];
        m_lq <= m_l;
        sh   <= {sh[23:0], m_i};
    end

    // ------------------------------------------------------------- flash -> HBM
    logic        co_v, co_r, qu_v, qu_r, xr_v;
    logic [24:0] co_d;
    logic [21:0] xr_page;
    logic [1:0]  xr_lane;
    logic [3:0]  xr_code;
    chan_dma_rd #(.A_W(A_W)) u_rd (.clk, .rst_n, .share, .win_ok(win_r), .ru_v(ru_v[1:0]), .ru_page(ru_page[1:0]), .ru_lane(ru_lane[1:0]), .ru_left(ru_left[1:0]), .ru_gb(ru_gb[1:0]),
        .ru_grp(ru_grp[1:0]), .ad_v(ad_v[1:0]), .ad_g, .dec(dec[1:0]), .bad(bad[1:0]), .co_v, .co_r, .co_d, .qu_v, .qu_r, .re_v(re_q[11]),
        .ev_v, .ev_lane(m_lq), .ev_code(sh[25:22]), .ev_page(sh[21:0]), .over, .er_v(xr_v), .er_page(xr_page), .er_lane(xr_lane), .er_code(xr_code),
        .fw_valid, .fw_ready, .fw_data, .t_we, .t_wa, .t_wd, .t_re, .t_ra, .t_rd, .cw_valid, .cw_ready, .cw_addr, .cw_data);

    // ------------------------------------------------------------- HBM -> flash
    logic            up_v, up_r, xw_v, xw_r, bf_v, bf_r, bf_hold;
    logic [2:0]      up_k;
    logic [127:0]    up_d;
    logic [21:0]     xw_page;
    logic [1:0]      xw_lane;
    logic [3:0]      xw_code, rq_v, rq_r, here;
    logic [3:0][A_W-1:0] rq_a;
    logic [3:0][2:0] wa;
    logic [6:0]      bf_a;
    logic [1:0]      it_b, bf_b;
    logic [2:0]      it_n;
    chan_dma_wr #(.A_W(A_W), .BLK_LG(BLK_LG), .BANK_LG(BANK_LG)) u_wr (.clk, .rst_n, .lost, .off, .cut, .share, .cfg_open, .cfg_erases, .win_ok(win_p), .win_ok0(win_e),
        .ru_v(ru_v[3:2]), .ru_page(ru_page[3:2]), .ru_lane(ru_lane[3:2]), .ru_gb(ru_gb[3:2]), .ad_v(ad_v[3:2]), .dec(dec[3:2]), .bad(bad[3:2]), .up_v, .up_r, .up_k, .up_d,
        .fr_w(cs_q[3:0]), .fr_a, .an_v, .an_lane(m_lq), .an_bank(sh[8:4]), .an_code(sh[3:0]), .er_v(xw_v), .er_r(xw_r), .er_page(xw_page), .er_lane(xw_lane), .er_code(xw_code),
        .rq_v, .rq_r, .rq_a, .soon, .here, .wa, .bf_v, .bf_r, .bf_a, .bf_hold, .bf_d(w_rd[bf_b]), .p_we, .p_wa, .p_wd, .p_re, .p_ra, .p_rd);

    // ------------------------------------------------------------- wires up the strip: orders first, then questions, then pages
    // A word of a page that waits here when the link is lost must not go up later: it would be the first one that the new session takes.
    logic cu_free, cu_page;
    assign cu_free = cu_k == '0 || cu_ready;
    assign cu_page = cu_k[2] || cu_k == 3'd1;
    assign co_r    = cu_free;
    assign qu_r    = cu_free && !co_v;
    assign up_r    = cu_free && !co_v && !qu_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)       cu_k <= '0;
        else if (cu_free) cu_k <= co_v ? 3'd2 : qu_v ? 3'd3 : up_v && !lost ? up_k : 3'd0;
        else if (lost && cu_page) cu_k <= '0;
    always_ff @(posedge clk) if (cu_free && (co_v || up_v)) cu_d <= co_v ? 128'(co_d) : up_d;

    // ------------------------------------------------------------- requests to HBM: the lanes and the lists take turns
    logic [7:0]          hv, hr;
    logic [7:0][A_W-1:0] ha;
    logic [2:0]          h_at, h_i, cr_t, ct;   // {list, lane or context}
    logic                h_go, ct_room, ct_v, cr_v;
    assign hv = {lr_v, rq_v};
    assign ha = {lr_a, rq_a};
    assign {lr_r, rq_r} = hr;
    always_comb begin
        h_i = h_at;
        for (int i = 7; i >= 0; i--) if (hv[h_at + 3'(i)]) h_i = h_at + 3'(i);
        hr = 8'(h_go) << h_i;
    end
    assign h_go     = hv != '0 && (!cr_v || cr_valid && cr_ready);
    assign cr_valid = cr_v && ct_room;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cr_v <= 1'b0;
            h_at <= '0;
        end else begin
            if (!cr_v || cr_valid && cr_ready) cr_v <= hv != '0;
            if (h_go) h_at <= h_i + 1'b1;
        end
    always_ff @(posedge clk) if (h_go) {cr_t, cr_addr} <= {h_i, ha[h_i]};
    eng_fifo #(.W(3), .LG(5)) u_ct (.clk, .rst_n, .i_valid(cr_valid && cr_ready), .i_ready(ct_room), .i_data(cr_t), .o_valid(ct_v), .o_ready(cd_valid), .o_data(ct));
    assign here    = 4'(cd_valid && !ct[2]) << ct[1:0];
    assign lr_here = 4'(cd_valid && ct[2]) << ct[1:0];
    assign w_wa    = ct[2] ? {4'b1000, ct[1:0]} : {1'b0, ct[1:0], wa[ct[1:0]]};

    // ------------------------------------------------------------- output of the buffer: an item of a list goes between two beats
    logic [1:0] ir_c;
    always_comb begin
        ir_c = '0;
        for (int i = 3; i >= 0; i--) if (ir_v[i]) ir_c = 2'(i);
    end
    assign ir_r = 4'(ir_v != '0 && !bf_hold) << ir_c;
    assign bf_r = ir_v == '0;
    assign w_ra = ir_v != '0 ? {4'b1000, ir_c} : {1'b0, bf_a[6:2]};
    assign w_re = ir_v != '0 ? 4'(!bf_hold) << ir_i[ir_c][4:3] : 4'(bf_v) << bf_a[1:0];
    assign it_d = w_rd[it_b][64*it_n +: 64];
    always_ff @(posedge clk) begin
        {it_b, it_n} <= ir_i[ir_c];
        if (bf_v && bf_r) bf_b <= bf_a[1:0];
    end

    // ------------------------------------------------------------- answers
    logic [1:0] rf_c, fi_c;
    logic       rf_g;
    always_comb begin
        rf_c = '0; fi_c = '0;
        for (int i = 3; i >= 0; i--) begin
            if (rf_v[i]) rf_c = 2'(i);
            if (fi_v[i]) fi_c = 2'(i);
        end
    end
    assign xw_r = !xr_v;
    assign rf_g = !xr_v && !xw_v;
    assign rf_r = 4'(rf_v != '0 && rf_g) << rf_c;
    assign fi_r = 4'(fi_v != '0) << fi_c;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {er_valid, dn_valid} <= '0;
        else begin
            er_valid <= xr_v || xw_v || rf_v != '0;
            dn_valid <= fi_v != '0;
        end
    always_ff @(posedge clk) begin
        {er_page, er_lane, er_code} <= xr_v ? {xr_page, xr_lane, xr_code} : xw_v ? {xw_page, xw_lane, xw_code} : {rf_page[rf_c], rf_lane[rf_c], 3'd7, !rf_lost[rf_c]};
        {dn_tag, dn_err}            <= {fi_tag[fi_c], 2'd0, fi_err[fi_c]};
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_back: assert property (@(posedge clk) disable iff (!rst_n) cd_valid |-> ct_v);
    a_cp:   assert property (@(posedge clk) disable iff (!rst_n) cp_valid && !cp_ready |=> cp_valid && $stable(cp_d));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
