// hbm_ctrl: HBM4 controller of one HBF channel.
//
// N_PC pseudo-channels work in lockstep, so a word of 256 bytes is one burst on each of eight.
//
//            +-----------+  row jobs   +-----------+  activate, precharge, refresh
//   hw, hr ->| hbm_front |------------>| hbm_rows  |-----------------------------> PHY
//   kr ----->|           |             +-----------+
//            |           |                | row open     ^ job over
//            |           |  row jobs   +-----------+  word pairs
//            |           |------------>| hbm_cols  |-----------------------------> PHY
//            +-----------+             +-----------+
//               | words                   | read a pair    | what is on its way
//            write buffer (RAM) ----------+--------------------------------------> PHY
//   hd, kd <- hbm_ret <- return buffers (RAM) <----------------------------------- PHY
//
// Port R (ring of the weight stream): writes hw, reads hr, data in order on hd. A read returns
// all writes to its address that were accepted before it or in the same cycle.
// Port K (attention, weights): reads of 4 KiB blocks, or of the words of a block that kr_mask names
// (bit i = word i, at least one). The words come back with the tag of the request and their place in
// the block, in rising order, kd_last with the last one; the words of two requests never mix, but
// requests come back in any order. Only the banks and columns with a wanted word are opened and read.
// A tag is free again in the cycle of its kd_last. Port K sees every write accepted before its
// request or in the same cycle, and perhaps later ones: nothing holds a write back for it.
// Reads are taken only in cycles in which writes can be taken, too. So neither port ever passes a
// write that was offered before or together with the read and still waits.
// Neither hd nor kd can be stopped: ask only for what there is room for.
//
// Addresses count words of 256 bytes. The top part of the address range has no memory behind it
// (three stack IDs x 12,288 rows are 18,874,368 words); the clients must stay below.
`default_nettype none
module hbm_ctrl
    import hbm_pkg::*;
#(
    parameter int N_PC  = 8,                    // pseudo-channels
    parameter int A_W   = 25,
    parameter int N_SID = 3,                    // stack IDs, four DRAM layers each
    parameter int WB_LG = 7,                    // write buffer, word pairs, log2
    parameter int RB_LG = 4,                    // return buffers, word pairs, log2
    parameter int TAG_W = 5,
    localparam int DW   = 256 * N_PC
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire hbm_cfg_t       cfg,            // constant while traffic runs

    input  wire                 hw_valid,
    output logic                hw_ready,
    input  wire [A_W-1:0]       hw_addr,
    input  wire [DW-1:0]        hw_data,
    input  wire                 hr_valid,
    output logic                hr_ready,
    input  wire [A_W-1:0]       hr_addr,
    output logic                hd_valid,
    output logic [DW-1:0]       hd_data,

    input  wire                 kr_valid,
    output logic                kr_ready,
    input  wire [A_W-5:0]       kr_addr,        // word address / 16
    input  wire [TAG_W-1:0]     kr_tag,
    input  wire [15:0]          kr_mask,        // wanted words of the block, at least one
    output logic                kd_valid,
    output logic                kd_last,
    output logic [TAG_W-1:0]    kd_tag,
    output logic [3:0]          kd_word,        // place in the block
    output logic [DW-1:0]       kd_data,

    // RAMs, one read and one write port, read data one cycle after re; lane 0 even, lane 1 odd words
    output logic [1:0]          wb_we,
    output logic [WB_LG-1:0]    wb_waddr,
    output logic [DW-1:0]       wb_wdata,
    output logic                wb_re,
    output logic [WB_LG-1:0]    wb_raddr,
    input  wire [2*DW-1:0]      wb_rdata,
    output logic [2*DW-1:0]     rb_wdata,       // for both return buffers
    output logic [1:0]          rb_we,          // port R
    output logic [RB_LG-1:0]    rb_waddr,
    output logic                rb_re,
    output logic [RB_LG-1:0]    rb_raddr,
    input  wire [2*DW-1:0]      rb_rdata,
    output logic [1:0]          kb_we,          // port K
    output logic [RB_LG-1:0]    kb_waddr,
    output logic                kb_re,
    output logic [RB_LG-1:0]    kb_raddr,
    input  wire [2*DW-1:0]      kb_rdata,

    // PHY. The commands of one cycle belong to the device clocks of that cycle.
    input  wire [2:0]           ph_nck,         // device clocks in the cycle after next
    output logic                ph_col_v,       // word pair: bank group 0, then 1 two device clocks later
    output logic [1:0]          ph_col_p,       // device clock of the first command
    output logic                ph_col_wr,
    output logic                ph_col_ap,
    output logic [PB_W-1:0]     ph_col_pb,
    output logic [COL_W-1:0]    ph_col_col,
    output logic [1:0]          ph_col_m,
    output logic                ph_row_v,       // one bank
    output row_op_e             ph_row_op,
    output logic                ph_row_lane,
    output logic [PB_W-1:0]     ph_row_pb,
    output logic [ROW_W-1:0]    ph_row_row,
    output logic                ph_wd_v,        // two cycles after the command
    output logic [2*DW-1:0]     ph_wd,
    input  wire                 ph_rd_v,        // read pairs in the order of the commands
    input  wire [2*DW-1:0]      ph_rd,

    output hbm_stat_t           stat
);
    localparam int WJ_LG = 3;                   // jobs of up to 64 words: 8 to write, 8 to read
    localparam int RJ_LG = 3;
    localparam int KS    = 20;                  // rows that port K works on: 20 in one bank group each, or 8 in both
    localparam int KQ_LG = 5;
    // Reads on their way through PHY and device: 32 pairs, 4 device clocks each. That covers 46 ns
    // from command to data at 11 Gb/s and more at lower rates; a longer way needs a deeper queue.
    // Lonely words of port K can come faster, but no more than 13 at once and then one every second
    // cycle (ROOM in hbm_cols): 29 in 46 ns.
    localparam int TQ_LG = 5;

    hbm_cfg_t                                   c;
    logic [2:0]                                 nck;
    job_t  [(1<<WJ_LG)-1:0]                     wj;
    logic  [(1<<WJ_LG)-1:0][WB_LG-1:0]          wj_base;
    job_t  [(1<<RJ_LG)-1:0]                     rj;
    kjob_t [KS-1:0]                             kj;
    logic  [KS-1:0][(1<<BLK_W)-1:0][TAG_W-1:0]  kj_tag;
    logic  [KS-1:0][KS-1:0]                     kj_after;
    logic  [WB_LG:0]                            w_used;
    logic                                       order_wait, w_stuck;
    logic  [PB_W-1:0]                           close_pb;
    logic  [PB_W-1:0]                           yield_pb;
    logic                                       yield_v, w_waits, w_open, w_behind, k_run, k_late, claim, w_done, r_done, k_take, k_close, close_v, close_wr, close_ap;
    src_e                                       claim_src;
    logic  [KI_W-1:0]                           claim_idx, k_idx;
    logic  [WJ_LG-1:0]                          w_done_idx;
    logic  [RJ_LG-1:0]                          r_done_idx;
    logic  [BLK_W-1:0]                          k_take_blk;
    logic  [TAG_W-1:0]                          km_tag;
    logic  [15:0]                               km_mask;
    logic  [(N_SID<<BA_W)-1:0]                  row_ok;
    logic                                       rt_v, rt_k, rt_last;
    logic  [1:0]                                rt_m;
    logic  [2:0]                                rt_pair;
    logic  [TAG_W-1:0]                          rt_tag;
    logic                                       ev_act, ev_pre, ev_ref, ev_late, ev_turn, ev_empty, ev_full;

    always_ff @(posedge clk) c <= cfg;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) nck <= '0;
        else        nck <= ph_nck;

    hbm_front #(.A_W(A_W), .N_SID(N_SID), .DW(DW), .WB_LG(WB_LG), .WJ_LG(WJ_LG), .RJ_LG(RJ_LG), .KS(KS), .KQ_LG(KQ_LG), .TAG_W(TAG_W)) u_front (
        .clk, .rst_n, .cfg_idle(c.idle),
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kr_mask,
        .wb_we, .wb_waddr, .wb_wdata,
        .wj, .wj_base, .rj, .kj, .kj_tag, .kj_after, .km_tag, .km_mask, .w_used, .order_wait, .w_stuck,
        .yield_v, .yield_pb, .claim, .claim_src, .claim_idx, .w_done, .w_done_idx, .r_done, .r_done_idx,
        .k_take, .k_close, .k_idx, .k_take_blk);

    hbm_rows #(.N_SID(N_SID), .WJ_LG(WJ_LG), .RJ_LG(RJ_LG), .KS(KS)) u_rows (
        .clk, .rst_n, .cfg(c),
        .wj, .rj, .kj, .kj_after, .w_open, .w_behind, .w_waits, .r_done, .k_run, .k_late, .claim, .claim_src, .claim_idx,
        .yield_v, .yield_pb, .row_ok, .close_v, .close_pb, .close_wr, .close_ap,
        .ph_row_v, .ph_row_op, .ph_row_lane, .ph_row_pb, .ph_row_row,
        .ev_act, .ev_pre, .ev_ref, .ev_late);

    hbm_cols #(.N_SID(N_SID), .WB_LG(WB_LG), .WJ_LG(WJ_LG), .RJ_LG(RJ_LG), .KS(KS), .TAG_W(TAG_W), .RB_LG(RB_LG)) u_cols (
        .clk, .rst_n, .cfg(c), .nck,
        .wj, .wj_base, .rj, .kj, .kj_tag, .kj_after, .km_tag, .km_mask, .w_used, .order_wait, .w_stuck, .w_waits, .yield_v, .yield_pb, .row_ok,
        .w_done, .w_done_idx, .r_done, .r_done_idx, .k_take, .k_close, .k_idx, .k_take_blk,
        .close_v, .close_pb, .close_wr, .close_ap, .w_open, .w_behind, .k_run, .k_late, .wb_re, .wb_raddr,
        .ph_col_v, .ph_col_p, .ph_col_wr, .ph_col_ap, .ph_col_pb, .ph_col_col, .ph_col_m,
        .rt_v, .rt_k, .rt_m, .rt_last, .rt_pair, .rt_tag,
        .ev_turn, .ev_empty, .ev_full);

    // ------------------------------------------------------------------ write data
    logic wb_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {ph_wd_v, wb_q} <= '0;
        else        {ph_wd_v, wb_q} <= {wb_q, wb_re};
    always_ff @(posedge clk) if (wb_q) ph_wd <= wb_rdata;

    // ------------------------------------------------------------------ read data: whose pair is it?
    typedef struct packed {
        logic               k;
        logic [1:0]         m;
        logic               last;
        logic [2:0]         pair;
        logic [TAG_W-1:0]   tag;
    } way_t;
    way_t [(1<<TQ_LG)-1:0]  tq;
    way_t                   d;
    logic [TQ_LG-1:0]       tq_wp, tq_rp;
    logic                   d_v, r_end, r_odd, r_side, k_end, k_last;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tq_wp <= '0;
            tq_rp <= '0;
            d_v   <= 1'b0;
        end else begin
            tq_wp <= tq_wp + TQ_LG'(rt_v);
            tq_rp <= tq_rp + TQ_LG'(ph_rd_v);
            d_v   <= ph_rd_v;
        end
    always_ff @(posedge clk) begin
        if (rt_v) tq[tq_wp] <= '{k: rt_k, m: rt_m, last: rt_last, pair: rt_pair, tag: rt_tag};
        if (ph_rd_v) begin
            d        <= tq[tq_rp];
            rb_wdata <= ph_rd;
        end
    end
    assign rb_we = d_v && !d.k ? d.m : 2'b00;
    assign kb_we = d_v &&  d.k ? d.m : 2'b00;

    hbm_ret #(.DW(DW), .LG(RB_LG), .SW(1)) u_ret_r (
        .clk, .rst_n, .push(d_v && !d.k), .push_m(d.m), .push_s(1'b0),
        .waddr(rb_waddr), .re(rb_re), .raddr(rb_raddr), .rdata(rb_rdata),
        .q_valid(hd_valid), .q_end(r_end), .q_odd(r_odd), .q_s(r_side), .q_data(hd_data));
    hbm_ret #(.DW(DW), .LG(RB_LG), .SW(TAG_W + 4)) u_ret_k (
        .clk, .rst_n, .push(d_v && d.k), .push_m(d.m), .push_s({d.last, d.tag, d.pair}),
        .waddr(kb_waddr), .re(kb_re), .raddr(kb_raddr), .rdata(kb_rdata),
        .q_valid(kd_valid), .q_end(k_end), .q_odd(kd_word[0]), .q_s({k_last, kd_tag, kd_word[3:1]}), .q_data(kd_data));
    assign kd_last = k_last && k_end;

    // ------------------------------------------------------------------ counters
    logic [10:0] ev;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ev   <= '0;
            stat <= '0;
        end else begin
            ev <= {wb_re, rt_v && !rt_k, rt_v && rt_k, ph_col_v && ph_col_m != 2'b11, ev_act, ev_pre, ev_ref, ev_late, ev_turn, ev_empty, ev_full};
            stat.w_pair   <= stat.w_pair + 32'(ev[10]);
            stat.r_pair   <= stat.r_pair + 32'(ev[9]);
            stat.k_pair   <= stat.k_pair + 32'(ev[8]);
            stat.half     <= stat.half + 32'(ev[7]);
            stat.act      <= stat.act + 32'(ev[6]);
            stat.pre      <= stat.pre + 32'(ev[5]);
            stat.refr     <= stat.refr + 32'(ev[4]);
            stat.ref_late <= stat.ref_late + 32'(ev[3]);
            stat.turn     <= stat.turn + 32'(ev[2]);
            stat.empty    <= stat.empty + 32'(ev[1]);
            stat.full     <= stat.full + 32'(ev[0]);
        end

`ifndef SYNTHESIS
    logic [TQ_LG:0] tq_cnt;
    logic [(1<<TAG_W)-1:0] tag_open;            // requests of port K that are not over
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) tag_open <= '0;
        else begin
            if (kd_valid && kd_last)  tag_open[kd_tag] <= 1'b0;
            if (kr_valid && kr_ready) tag_open[kr_tag] <= 1'b1;
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) tq_cnt <= '0;
        else        tq_cnt <= tq_cnt + (TQ_LG+1)'(rt_v) - (TQ_LG+1)'(ph_rd_v);
    // verilator lint_off SYNCASYNCNET
    a_way:  assert property (@(posedge clk) disable iff (!rst_n) int'(tq_cnt) <= 1 << TQ_LG);
    a_tag:  assert property (@(posedge clk) disable iff (!rst_n) kr_valid && kr_ready |-> !tag_open[kr_tag] || (kd_valid && kd_last && kd_tag == kr_tag));
    a_back: assert property (@(posedge clk) disable iff (!rst_n) ph_rd_v |-> tq_cnt != '0);
    // verilator lint_on SYNCASYNCNET
`endif
endmodule
`default_nettype wire
