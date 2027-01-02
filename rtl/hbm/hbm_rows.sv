// hbm_rows: opens, closes and refreshes bank pairs.
//
// One row operation at a time. It works on both banks of a pair, one command after the other:
//   activate    t_rrd apart, the next operation after t_act (tRRD and tFAW are inside)
//   precharge   2 cycles apart; only for a job that ended without an auto-precharge
//   refresh     t_rref apart, the next operation after 2 x t_rref
// If port K wants words of one bank group only, just that bank is activated, and the next operation
// comes after t_one. Then tFAW has to be watched: no command goes out before the fourth activate or
// refresh in front of it is t_faw old. The state of a pair is kept once for both banks, as if the
// second command always came t_rrd after the first; so a single second bank waits t_rrd longer.
// Writes and reads of the ring are opened in their order, a write not before a write phase is near.
// In a write phase and shortly before, port R leaves the next PATH bank pairs of the write stream
// alone and holds fewer rows. Otherwise a fast write stream would catch up with the reads and follow
// them from row to row at their speed. Port R gives way for a limited time only; after that it stays
// free until its next row is out of the way, so no write stream can shut the reads out.
// Blocks of port K are opened oldest first among those whose bank pair is free, in turns with the
// ring, and not in the bank pairs that the ring reaches next, because a row that waits there would
// stop it. Up to K_AHEAD blocks wait in open rows while port K is served; otherwise one row is
// ready for a gap, well away from the ring. If the last write phase left writes behind and port R
// has work too, port K opens none: its row would wait until the writes stand before it. Like port
// R it stays out of the next PATH bank pairs of the write stream while a write phase is near. While
// port K is behind its guaranteed share its rows go first, in any bank pair, and twice as many. If
// the ring or a late refresh meets a row of port K, that row is reported and served first.
// A request for single words takes little of the data time but as many activates as a block, so more
// of them wait in open rows: a block counts 3, single words 1 for each bank. They could fill all the
// time for activates and still be behind their share. That is why their rows always take turns with
// the ring, and never go into the bank pair that the ring is waiting for.
//
// Refresh: one bank pair is due every t_refi cycles, each once per round. An idle pair is taken
// that no block and no stream needs soon, so the refresh hides behind the other banks. When
// ref_max refreshes are late they go first, if need be after locking a pair that is always busy
// (N_SID x 8 of them are one refresh interval of all banks, eight intervals may be postponed).
// Should URGENT be due after all, no row is opened until the open ones are done: whatever the
// settings and the traffic, no bank waits longer than the nine refresh intervals allowed.
`default_nettype none
module hbm_rows
    import hbm_pkg::*;
#(
    parameter int N_SID   = 3,
    parameter int WJ_LG   = 3,
    parameter int RJ_LG   = 3,
    parameter int KS      = 20,
    parameter int R_AHEAD = 3,                  // rows port R may hold open,
    parameter int R_FEW   = 2,                  // in write phases and shortly before
    parameter int K_AHEAD = 4,                  // blocks that may wait in open rows of port K
    localparam int WJ     = 1 << WJ_LG,
    localparam int RJ     = 1 << RJ_LG,
    localparam int NP     = N_SID << BA_W       // bank pairs
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire hbm_cfg_t           cfg,

    input  wire job_t  [WJ-1:0]     wj,
    input  wire job_t  [RJ-1:0]     rj,
    input  wire kjob_t [KS-1:0]     kj,
    input  wire [KS-1:0][KS-1:0]    kj_after,
    input  wire                     w_open,         // a write phase is near or running
    input  wire                     w_behind,       // the last one left writes behind
    input  wire                     r_done,
    input  wire                     k_run,          // port K is being served
    input  wire                     k_late,         // it is behind its guaranteed share
    output logic                    w_waits,        // a write row is wanted now
    output logic                    claim,          // a job got its bank pair
    output src_e                    claim_src,
    output logic [KI_W-1:0]         claim_idx,

    output logic                    yield_v,        // somebody waits for this open bank pair
    output logic [PB_W-1:0]         yield_pb,
    output logic [NP-1:0]           row_ok,         // open, columns may come
    input  wire                     close_v,        // last column command of a job
    input  wire [PB_W-1:0]          close_pb,
    input  wire                     close_wr,
    input  wire                     close_ap,       // it carried an auto-precharge

    output logic                    ph_row_v,
    output row_op_e                 ph_row_op,
    output logic                    ph_row_lane,    // bank group
    output logic [PB_W-1:0]         ph_row_pb,
    output logic [ROW_W-1:0]        ph_row_row,

    output logic                    ev_act,
    output logic                    ev_pre,
    output logic                    ev_ref,
    output logic                    ev_late
);
    // From a timer that has run out to the command it allows take at least LEAD more cycles.
    // From an operation to flags that know about it take SETTLE cycles, no operation comes sooner.
    localparam int LEAD   = 4;
    localparam int SETTLE = 5;                      // 4 if only bank_ok and the jobs matter, see there
    localparam int URGENT = 72;                     // due refreshes
    // Rows of a stream that are kept free ahead of it: by port K while it is served, by refreshes
    // that are not late, by port K while it only waits for a gap; and by both read ports ahead of the
    // write stream while a write phase is near or running, by port R for 2**HELD_W cycles at most
    localparam int NEAR = 3, SOON = 4, FAR = 6, PATH = 4;
    localparam int HELD_W = 10;

    typedef enum logic [1:0] {B_IDLE, B_OPEN, B_CLOSE, B_PRE} bank_e;
    bank_e [NP-1:0]         st;
    logic  [NP-1:0][8:0]    tmr;                    // to idle, or to the precharge
    logic  [NP-1:0][6:0]    trc;                    // since the activate
    logic  [NP-1:0][5:0]    rcd;
    logic  [NP-1:0]         idle, bank_ok, pre_rq;
    logic  [NP-1:0][1:0]    ok_for;                 // cycles since bank_ok came, up to 3; t_rrd is not larger

    // settings minus the cycles that pass anyway; constant while traffic runs
    logic [6:0] l_rc, l_rda, l_wra;
    logic [5:0] l_rcdr, l_rcdw, l_rp;
    logic [8:0] l_rfc, l_round;
    logic [5:0] n_act, n_ref, n_one, n_two, l_faw, l_faw_a, l_faw_r;
    always_ff @(posedge clk) begin
        l_rc    <= cfg.t_rc - 7'(LEAD);
        l_rda   <= cfg.t_rda - 7'(LEAD);
        l_wra   <= cfg.t_wra - 7'(LEAD);
        l_rcdr  <= cfg.t_rcdr - 6'(LEAD);
        l_rcdw  <= cfg.t_rcdw - 6'(LEAD);
        l_rp    <= cfg.t_rp - 6'(LEAD);
        l_rfc   <= cfg.t_rfc - 9'(LEAD);
        l_round <= cfg.t_rfc + 9'(cfg.t_rref);
        n_act   <= 6'(cfg.t_act) - 1'b1;
        n_ref   <= {cfg.t_rref, 1'b0} - 1'b1;
        n_one   <= 6'(cfg.t_one) - 1'b1;
        n_two   <= 6'(cfg.t_rrd) + 6'(cfg.t_one) - 1'b1;
        l_faw   <= cfg.t_faw - 6'd2;
        l_faw_a <= cfg.t_faw - 6'd2 + 6'(cfg.t_rrd);
        l_faw_r <= cfg.t_faw - 6'd2 + 6'(cfg.t_rref);
    end

    // ------------------------------------------------------------------ operation in work
    logic               pick_v, op_v, op_wr;
    row_op_e            pick, op;
    logic [PB_W-1:0]    pick_pb, op_pb;
    logic [ROW_W-1:0]   pick_row, op_row;
    logic [5:0]         op_cnt;                     // cycles to the next decision
    logic [4:0]         gap_cnt;                    // cycles to the command for the second bank
    logic [1:0]         pick_m, op_m;               // banks of the pair

    // the last four activates and refreshes of banks, the latest in place 0: cycles until they are t_faw old
    logic [3:0][5:0]    faw, faw_n;
    logic               faw_one, faw_act, faw_ref;  // time for the activate of one bank, of a pair, for a refresh
    always_comb for (int i = 0; i < 4; i++) faw_n[i] = faw[i] - 6'(faw[i] != '0);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            faw     <= '0;
            faw_one <= 1'b0;
            faw_act <= 1'b0;
            faw_ref <= 1'b0;
        end else begin
            if (!op_v || op == ROW_PRE) faw <= faw_n;
            else if (op_m != 2'b11)     faw <= {faw_n[2:0], l_faw};
            else                        faw <= {faw_n[1:0], l_faw, op == ROW_REF ? l_faw_r : l_faw_a};
            faw_one <= faw[3] <= 6'd1;
            faw_act <= faw[3] <= 6'd1 && faw[2] <= 6'(cfg.t_rrd) + 1'b1;
            faw_ref <= faw[3] <= 6'd1 && faw[2] <= 6'(cfg.t_rref) + 1'b1;
        end

    // ------------------------------------------------------------------ bank pairs
    always_comb
        for (int p = 0; p < NP; p++)
            idle[p] = (st[p] == B_IDLE || (st[p] == B_CLOSE && tmr[p] == '0)) && trc[p] == '0;

    logic               lock_v;                     // pair kept free for a late refresh
    logic [PB_W-1:0]    lock_pb;
    logic               late, urgent;               // so many refreshes are due that they go first, or stop everything
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int p = 0; p < NP; p++) st[p] <= B_IDLE;
            tmr     <= '0;
            trc     <= '0;
            rcd     <= '0;
            bank_ok <= '0;
            ok_for  <= '0;
            row_ok  <= '0;
            pre_rq  <= '0;
        end else
            for (int p = 0; p < NP; p++) begin
                // the operation of this cycle is not in st yet; looking at it saves port K a cycle
                bank_ok[p] <= idle[p] && !(lock_v && lock_pb == PB_W'(p)) && !(op_v && op_pb == PB_W'(p));
                ok_for[p]  <= !bank_ok[p] ? 2'd0 : ok_for[p] + 2'(ok_for[p] != 2'd3);
                row_ok[p]  <= st[p] == B_OPEN && rcd[p] == '0;
                pre_rq[p]  <= st[p] == B_PRE && tmr[p] == '0 && trc[p] == '0;
                if (tmr[p] != '0) tmr[p] <= tmr[p] - 1'b1;
                if (trc[p] != '0) trc[p] <= trc[p] - 1'b1;
                if (rcd[p] != '0) rcd[p] <= rcd[p] - 1'b1;
                if (st[p] == B_CLOSE && tmr[p] == '0) st[p] <= B_IDLE;
                if (close_v && close_pb == PB_W'(p)) begin
                    st[p]  <= close_ap ? B_CLOSE : B_PRE;
                    tmr[p] <= 9'(close_wr ? l_wra : l_rda);
                end
                if (op_v && op_pb == PB_W'(p))
                    case (op)
                        ROW_ACT: begin
                            st[p]  <= B_OPEN;
                            trc[p] <= l_rc;
                            rcd[p] <= op_wr ? l_rcdw : l_rcdr;
                        end
                        ROW_PRE: begin
                            st[p]  <= B_CLOSE;
                            tmr[p] <= 9'(l_rp);
                        end
                        default: begin
                            st[p]  <= B_CLOSE;
                            tmr[p] <= l_rfc;
                        end
                    endcase
            end

    // ------------------------------------------------------------------ who could open a row
    job_t               wq, rq;                     // next jobs of the two streams
    logic [WJ_LG-1:0]   w_ptr;
    logic [RJ_LG-1:0]   r_ptr;
    logic [2:0]         r_open;
    logic [6:0]         k_open;                     // what waits in open rows of port K: 3 for a block, 1 for each bank with single words
    logic               wq_v, rq_v, wc_v, rc_v, kc_v, pc_v, last_k;
    logic               kc_whole, k_old_whole;
    logic [1:0]         kc_m, k_old_m;
    logic [PB_W-1:0]    wc_pb, rc_pb, kc_pb, pc_pb;
    logic [ROW_W-1:0]   wc_row, rc_row, kc_row;
    logic [KS-1:0]      k_ok;
    logic [KI_W-1:0]    kc_idx, k_old;
    logic [6:0]         k_act;
    logic [NP-1:0]      k_pair, ring_pb;            // bank pairs for port K; the ones that the ring waits for
    logic [NP-1:0]      near, far, w_path;          // the ring, the write stream opens these next
    logic [PB_W-1:0]    k_old_pb, pre_pb;
    logic [ROW_W-1:0]   k_old_row;
    logic               r_meets, w_meets;           // next row of the ring is in an open bank pair
    logic               r_next, r_way, r_yields;    // port R could open a row; it is in the way of the writes; it waits for them
    logic [HELD_W:0]    r_held;                     // for so many cycles; the top bit ends it
    assign w_waits  = wq_v && wq.rdy && wq.sealed && !wq.act && w_open;
    assign r_next   = rq_v && rq.rdy && !rq.act && int'(r_open) < (w_open ? R_FEW : R_AHEAD);
    assign r_way    = (w_waits && wq.pb == rq.pb) || (w_open && w_path[rq.pb]);
    assign r_yields = r_way && !r_held[HELD_W];
    assign r_meets  = r_next && st[rq.pb] == B_OPEN;
    assign w_meets  = w_waits && st[wq.pb] == B_OPEN;
    always_comb begin
        k_old       = '0;
        k_old_pb    = '0;
        k_old_row   = '0;
        k_old_m     = '0;
        k_old_whole = 1'b0;
        for (int i = 0; i < KS; i++)
            if (k_ok[i] && (k_ok & kj_after[i]) == '0) begin
                k_old       |= KI_W'(i);
                k_old_pb    |= kj[i].pb;
                k_old_row   |= kj[i].row;
                k_old_m     |= kj[i].m;
                k_old_whole |= kj[i].whole;
            end
        k_act = '0;
        for (int i = 0; i < KS; i++)
            for (int b = 0; b < 1 << BLK_W; b++)
                k_act += kj[i].act && kj[i].blk[b] ? 7'd1 + 7'(kj[i].m == 2'b11) + 7'(kj[i].whole) : 7'd0;
        for (int p = 0; p < NP; p++) begin
            k_pair[p]  = bank_ok[p] && (k_late || !(k_run ? near[p] : far[p]));
            ring_pb[p] = (r_next && rq.pb == PB_W'(p)) || (w_waits && wq.pb == PB_W'(p));
        end
        pre_pb = '0;
        for (int p = NP - 1; p >= 0; p--) if (pre_rq[p]) pre_pb = PB_W'(p);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {wq_v, rq_v, wc_v, rc_v, kc_v, pc_v, last_k, yield_v} <= '0;
            k_ok   <= '0;
            w_ptr  <= '0;
            r_ptr  <= '0;
            r_open <= '0;
            r_held <= '0;
            k_open <= '0;
        end else begin
            wq_v   <= wj[w_ptr].v;
            rq_v   <= rj[r_ptr].v;
            wc_v   <= w_waits && bank_ok[wq.pb] && !urgent;
            rc_v   <= r_next && bank_ok[rq.pb] && !urgent && !r_yields;
            if (!rq_v || (r_next && !r_way)) r_held <= '0;
            else if (r_next && r_yields)     r_held <= r_held + 1'b1;
            for (int i = 0; i < KS; i++)
                k_ok[i] <= kj[i].v && kj[i].rdy && !kj[i].act && k_pair[kj[i].pb] &&
                           (kj[i].whole || (!ring_pb[kj[i].pb] && (kj[i].m != 2'b10 || ok_for[kj[i].pb] == 2'd3)));
            kc_v   <= k_ok != '0 && int'(k_open) < 3 * (k_late ? 2 * K_AHEAD : w_behind && rq_v ? 0 : k_run ? K_AHEAD : 1) && !urgent;
            k_open <= k_act;
            pc_v   <= pre_rq != '0;
            yield_v <= lock_v || r_meets || w_meets;
            if (claim) last_k <= claim_src == SRC_K;
            w_ptr  <= w_ptr + WJ_LG'(claim && claim_src == SRC_W);
            r_ptr  <= r_ptr + RJ_LG'(claim && claim_src == SRC_R);
            r_open <= r_open + 3'(claim && claim_src == SRC_R) - 3'(r_done);
        end
    always_ff @(posedge clk) begin
        wq     <= wj[w_ptr];
        rq     <= rj[r_ptr];
        wc_pb  <= wq.pb;
        wc_row <= wq.row;
        rc_pb  <= rq.pb;
        rc_row <= rq.row;
        yield_pb <= lock_v ? lock_pb : r_meets ? rq.pb : wq.pb;
        kc_idx <= k_old;
        kc_pb  <= k_old_pb;
        kc_row <= k_old_row;
        kc_m   <= k_old_m;
        kc_whole <= k_old_whole;
        pc_pb  <= pre_pb;
    end

    // ------------------------------------------------------------------ refresh
    logic [8:0]         refi_cnt, round_cnt;
    logic [7:0]         debt;                       // refreshes that are due
    logic               rf_v, ref_go;
    logic [PB_W-1:0]    rf_pb;
    logic [NP-1:0]      done, m_free, m_idle, soon;
    assign ref_go = op_v && op == ROW_REF;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            refi_cnt  <= '0;
            round_cnt <= '0;
            debt      <= '0;
            late      <= 1'b0;
            urgent    <= 1'b0;
            done      <= '0;
            m_free    <= '0;
            m_idle    <= '0;
            rf_v      <= 1'b0;
            lock_v    <= 1'b0;
        end else begin
            refi_cnt <= refi_cnt == '0 ? cfg.t_refi - 1'b1 : refi_cnt - 1'b1;
            debt     <= debt + 8'(refi_cnt == '0) - 8'(ref_go);
            late     <= debt >= 8'(cfg.ref_max);
            urgent   <= debt >= 8'(URGENT);
            m_free   <= ~done & idle & ~soon;
            m_idle   <= ~done & idle;
            // a full set must be over before the next one starts
            if (ref_go && (done | (NP'(1) << op_pb)) == '1) begin
                done      <= '0;
                round_cnt <= l_round;
            end else begin
                if (ref_go) done[op_pb] <= 1'b1;
                if (round_cnt != '0) round_cnt <= round_cnt - 1'b1;
            end
            rf_v <= debt != '0 && round_cnt == '0 && (lock_v ? m_idle[lock_pb] : m_free != '0 || (late && m_idle != '0));
            if (ref_go) lock_v <= 1'b0;
            else if (late && round_cnt == '0 && m_idle == '0) lock_v <= 1'b1;
        end
    always_ff @(posedge clk) begin
        rf_pb <= lock_v ? lock_pb : first_of(m_free != '0 ? m_free : m_idle);
        if (!lock_v) lock_pb <= first_of(~done);
    end

    function automatic logic [PB_W-1:0] first_of(input logic [NP-1:0] m);
        first_of = '0;
        for (int p = NP - 1; p >= 0; p--) if (m[p]) first_of = PB_W'(p);
    endfunction

    // The rows that a running stream opens next, and those that port K is about to open.
    // Positions are kept one-hot in the order of addresses, so looking ahead is only wiring.
    logic [NP-1:0]  w_at, r_at;                     // bank pair opened last
    logic           w_run, r_run;
    function automatic int in_order(input int pb);
        return (pb >> BA_W) + N_SID * (pb % (1 << BA_W));
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {w_at, r_at} <= '0;             // a stream counts as running before it has opened its first row
        else for (int p = 0; p < NP; p++) begin
            if (claim && claim_src == SRC_W) w_at[in_order(p)] <= op_pb == PB_W'(p);
            if (claim && claim_src == SRC_R) r_at[in_order(p)] <= op_pb == PB_W'(p);
        end
    always_ff @(posedge clk) begin
        w_run <= 1'b0;
        r_run <= 1'b0;
        for (int i = 0; i < WJ; i++) if (wj[i].v) w_run <= 1'b1;
        for (int i = 0; i < RJ; i++) if (rj[i].v) r_run <= 1'b1;
        for (int p = 0; p < NP; p++) begin
            near[p]   <= 1'b0;
            soon[p]   <= 1'b0;
            far[p]    <= 1'b0;
            w_path[p] <= 1'b0;
            for (int i = 1; i <= FAR; i++)
                if ((w_run && w_at[(in_order(p) + NP - i) % NP]) || (r_run && r_at[(in_order(p) + NP - i) % NP])) begin
                    if (i <= NEAR) near[p] <= 1'b1;
                    if (i <= SOON) soon[p] <= 1'b1;
                    far[p] <= 1'b1;
                    if (i <= PATH && w_run && w_at[(in_order(p) + NP - i) % NP]) begin
                        w_path[p] <= 1'b1;
                        if (w_open) near[p] <= 1'b1;
                    end
                end
            for (int i = 0; i < KS; i++) if (k_run && kj[i].v && !kj[i].act && kj[i].pb == PB_W'(p)) soon[p] <= 1'b1;
        end
    end

    // ------------------------------------------------------------------ decision
    src_e       pick_src;
    logic [KI_W-1:0] pick_idx;
    logic       pick_go;                            // tFAW allows it; what was chosen waits for that
    logic [5:0] pick_n;                             // cycles to the next decision
    always_comb begin
        pick_v   = 1'b1;
        pick     = ROW_ACT;
        pick_go  = faw_act;
        pick_n   = n_act;
        pick_src = SRC_R;
        pick_idx = KI_W'(r_ptr);
        pick_pb  = rc_pb;
        pick_row = rc_row;
        pick_m   = 2'b11;
        if (pc_v) begin
            pick    = ROW_PRE;
            pick_pb = pc_pb;
        end else if (rf_v && late) begin
            pick    = ROW_REF;
            pick_pb = rf_pb;
        end else if (kc_v && ((k_late && kc_whole) || !last_k || !(rc_v || wc_v))) begin
            pick_src = SRC_K;
            pick_idx = kc_idx;
            pick_pb  = kc_pb;
            pick_row = kc_row;
            pick_m   = kc_m;
            if (kc_m != 2'b11) begin
                pick_go = faw_one;
                pick_n  = n_one;
            end else if (!kc_whole) pick_n = n_two;
        end else if (!rc_v) begin
            if (wc_v) begin
                pick_src = SRC_W;
                pick_idx = KI_W'(w_ptr);
                pick_pb  = wc_pb;
                pick_row = wc_row;
            end else begin
                pick    = ROW_REF;
                pick_pb = rf_pb;
                pick_v  = rf_v;
            end
        end
        case (pick)
            ROW_PRE: {pick_go, pick_n} = {1'b1, 6'(SETTLE - 1)};
            ROW_REF: {pick_go, pick_n} = {faw_ref, n_ref};
            default: ;
        endcase
        pick_v = pick_v && pick_go && op_cnt == '0;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            op_v     <= 1'b0;
            claim    <= 1'b0;
            op_cnt   <= '1;
            gap_cnt  <= '0;
            ph_row_v <= 1'b0;
        end else begin
            op_v  <= pick_v;
            claim <= pick_v && pick == ROW_ACT;
            if (pick_v)              op_cnt <= pick_n;
            else if (op_cnt != '0)   op_cnt <= op_cnt - 1'b1;
            if (op_v)                gap_cnt <= op_m != 2'b11 ? 5'd0 : op == ROW_ACT ? 5'(cfg.t_rrd) : op == ROW_REF ? cfg.t_rref : 5'd2;
            else if (gap_cnt != '0)  gap_cnt <= gap_cnt - 1'b1;
            ph_row_v <= op_v || gap_cnt == 5'd1;
        end
    always_ff @(posedge clk) begin
        if (pick_v) begin
            op        <= pick;
            op_wr     <= pick_src == SRC_W;
            op_m      <= pick_m;
            op_pb     <= pick_pb;
            op_row    <= pick_row;
            claim_src <= pick_src;
            claim_idx <= pick_idx;
        end
        ph_row_lane <= !op_v || op_m == 2'b10;
        ph_row_op   <= op;
        ph_row_pb   <= op_pb;
        ph_row_row  <= op_row;
    end

    assign ev_act  = op_v && op == ROW_ACT;
    assign ev_pre  = op_v && op == ROW_PRE;
    assign ev_ref  = ref_go;
    assign ev_late = ref_go && late;

`ifndef SYNTHESIS
    // verilator lint_off SYNCASYNCNET
    a_settle: assert property (@(posedge clk) disable iff (!rst_n) int'(cfg.t_act) >= SETTLE && cfg.t_act > 5'(cfg.t_rrd) + 1 && 2 * int'(cfg.t_rref) >= SETTLE);
    a_one:    assert property (@(posedge clk) disable iff (!rst_n) int'(cfg.t_one) >= SETTLE - 1 && cfg.t_rrd <= 4'd3 && 2 * int'(cfg.t_act) >= int'(cfg.t_faw));
    a_claim:  assert property (@(posedge clk) disable iff (!rst_n) claim && claim_src == SRC_K |-> kj[claim_idx].v && !kj[claim_idx].act && kj[claim_idx].pb == op_pb && kj[claim_idx].m == op_m);
    a_open:   assert property (@(posedge clk) disable iff (!rst_n) op_v && op != ROW_PRE |-> st[op_pb] == B_IDLE || st[op_pb] == B_CLOSE);
    a_close:  assert property (@(posedge clk) disable iff (!rst_n) close_v |-> st[close_pb] == B_OPEN);
    a_debt:   assert property (@(posedge clk) disable iff (!rst_n) debt < 8'd160);
    // verilator lint_on SYNCASYNCNET
`endif
endmodule
`default_nettype wire
