// What the memory port promises about order and places, for every order of events and for all times: checkers for prove.py, bound into the modules.
//
// prove_node, in mem_node. One word address, one tag, one group number and one picked word are free but fixed; what holds for them holds for all.
//   a_lock   from the read of a word for a single quarter until the word goes back, no other write to its address is on the way to HBM, and all
//            earlier ones are stored: so the read returns them, and nothing gets lost between read and write
//   a_ack    the ACK of a word leaves after the end has reported this very word as stored (with a_take in mem_end: hbm_ctrl has it. R23)
//   a_tag    a read place is given to one field at a time, until its last word has left the read buffer
//   a_count  the count of a group is the number of its fields since the last read, with fields of one group right behind each other, too
//   a_room   never more than 32 words on the way that are not reported
// prove_end, in mem_end: a_take, a_ring (no read of the ring passes a write of its own), a_turn (a word of the node that is due is taken in the next cycle
// in which HBM takes anything). prove_fifo, in mem_fifo: what goes in comes out, once, in order. prove_link, in mem_link_e (with one clock): the words of
// all blocks that hbm_ctrl has been asked for have room before the packer, even if it gives one in every cycle (a_df).
`default_nettype none
module prove_node import soc_rec_pkg::*, mem_pkg::*; #(parameter int GI_W = 3) (
    input wire                  clk, rst_n,
    input wire                  p_go, p_cfg, up_ok, m_picked, mr_go, aq_get, aq_v, lk_v,
    input wire [27:0]           n_a,
    input wire                  p_all, m_can,
    input wire [24:0]           w_a, cm_a, lk_a,
    input wire [2:0]            ms,
    input wire [WO_LG:0]        wo_n, rest,
    input wire [WO_LG+1:0]      ok_n, aq_n,                             // aq_n: words in the array of the queue of ACKs
    // tags
    input wire [31:0]           tag_free, tag_open,
    input wire                  ft_v, is_go, dn_valid, dn_last, rd_v, rd_get, nx_v, nx_take, cu_v, cu_end,
    input wire [4:0]            ft, dn_tag, rd_tag, nx_tag, cu_tag,
    // groups
    input wire                  gc_we, gc_re, gc_put, g1_v, g1_fw, g1_all, g1_grp, g0_go, g0_grp,
    input wire [GI_W-1:0]       gc_waddr, gc_raddr,
    input wire [6:0]            gc_wdata, gc_rdata, g1_cnt, cnt,
    input wire field_t          g1, g0,
    input wire [GI_W:0]         swept
);
    logic run;                                                          // the first cycle is the reset, no other one is
    initial run = 1'b0;
    always_ff @(posedge clk) run <= 1'b1;
    always @(posedge clk) r_reset: assume (rst_n == run);
    localparam logic [2:0] M_IDLE = 0, M_LOCK = 1, M_WAIT = 2, M_ASK = 3, M_READ = 4, M_SEND = 5;

    // ---- words on the way
    logic [24:0]    A, A_q;                                             // nothing drives A, T and G: they may be anything, but they stay
    logic [4:0]     T, T_q;
    logic [GI_W-1:0] G, G_q;
    always_ff @(posedge clk) {A_q, T_q, G_q} <= {A, T, G};
    always @(posedge clk) r_same: assume (!run || {A, T, G} == {A_q, T_q, G_q});
    logic [6:0]     last;                                               // reports still to come until the last word to A is stored
    logic [7:0]     aqn;                                                // entries of the queue of ACKs
    wire [24:0]     p_a  = m_can ? lk_a : p_all ? w_a : cm_a;
    wire            p_A  = p_go && !p_cfg && p_a == A;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {last, aqn} <= '0;
        else begin
            last <= p_A ? 7'(wo_n) + 7'd1 - 7'(up_ok) : last - 7'(up_ok && last != '0);
            aqn  <= aqn + 8'(p_go) - 8'(aq_get);
        end
    always @(posedge clk) r_ok:   assume (!(run && up_ok) || wo_n != '0);                           // mem_end reports a word once: a_take there
    always @(posedge clk) h_ms:   assert (!run || ms <= M_SEND);
    always @(posedge clk) a_room: assert (!run || wo_n <= 6'd32);
    always @(posedge clk) h_last: assert (!run || last <= 7'(wo_n));
    always @(posedge clk) h_wait: assert (!(run && ms == M_WAIT && lk_a == A) || last <= 7'(rest));
    always @(posedge clk) h_rest: assert (!(run && ms == M_WAIT) || rest <= wo_n);
    always @(posedge clk) a_lock: assert (!(run && ms >= M_ASK && lk_a == A) || last == '0);
    always @(posedge clk) a_read: assert (!(run && mr_go && lk_a == A) || (last == '0 && !p_A));
    always @(posedge clk) h_sum:  assert (!run || aqn == 8'(wo_n) + 8'(ok_n));
    always @(posedge clk) h_aq:   assert (!run || (aqn == 8'(aq_n) + 8'(aq_v) && aq_n <= 7'd64));
    // one picked word, any
    logic           mark;                                               // nothing drives it: any moment
    logic           seen;
    logic [7:0]     pos, apos;                                          // reports, and entries that leave the queue, up to this word
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {seen, pos, apos} <= '0;
        else if (!seen) begin
            if (mark && p_go) {seen, pos, apos} <= {1'b1, 8'(wo_n) + 8'd1 - 8'(up_ok), aqn + 8'd1 - 8'(aq_get)};
        end else begin
            pos  <= pos  - 8'(up_ok && pos != '0);
            apos <= apos - 8'(aq_get && apos != '0);
        end
    always @(posedge clk) h_pos:  assert (!(run && seen && pos != '0) || (apos == pos + 8'(ok_n) && pos <= 8'(wo_n)));
    always @(posedge clk) h_apos: assert (!(run && seen && pos == '0) || apos <= 8'(ok_n));
    always @(posedge clk) a_ack:  assert (!(run && seen && aq_get && apos == 8'd1) || pos == '0);

    // ---- tags
    logic           in_q;                                               // complete, not looked at yet
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) in_q <= 1'b0;
        else        in_q <= (in_q && !(rd_get && rd_tag == T)) || (dn_valid && dn_last && dn_tag == T);
    always @(posedge clk) r_dn: assume (!(run && dn_valid) || tag_open[dn_tag]);                    // the end brings words of open requests only
    always @(posedge clk) r_rd: assume (!(run && rd_v && rd_tag == T) || in_q);                     // prove_fifo
    wire [2:0] uses = 3'(tag_free[T]) + 3'(ft_v && ft == T) + 3'(tag_open[T]) + 3'(in_q) + 3'(nx_v && nx_tag == T) + 3'(cu_v && cu_tag == T);
    always @(posedge clk) a_tag:   assert (!run || uses == 3'd1);
    always @(posedge clk) a_fresh: assert (!(run && is_go && ft == T) || !(tag_open[T] || in_q || (nx_v && nx_tag == T) || (cu_v && cu_tag == T)));

    // ---- groups: the RAM is only looked at in place G
    logic [6:0]     ram, seen_d, n_G;                                   // its content; what the read port shows; fields of G since the last read of a block
    logic           rd_G;
    always_ff @(posedge clk) begin
        if (gc_re) begin rd_G <= gc_raddr == G; seen_d <= ram; end      // a write in the same cycle is not seen
        if (gc_we && gc_waddr == G) ram <= gc_wdata;
    end
    always @(posedge clk) r_ram: assume (!(run && rd_G) || gc_rdata == seen_d);
    wire g1_G = g1_v && g1_grp && g1.gidx[GI_W-1:0] == G;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)              n_G <= '0;
        else if (gc_put && g1_G) n_G <= g1_all ? '0 : n_G + 7'd1;
    wire clean = swept[GI_W] || swept[GI_W-1:0] > G;
    always @(posedge clk) h_swept: assert (!run || !swept[GI_W] || swept[GI_W-1:0] == '0);
    always @(posedge clk) h_grp:   assert (!run || g1_grp == (g1.members != '0));
    always @(posedge clk) h_none:  assert (!run || clean || (n_G == '0 && !g1_G));
    always @(posedge clk) h_ram:   assert (!run || !clean || ram == n_G);
    always @(posedge clk) h_g1:    assert (!(run && g1_G) || ((g1_fw ? g1_cnt : gc_rdata) == n_G && (g1_fw || rd_G)));
    always @(posedge clk) a_count: assert (!(run && g1_G) || cnt == n_G + 7'd1);

    // it can happen at all
    always @(posedge clk) c_lock: cover (run && ms == M_SEND && lk_a == A && wo_n != '0);
    always @(posedge clk) c_ack:  cover (run && seen && aq_get && apos == 8'd1);
    always @(posedge clk) c_fw:   cover (run && g1_G && g1_fw && gc_put && g1_all);
endmodule
bind mem_node prove_node #(.GI_W(GI_W)) u_prove (.*, .ms(3'(ms)), .aq_n(u_aq.u_p.n));

module prove_end import mem_pkg::*; #(parameter int MD = 256) (
    input wire              clk, rst_n,
    input wire              up_valid, up_ready, up_ok, n_any, n_v, n_cfg, n_get, n_sel, n_took, mine, hw_valid, hw_ready, hr_valid, hr_ready,
    input wire              m_hw_valid, m_hw_ready, m_hr_valid, m_hr_ready, m_kr_valid, m_kr_ready,
    input wire [24:0]       m_hw_addr, hw_addr,
    input wire [27:0]       n_a,
    input wire [MD-1:0]     m_hw_data, hw_data, n_d,
    input wire [1:0]        beat,
    input wire              ws_re,
    input wire [3:0][MD/4+6:0] ws_rdata
);
    logic run;
    initial run = 1'b0;
    always_ff @(posedge clk) run <= 1'b1;
    always @(posedge clk) r_reset: assume (rst_n == run);
    always @(posedge clk) r_ctrl:  assume (!(m_hr_ready || m_kr_ready) || m_hw_ready);              // promise of hbm_ctrl (assertion a_pass there)
    logic re_q;
    logic [3:0][MD/4+6:0] rd_q;
    always_ff @(posedge clk) {re_q, rd_q} <= {ws_re, ws_rdata};
    always @(posedge clk) r_ram:   assume (!run || re_q || ws_rdata == rd_q);                       // the RAM keeps its output until the next re
    logic took;                                                                                     // hbm_ctrl has taken the word at the head, or the settings have
    logic [7:0] in, out;                                                                            // complete words that came; reports
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {took, in, out} <= '0;
        else begin
            took <= (m_hw_valid && m_hw_ready && n_sel && m_hw_addr == n_a[24:0] && m_hw_data == n_d && n_v) || (n_cfg && n_get);
            in   <= in + 8'(up_valid && up_ready && beat == 2'd3);
            out  <= out + 8'(up_ok);
        end
    always @(posedge clk) a_take: assert (!(run && up_ok) || took);
    always @(posedge clk) a_drop: assert (!(run && took) || up_ok);
    always @(posedge clk) a_ring: assert (!run || !(hr_valid && hr_ready && hw_valid && !hw_ready));
    always @(posedge clk) a_hw:   assert (!(run && hw_valid && hw_ready) || (m_hw_valid && m_hw_ready && m_hw_addr == hw_addr && m_hw_data == hw_data));
    always @(posedge clk) a_hr:   assert (!run || ((hr_valid && hr_ready) == (m_hr_valid && m_hr_ready)));
    always @(posedge clk) a_kr:   assert (!(run && m_kr_valid && m_kr_ready && n_v) || m_hw_ready);
    always @(posedge clk) a_turn: assert (!(run && mine && m_hw_ready) || n_took);
    always @(posedge clk) h_mine: assert (!(run && mine) || n_v);
    always @(posedge clk) c_both: cover (run && mine && hw_valid && hr_valid && m_hw_ready && m_hr_ready);
endmodule
bind mem_end prove_end #(.MD(MD)) u_prove (.*);

module prove_fifo #(parameter int W = 8, parameter int LG = 5) (
    input wire          clk, rst_n, put, full, valid, get,
    input wire [W-1:0]  d, q,
    input wire [LG-1:0] wa, ra,
    input wire [LG:0]   n,                                              // words in the RAM, from mem_fifo_ptr
    input wire [W-1:0]  m [1 << LG]
);
    logic run;
    initial run = 1'b0;
    always_ff @(posedge clk) run <= 1'b1;
    always @(posedge clk) r_reset: assume (rst_n == run);
    always @(posedge clk) r_put:   assume (!(put && full) && !(get && !valid));
    logic           mark;                                               // one word, any: nothing drives this bit
    logic           seen;
    logic [W-1:0]   dm;
    logic [LG+1:0]  pos, tot;                                           // words up to it, words in there with the output
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {seen, pos, tot} <= '0;
        else begin
            tot <= tot + (LG+2)'(put) - (LG+2)'(get);
            if (!seen) begin
                if (mark && put) {seen, pos} <= {1'b1, tot + (LG+2)'(1) - (LG+2)'(get)};
            end else pos <= pos - (LG+2)'(get && pos != '0);
        end
    always_ff @(posedge clk) if (!seen) dm <= d;
    wire [LG+1:0] in_ram = tot - (LG+2)'(valid);
    wire [LG-1:0] at = ra + LG'(pos - (LG+2)'(1) - (LG+2)'(valid));     // where it stands in the array
    always @(posedge clk) h_n:    assert (!run || (in_ram <= (LG+2)'(1 << LG) && (!valid || tot != '0) && full == (in_ram == (LG+2)'(1 << LG))));
    always @(posedge clk) h_ptr:  assert (!run || LG'(wa - ra) == LG'(in_ram) && in_ram == (LG+2)'(n));
    always @(posedge clk) h_pos:  assert (!(run && seen) || pos <= tot);
    always @(posedge clk) h_mem:  assert (!(run && seen && pos > (LG+2)'(valid)) || m[at] == dm);
    always @(posedge clk) h_out:  assert (!(run && seen && valid && pos == (LG+2)'(1)) || q == dm);
    always @(posedge clk) a_fifo: assert (!(run && seen && get && pos == (LG+2)'(1)) || q == dm);
    always @(posedge clk) c_deep: cover (run && seen && valid && get && pos == (LG+2)'(1) && tot == (LG+2)'(1 << LG));
endmodule
bind mem_fifo prove_fifo #(.W(W), .LG(LG)) u_prove (.*, .n(u_p.n));

module prove_link import mem_pkg::*; #(parameter int DF_LG = 6) (
    input wire              clk, rst_n, dn_valid, f_valid, df_re, kq_valid,
    input wire [15:0]       kq_mask,
    input wire [TAG_W+4:0]  due,
    input wire [DF_LG:0]    df_n, n,
    input wire [2:0]        j                                           // eighths of the last word that still stand in the packer
);
    logic run;
    initial run = 1'b0;
    always_ff @(posedge clk) run <= 1'b1;
    always @(posedge clk) r_reset: assume (rst_n == run);
    // counted here once more, from the masks that go to hbm_ctrl: an assumption about `due` itself would hide a fault in `due`
    logic [TAG_W+4:0] asked;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) asked <= '0;
        else        asked <= asked + (kq_valid ? (TAG_W+5)'($countones(kq_mask)) : '0) - (TAG_W+5)'(dn_valid);
    always @(posedge clk) r_dn:    assume (!(run && dn_valid) || asked != '0);          // hbm_ctrl brings what it was asked for, and nothing else
    always @(posedge clk) h_asked: assert (!run || due == asked);
    localparam int LIM = 8 * ((1 << DF_LG) - 2);
    wire [11:0] sum = 12'(due) + 12'({df_n, 3'd0});
    // counted in 8 bits: in 7 bits this would also hold for 127 words in a RAM of 64 places with df_n = 0, a state that cannot be reached and in which a word would be lost
    always @(posedge clk) h_n:     assert (!run || (DF_LG+2)'(df_n) == (DF_LG+2)'(n) + (DF_LG+2)'(f_valid));
    always @(posedge clk) h_out:   assert (!run || f_valid || n <= (DF_LG+1)'(1));
    always @(posedge clk) h_due:   assert (!run || 12'(due) <= 12'(LIM));
    always @(posedge clk) h_one:   assert (!run || f_valid || sum <= 12'(LIM + 7));
    always @(posedge clk) h_some:  assert (!run || !f_valid || sum + 12'(j) <= 12'(LIM + 14));
    always @(posedge clk) a_df:    assert (!(run && dn_valid) || !n[DF_LG]);
    always @(posedge clk) c_full:  cover (run && df_n >= (DF_LG+1)'(3));               // one more every eighth cycle; tb_link and run.py near get to 62
endmodule
bind mem_link_e prove_link #(.DF_LG(DF_LG)) u_prove (.*, .n(u_f.n), .j(u_pack.j));
module prove_link_top import mem_pkg::*; #(parameter int MD = 256, localparam int SB = TAG_W + 5) (
    input wire                          clk, rst_n, up_ok, dn_valid, dn_last, li_v, li_cr,
    input wire [TAG_W-1:0]              dn_tag,
    input wire [3:0]                    dn_word,
    input wire [MD-1:0]                 dn_d,
    input wire [1+KQ_W+1+UP_W-1:0]      li_d,
    input wire [MD+SB-1:0]              df_rdata
);
    mem_link_e #(.MD(MD)) u_e (.*, .li_clk(clk), .up_valid(), .kq_valid(), .kq_block(), .kq_tag(), .kq_mask(), .ws_we(), .ws_waddr(), .ws_wdata(), .lo_clk(), .lo_v(), .lo_cr(), .lo_d(),
        .df_we(), .df_waddr(), .df_wdata(), .df_re(), .df_raddr());
endmodule
module link_clk (input wire clk, rst_n, output wire lo_clk);            // stands in for the one of link_word.sv, which uses both edges
    assign lo_clk = 1'b0;
endmodule
`default_nettype wire
