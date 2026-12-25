// hbm_cols: which word pair goes next, and at which device clock.
//
// Traffic runs in phases, because a change between writing and reading costs about 25 ns of
// silence on the data pins. Writes go first, because the flash stream stands behind them: they are
// due if w_hi word pairs wait, no more writes can be taken, a read or a refresh waits for a write
// or its open row, or a write is old. Then a read phase ends as soon as port R has sent r_len pairs
// and port K is no longer behind its guaranteed share (or has sent K_MOST blocks to catch up). It
// ends at once if there is nothing to read. A write phase runs until it is dry, or ends after w_len
// pairs if there are reads; port K counts for this only while it is behind its share. If it ends
// while a complete row of writes has no open row, because a reader is in its bank pair, the next
// write phase counts as near at once: the readers must not settle in front of the writes again.
//   writes   two row jobs are loaded; with w_ilv they take turns pair by pair, so that writes to
//            two stack IDs hide the longer distance inside one bank group
//   reads    port R in order, in bursts of r_burst pairs; port K one 4 KiB block at a time. The
//            ring goes first unless port K is behind its guaranteed share or its row is in the way.
// Chosen pairs pass a short queue. The issue stage at its end counts device clocks: the
// controller runs at 1 GHz, the device at 2 to 2.75 clocks per cycle, so a pair is sent as soon
// as one of the device clocks of the coming cycle is late enough, and says which one.
`default_nettype none
module hbm_cols
    import hbm_pkg::*;
#(
    parameter int N_SID = 3,
    parameter int WB_LG = 7,
    parameter int WJ_LG = 3,
    parameter int RJ_LG = 3,
    parameter int KS    = 8,
    parameter int TAG_W = 5,
    parameter int RB_LG = 4,                    // return buffers, word pairs, log2
    localparam int WJ   = 1 << WJ_LG,
    localparam int RJ   = 1 << RJ_LG,
    localparam int NB   = 1 << BLK_W,
    localparam int NP   = N_SID << BA_W
) (
    input  wire                                 clk,
    input  wire                                 rst_n,
    input  wire hbm_cfg_t                       cfg,
    input  wire [2:0]                           nck,        // device clocks in the cycle that is being filled

    input  wire job_t  [WJ-1:0]                 wj,
    input  wire [WJ-1:0][WB_LG-1:0]             wj_base,
    input  wire job_t  [RJ-1:0]                 rj,
    input  wire kjob_t [KS-1:0]                 kj,
    input  wire [KS-1:0][NB-1:0][TAG_W-1:0]     kj_tag,
    input  wire [KS-1:0][KS-1:0]                kj_after,
    input  wire [WB_LG:0]                       w_used,
    input  wire                                 order_wait,
    input  wire                                 w_waits,    // a complete row of writes has no open row
    input  wire                                 w_stuck,
    input  wire                                 yield_v,    // the open row of this bank pair is in the way
    input  wire [PB_W-1:0]                      yield_pb,
    input  wire [NP-1:0]                        row_ok,

    output logic                                w_done,
    output logic [WJ_LG-1:0]                    w_done_idx,
    output logic                                r_done,
    output logic [RJ_LG-1:0]                    r_done_idx,
    output logic                                k_take,
    output logic [2:0]                          k_take_idx,
    output logic [BLK_W-1:0]                    k_take_blk,
    output logic                                k_close,
    output logic [2:0]                          k_close_idx,
    output logic                                close_v,
    output logic [PB_W-1:0]                     close_pb,
    output logic                                close_wr,
    output logic                                close_ap,

    output logic                                w_open,     // write rows are wanted now or soon
    output logic                                w_behind,   // the last write phase left writes behind
    output logic                                k_run,      // port K gets slots, its rows will not wait for long
    output logic                                k_late,     // it is behind its guaranteed share

    output logic                                wb_re,
    output logic [WB_LG-1:0]                    wb_raddr,

    output logic                                ph_col_v,
    output logic [1:0]                          ph_col_p,   // device clock inside the cycle
    output logic                                ph_col_wr,
    output logic                                ph_col_ap,
    output logic [PB_W-1:0]                     ph_col_pb,
    output logic [COL_W-1:0]                    ph_col_col,
    output logic [1:0]                          ph_col_m,   // words of the pair

    output logic                                rt_v,       // a read was sent
    output logic                                rt_k,
    output logic [1:0]                          rt_m,
    output logic                                rt_last,
    output logic [TAG_W-1:0]                    rt_tag,

    output logic                                ev_turn,
    output logic                                ev_empty,
    output logic                                ev_full
);
    localparam int QD    = 4;                   // issue queue
    localparam int QUIET = 16;                  // cycles without a pair: do not wait for the other jobs
    localparam int RUN_W = 6;                   // port K counts as served for 2**RUN_W cycles
    localparam int EARLY = 16;                  // write rows open this many pairs before the phase is due
    localparam int K_MOST = 31;                 // blocks of port K for which due writes wait
    localparam int ROOM  = (2 << RB_LG) - 6;    // words on their way to a return buffer; the rest is for jitter
    localparam int AUX_W = WB_LG > TAG_W ? WB_LG : TAG_W;
    localparam int BAL_W = 18;                  // balance of port K in 1/256 pair, and its limits
    localparam int OWED  = 120000;
    localparam int SPENT = 2048;

    typedef struct packed {
        logic               wr;
        logic               k;
        logic               fin;                // last of its job
        logic               ap;
        logic [1:0]         m;                  // words present; none: only the end of a job
        logic [PB_W-1:0]    pb;
        logic [COL_W-1:0]   col;
        logic [AUX_W-1:0]   aux;                // place in the write buffer, or tag
        logic [3:0]         idx;
    } pair_t;

    typedef enum logic [1:0] {G_PICK, G_W, G_R, G_K} gen_e;
    gen_e       g;
    logic       wr_mode, q_ok;
    logic       send_w, send_r, send_k, end_r;  // what leaves the generator in this cycle
    logic       k_start;                        // port K gets the next eight pairs
    logic       k_short;                        // it is behind its guaranteed share
    logic [4:0] b_cnt;                          // pairs of the burst so far

    // ------------------------------------------------------------------ writes: two loaded jobs
    job_t                   wl;                 // copy of the next job to load
    logic [WB_LG-1:0]       wl_base;
    logic                   wl_ok, w_load, w_slot, w_sel, w_cur, w_has, w_fin;
    logic [WJ_LG-1:0]       wl_i;
    logic [WJ-1:0]          w_taken;
    logic [1:0]             wc_v, wc_ok, wc_f1, wc_l0;
    logic [1:0][WJ_LG-1:0]  wc_i;
    logic [1:0][PB_W-1:0]   wc_pb;
    logic [1:0][COL_W-1:0]  wc_col, wc_end;
    logic [1:0][WB_LG-1:0]  wc_ra;
    assign w_load = wl_ok && wc_v != 2'b11;
    assign w_slot = wc_v[0];
    assign w_has  = wc_ok != '0;
    assign w_sel  = wc_ok[w_cur ^ cfg.w_ilv] ? w_cur ^ cfg.w_ilv : ~(w_cur ^ cfg.w_ilv);
    assign w_fin  = wc_col[w_sel] == wc_end[w_sel];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wl_ok   <= 1'b0;
            wl_i    <= '0;
            w_taken <= '0;
            wc_v    <= '0;
            wc_ok   <= '0;
            w_cur   <= 1'b0;
        end else begin
            wl_ok <= !w_load && wj[wl_i].v && wj[wl_i].act && !w_taken[wl_i];
            if (w_done) w_taken[w_done_idx] <= 1'b0;
            for (int c = 0; c < 2; c++) wc_ok[c] <= wc_v[c] && row_ok[wc_pb[c]];
            if (w_load) begin
                wc_v[w_slot]  <= 1'b1;
                w_taken[wl_i] <= 1'b1;
                wl_i          <= wl_i + 1'b1;
            end
            if (send_w) begin
                w_cur <= w_sel;
                if (w_fin) begin
                    wc_v[w_sel]  <= 1'b0;
                    wc_ok[w_sel] <= 1'b0;
                end
            end
        end
    always_ff @(posedge clk) begin
        wl      <= wj[wl_i];
        wl_base <= wj_base[wl_i];
        if (send_w) begin
            wc_col[w_sel] <= wc_col[w_sel] + 1'b1;
            wc_ra[w_sel]  <= wc_ra[w_sel] + 1'b1;
            wc_f1[w_sel]  <= 1'b0;
        end
        if (w_load) begin
            wc_i[w_slot]   <= wl_i;
            wc_pb[w_slot]  <= wl.pb;
            wc_col[w_slot] <= wl.first[OFF_W-1:1];
            wc_end[w_slot] <= wl.last[OFF_W-1:1];
            wc_f1[w_slot]  <= wl.first[0];
            wc_l0[w_slot]  <= !wl.last[0];
            wc_ra[w_slot]  <= wl_base;
        end
    end

    // ------------------------------------------------------------------ reads of port R, in order
    // The job may still grow: rs_lim counts the word pairs that are complete so far.
    job_t               rl;
    logic               rl_ok, rs_v, rs_ok, rs_f1, rs_l0, rs_fin, r_has, r_last, r_dry;
    logic [RJ_LG-1:0]   r_ptr;
    logic [PB_W-1:0]    rs_pb;
    logic [COL_W:0]     rs_col, rs_lim;
    logic [COL_W-1:0]   rs_end;
    assign r_has  = rs_v && rs_ok && rs_col < rs_lim;
    assign r_last = rs_fin && rs_col[COL_W-1:0] == rs_end;
    assign r_dry  = rs_v && rs_fin && rs_col == rs_lim;         // closed after its last pair had left
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rl_ok  <= 1'b0;
            rs_v   <= 1'b0;
            rs_ok  <= 1'b0;
            rs_fin <= 1'b0;
            rs_lim <= '0;
            r_ptr  <= '0;
        end else begin
            rl_ok <= !end_r && rj[r_ptr].v && rj[r_ptr].act;
            if (end_r) begin
                rs_v  <= 1'b0;
                r_ptr <= r_ptr + 1'b1;
            end else if (!rs_v && rl_ok) rs_v <= 1'b1;
            rs_ok  <= rs_v && !end_r && row_ok[rs_pb];
            rs_fin <= rs_v && !end_r && rl.sealed;
            rs_lim <= rs_v && !end_r ? {1'b0, rl.last[OFF_W-1:1]} + (COL_W+1)'(rl.last[0] || rl.sealed) : '0;
        end
    always_ff @(posedge clk) begin
        rl     <= rj[r_ptr];
        rs_end <= rl.last[OFF_W-1:1];
        rs_l0  <= !rl.last[0];
        if (!rs_v) begin
            rs_pb  <= rl.pb;
            rs_col <= {1'b0, rl.first[OFF_W-1:1]};
            rs_f1  <= rl.first[0];
        end else if (send_r) begin
            rs_col <= rs_col + 1'b1;
            rs_f1  <= 1'b0;
        end
    end

    // ------------------------------------------------------------------ reads of port K, oldest open row first
    logic [KS-1:0]      k_rdy, k_urg;
    logic               kn_v, kn_u, k_has, ks_end, k_act;
    logic [2:0]         kn_i, kn_wait, ks_i, ko_i;
    logic [PB_W-1:0]    kn_pb, ks_pb, ko_pb;
    logic [BLK_W-1:0]   kn_b, ks_b, ko_b;
    logic [NB-1:0]      ko_blk;
    logic [TAG_W-1:0]   kn_tag, ks_tag;
    logic [RUN_W-1:0]   k_hot;
    assign k_has = kn_v && kn_wait == '0;
    always_comb begin
        ko_i   = '0;
        ko_pb  = '0;
        ko_blk = '0;
        for (int i = 0; i < KS; i++)
            if (k_urg != '0 ? k_urg[i] : k_rdy[i] && (k_rdy & kj_after[i]) == '0) begin
                ko_i   |= 3'(i);
                ko_pb  |= kj[i].pb;
                ko_blk |= kj[i].blk;
            end
        ko_b = '0;
        for (int b = NB - 1; b >= 0; b--) if (ko_blk[b]) ko_b = BLK_W'(b);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            k_rdy   <= '0;
            k_urg   <= '0;
            kn_v    <= 1'b0;
            kn_u    <= 1'b0;
            kn_wait <= '0;
            k_act   <= 1'b0;
            k_take  <= 1'b0;
            k_close <= 1'b0;
            k_hot   <= '0;
            k_run   <= 1'b0;
            k_late  <= 1'b0;
        end else begin
            k_act <= 1'b0;
            for (int i = 0; i < KS; i++) begin
                k_rdy[i] <= kj[i].v && kj[i].act && kj[i].blk != '0 && row_ok[kj[i].pb];
                k_urg[i] <= kj[i].v && kj[i].act && kj[i].blk != '0 && row_ok[kj[i].pb] && yield_v && kj[i].pb == yield_pb;
                if (kj[i].v && kj[i].act && kj[i].blk != '0) k_act <= 1'b1;
            end
            kn_v    <= k_rdy != '0;
            kn_u    <= k_urg != '0;
            // after a block was taken it lasts three cycles until kn no longer shows it
            kn_wait <= k_start ? '1 : kn_wait >> 1;
            k_take  <= k_start;
            // a block that was only served because it was in the way says nothing about the next one
            k_hot   <= k_start && !kn_u ? '1 : k_hot - RUN_W'(k_hot != '0);
            k_run   <= k_hot != '0 || k_short;
            k_late  <= k_short;
            // half way through the block: is it the last one of its row?
            k_close <= send_k && b_cnt[2:0] == 3'd3;
        end
    always_ff @(posedge clk) begin
        kn_i   <= ko_i;
        kn_pb  <= ko_pb;
        kn_b   <= ko_b;
        kn_tag <= kj_tag[ko_i][ko_b];
        if (k_start) begin
            ks_i   <= kn_i;
            ks_pb  <= kn_pb;
            ks_b   <= kn_b;
            ks_tag <= kn_tag;
        end
        if (k_close) ks_end <= kj[ks_i].blk == '0;
    end
    assign k_take_idx  = ks_i;
    assign k_take_blk  = ks_b;
    assign k_close_idx = ks_i;

    // ------------------------------------------------------------------ whose turn it is
    logic [7:0]                 p_cnt;          // pairs of this phase, without those of port K
    logic [4:0]                 k_cnt;          // blocks of port K in this phase that due writes had to wait for
    logic signed [BAL_W-1:0]    bal;            // what port K is short of, in 1/256 pair
    logic signed [BAL_W-1:0]    share, bal_k;   // all signed, or the comparisons below are not
    logic [4:0]                 q_cnt;          // quiet cycles
    logic [11:0]                w_time;         // cycles that a write has waited
    logic                       w_want, w_left, w_early, w_meets, r_act, rd_now, k_more, quiet, k_wait, p_full, w_go;
    logic [2:0]                 r_turn;         // port R changes to its next row
    assign quiet   = q_cnt == 5'(QUIET);
    assign rd_now  = r_has || (k_has && k_short);               // reads that may cut a write phase short
    assign k_more  = k_act && k_short && !quiet && k_cnt != 5'(K_MOST);    // and those that delay it
    assign k_short = bal > 0;
    assign share   = $signed(BAL_W'(cfg.k_share));
    assign bal_k   = bal - $signed(BAL_W'(256)) + share;
    assign p_full  = p_cnt >= (wr_mode ? cfg.w_len : cfg.r_len);
    assign send_w  = g == G_W && w_has && q_ok && !(rd_now && p_full);
    assign send_r  = g == G_R && r_has && q_ok;
    assign send_k  = g == G_K && q_ok;
    assign end_r   = (send_r && r_last) || (g == G_PICK && q_ok && r_dry);
    assign k_start = g == G_PICK && !wr_mode && k_has && !r_dry && (kn_u || (!w_go && (k_short || !(r_has || r_turn[0]))));
    assign w_go    = w_has && w_want && !k_more && (p_full || !r_act || quiet);
    assign w_early = w_left || w_used >= (WB_LG+1)'(cfg.w_hi) - (WB_LG+1)'(EARLY) || cfg.w_hi < 8'(EARLY);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            g       <= G_PICK;
            wr_mode <= 1'b0;
            b_cnt   <= '0;
            p_cnt   <= '0;
            k_cnt   <= '0;
            bal     <= '0;
            q_cnt   <= '0;
            w_time  <= '0;
            w_want  <= 1'b0;
            w_open  <= 1'b0;
            w_behind <= 1'b0;
            w_left  <= 1'b0;
            w_meets <= 1'b0;
            r_act   <= 1'b0;
            r_turn  <= '0;
            k_wait  <= 1'b0;
            ev_turn <= 1'b0;
        end else begin
            // the issue queue hides these cycles; a block of port K would not fit into them
            r_turn  <= end_r ? '1 : r_turn >> 1;
            ev_turn <= 1'b0;
            case (g)
                G_PICK: begin
                    b_cnt <= '0;
                    if (r_dry) ;                                // ends the job, nothing else in this cycle
                    else if (wr_mode) begin
                        if (w_has && !(rd_now && p_full)) g <= G_W;
                        else if ((rd_now && p_full) || ((r_has || k_has) && wc_v == '0)) begin
                            wr_mode <= 1'b0;
                            p_cnt   <= '0;
                            w_left  <= w_waits;
                        end
                    end else if (k_start) begin
                        g <= G_K;
                        if (w_has && w_want && k_cnt != 5'(K_MOST)) k_cnt <= k_cnt + 1'b1;
                    end else if (w_go) begin
                        g       <= G_W;
                        wr_mode <= 1'b1;
                        ev_turn <= 1'b1;
                        p_cnt   <= '0;
                        k_cnt   <= '0;
                    end else if (r_has) g <= G_R;
                end
                G_W: if (!send_w && q_ok) g <= G_PICK;
                G_R: if (!r_has || (send_r && (r_last || b_cnt + 1'b1 >= cfg.r_burst))) g <= G_PICK;
                default: if (send_k && b_cnt[2:0] == '1) g <= G_PICK;
            endcase
            if (send_w || send_r || send_k)              b_cnt <= b_cnt + 1'b1;
            if ((send_w || send_r) && p_cnt != '1)       p_cnt <= p_cnt + 1'b1;
            q_cnt <= send_w || send_r || send_k ? '0 : q_cnt + 5'(!quiet);

            // guaranteed share: every pair owes port K a part, a pair of port K pays back a whole one;
            // nothing is saved up while port K does not ask, and use of idle slots costs little later
            if (send_k)                             bal <= bal_k < -$signed(BAL_W'(SPENT)) ? -$signed(BAL_W'(SPENT)) : bal_k;
            else if (!k_wait && k_short)            bal <= '0;
            else if ((send_w || send_r) && bal < $signed(BAL_W'(OWED))) bal <= bal + share;
            k_wait <= 1'b0;
            for (int i = 0; i < KS; i++) if (kj[i].v) k_wait <= 1'b1;
            r_act  <= 1'b0;
            for (int i = 0; i < RJ; i++) if (rj[i].v && rj[i].act) r_act <= 1'b1;

            w_time <= wr_mode || w_used == '0 ? '0 : w_time + 12'(w_time != '1);
            w_want <= w_used >= (WB_LG+1)'(cfg.w_hi) || w_stuck || order_wait || w_meets || w_time[11:4] >= cfg.w_age || quiet;
            w_open <= w_early || w_want || wr_mode;
            // this holds port K back, so it ends when nothing moves and is not set without a write
            w_behind <= w_left && w_used != '0 && !quiet;
            w_meets <= 1'b0;
            for (int i = 0; i < WJ; i++) if (yield_v && wj[i].v && wj[i].act && wj[i].pb == yield_pb) w_meets <= 1'b1;
        end

    // ------------------------------------------------------------------ generator output, then the distance to the pair before
    pair_t              e, h;
    logic               e_v, pv_wr;
    logic [1:0]         pv_sid;
    logic [6:0]         e_gap;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) e_v <= 1'b0;
        else        e_v <= send_w || send_r || send_k || end_r;
    always_ff @(posedge clk)
        if (g == G_W) begin
            e <= '{wr: 1'b1, k: 1'b0, fin: w_fin, ap: w_fin && !wc_l0[w_sel] && !wc_f1[w_sel], m: {!(w_fin && wc_l0[w_sel]), !wc_f1[w_sel]},
                   pb: wc_pb[w_sel], col: wc_col[w_sel], aux: AUX_W'(wc_ra[w_sel]), idx: 4'(wc_i[w_sel])};
        end else if (g == G_K) begin
            e <= '{wr: 1'b0, k: 1'b1, fin: ks_end && b_cnt[2:0] == '1, ap: ks_end && b_cnt[2:0] == '1, m: 2'b11,
                   pb: ks_pb, col: {ks_b, b_cnt[2:0]}, aux: AUX_W'(ks_tag), idx: 4'(ks_i)};
        end else begin
            e <= '{wr: 1'b0, k: 1'b0, fin: end_r, ap: r_last && !rs_l0 && !rs_f1, m: g == G_R ? {!(r_last && rs_l0), !rs_f1} : 2'b00,
                   pb: rs_pb, col: rs_col[COL_W-1:0], aux: '0, idx: 4'(r_ptr)};
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {pv_wr, pv_sid} <= '0;      // the first pair has a distance as well, and with it the whole queue
        else if (e_v && e.m != '0) begin
            pv_wr  <= e.wr;
            pv_sid <= e.pb[BA_W +: 2];
        end
    always_comb begin
        logic same;
        same = pv_sid == e.pb[BA_W +: 2];
        case ({pv_wr, e.wr})
            2'b00:   e_gap = same ? cfg.g_rr : cfg.g_rx;
            2'b11:   e_gap = same ? cfg.g_ww : cfg.g_wx;
            2'b01:   e_gap = cfg.g_rw;
            default: e_gap = cfg.g_wr;
        endcase
    end

    // ------------------------------------------------------------------ issue queue, oldest entry in place 0
    pair_t [QD-1:0]         q;
    logic  [QD-1:0][6:0]    q_gap;
    logic  [2:0]            q_n;
    logic                   go, h_null, fits, room, room_r, room_k;
    logic signed [7:0]      need;                       // device clocks from the start of this cycle
    logic [6:0]             since;                      // device clocks since the last pair
    logic [1:0]             ph;
    logic [2:0]             q_at;
    logic [RB_LG+1:0]       occ_r, occ_k, nx_r, nx_k;   // words in a return buffer or on their way, as if they came at once
    assign q_ok   = q_n + 3'(e_v) < 3'(QD);
    assign h      = q[0];
    assign h_null = h.m == '0;
    assign need   = $signed({1'b0, q_gap[0]}) - $signed({1'b0, since});
    assign fits   = need < $signed({5'd0, nck});
    assign ph     = need < 0 ? 2'd0 : need[1:0];
    assign room   = h.wr || (h.k ? room_k : room_r);
    assign go     = q_n != '0 && (h_null || (fits && room));
    assign q_at   = q_n - 3'(go);
    assign nx_r   = occ_r - (RB_LG+2)'(occ_r != '0) + (go && !h.wr && !h.k ? (RB_LG+2)'(h.m[0]) + (RB_LG+2)'(h.m[1]) : '0);
    assign nx_k   = occ_k - (RB_LG+2)'(occ_k != '0) + (go && !h.wr && h.k ? (RB_LG+2)'(h.m[0]) + (RB_LG+2)'(h.m[1]) : '0);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            q_n      <= '0;
            since    <= '1;
            occ_r    <= '0;
            occ_k    <= '0;
            room_r   <= 1'b0;
            room_k   <= 1'b0;
            ph_col_v <= 1'b0;
            wb_re    <= 1'b0;
            rt_v     <= 1'b0;
            w_done   <= 1'b0;
            r_done   <= 1'b0;
            close_v  <= 1'b0;
            ev_empty <= 1'b0;
            ev_full  <= 1'b0;
        end else begin
            q_n      <= q_at + 3'(e_v);
            if (go && !h_null)              since <= 7'(nck) - 7'(ph);
            else if (since < 7'd120)        since <= since + 7'(nck);
            occ_r    <= nx_r;
            occ_k    <= nx_k;
            room_r   <= nx_r <= (RB_LG+2)'(ROOM);
            room_k   <= nx_k <= (RB_LG+2)'(ROOM);
            ph_col_v <= go && !h_null;
            wb_re    <= go && !h_null && h.wr;
            rt_v     <= go && !h_null && !h.wr;
            w_done   <= go && h.fin && h.wr;
            r_done   <= go && h.fin && !h.wr && !h.k;
            close_v  <= go && h.fin;
            ev_empty <= q_n == '0;
            ev_full  <= q_n != '0 && fits && !room;
        end
    always_ff @(posedge clk) begin
        if (go) begin
            q     <= {q[QD-1], q[QD-1:1]};
            q_gap <= {q_gap[QD-1], q_gap[QD-1:1]};
        end
        if (e_v) begin
            q[q_at[1:0]]     <= e;
            q_gap[q_at[1:0]] <= e_gap;
        end
        ph_col_p   <= ph;
        ph_col_wr  <= h.wr;
        ph_col_ap  <= h.ap;
        ph_col_pb  <= h.pb;
        ph_col_col <= h.col;
        ph_col_m   <= h.m;
        wb_raddr   <= h.aux[WB_LG-1:0];
        rt_k       <= h.k;
        rt_m       <= h.m;
        rt_last    <= h.k && h.col[2:0] == '1;
        rt_tag     <= h.aux[TAG_W-1:0];
        w_done_idx <= h.idx[WJ_LG-1:0];
        r_done_idx <= h.idx[RJ_LG-1:0];
        close_pb   <= h.pb;
        close_wr   <= h.wr;
        close_ap   <= h.ap;
    end

`ifndef SYNTHESIS
    // verilator lint_off SYNCASYNCNET
    a_queue: assert property (@(posedge clk) disable iff (!rst_n) int'(q_n) <= QD);
    a_wlen:  assert property (@(posedge clk) disable iff (!rst_n) cfg.w_len != '0);
    a_wload: assert property (@(posedge clk) disable iff (!rst_n) w_load |-> wl.v && wl.act && wl.sealed);
    a_kslot: assert property (@(posedge clk) disable iff (!rst_n) send_k && b_cnt[2:0] < 3'd4 |-> kj[ks_i].v && kj[ks_i].act);
    // verilator lint_on SYNCASYNCNET
`endif
endmodule
`default_nettype wire
