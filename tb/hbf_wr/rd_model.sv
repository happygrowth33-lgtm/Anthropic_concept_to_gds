// rd_model: what the write path sees of the read path, for the bench of hbf_wr_core.
//
// Reads of random pages, half of them pages that are being written: look-up (pw_*); if the page waits in the write path,
// take what comes on fw_*; if not, sense it, if the plane is not taken, and fetch it. Everything goes to the log. A sense can
// still begin 3 cycles after wr_busy has gone up, rd_lat shows it one cycle later: the latest that the contract allows.
//
// A page that was sensed stays in one of two buffers of its plane, as in hbf_rd_core, until inv_* takes it out or the place is
// needed. A read of such a page is served from there and asks nobody: it goes to the log with the time of its sense.
//
// Besides these, reads that wait for a plane like in a channel that is throttled: each has its turn after a number of
// cycles in which the plane was free (cfg_turn at most), and then uses it. If it waited already when the write path gave
// the plane back, it must have its turn before the plane is taken again, unless this takes more than 3 x 2**16 cycles.
`default_nettype none
module rd_model
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [47:0]                     now,
    input  int                              fd,
    input  wire  [9:0]                      cfg_pw_pm,      // cycles per 1000 with a look-up
    input  wire  [9:0]                      cfg_occ_pm,     // cycles per 1000 in which a plane is taken for nothing
    input  wire  [31:0]                     cfg_occ_len,    // for so many cycles at most
    input  wire  [9:0]                      cfg_fstall_pm,  // cycles per 1000 with fw_ready low
    input  wire                             look_go,        // look this page up now
    input  wire  [PAGE_W-1:0]               look_page,
    input  wire                             occ_go,         // take this plane for cfg_occ_len cycles
    input  wire  [PL_LG-1:0]                occ_plane,
    input  wire  [9:0]                      cfg_pend_pm,    // cycles per 1000 in which a read begins to wait for its turn
    input  wire  [31:0]                     cfg_turn,       // free cycles before it has its turn, at most
    input  wire                             pend_go,        // a read of this plane waits, for cfg_turn free cycles
    input  wire  [PL_LG-1:0]                pend_plane,
    input  wire  [3:0]                      aw_take,        // pages that are being written
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,

    output logic                            pw_valid,
    output logic [PAGE_W-1:0]               pw_page,
    output logic [PL_LG:0]                  pw_tag,
    input  wire                             pw_hit,
    input  wire                             pw_part,
    input  wire                             fw_valid,
    output logic                            fw_ready,
    input  wire  [PL_LG:0]                  fw_tag,
    input  wire  [4:0]                      fw_pair,
    input  wire  [1:0]                      fw_there,
    input  wire  [1:0][511:0]               fw_data,
    input  wire                             inv_valid,      // pages that leave the buffers
    input  wire  [PAGE_W-1:0]               inv_page,
    input  wire                             inv_block,
    input  wire  [(1<<PL_LG)-1:0]           wr_busy,
    output logic [(1<<PL_LG)-1:0]           rd_lat,
    output logic [(1<<PL_LG)-1:0]           rd_pend,

    output logic [1:0]                      rc_valid,
    input  wire  [1:0]                      rc_ready,
    output logic [1:0][2:0]                 rc_op,
    output logic [1:0][PL_LG-1:0]           rc_plane,
    output logic [1:0][PAGE_W-PL_LG-1:0]    rc_row,
    output logic [1:0][2:0]                 rc_lvl,
    output logic [1:0]                      rd_valid,
    output logic [1:0][PL_LG-1:0]           rd_plane,
    output logic [1:0][4:0]                 rd_beat,
    output logic [1:0]                      rd_free,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    // tables of blk_model: how many pages a block has, -1: do not read it
    output logic [LB_W+PL_LG-1:0]           nx_block,
    input  int                              nx_next,
    output logic                            idle
);
    localparam int NP = 1 << PL_LG;
    localparam int IN_W = PL_LG + BLK_LG + LB_W;
    localparam int LK = 4;                                  // cycles from a look-up to its answer; it looks one cycle after the pins
    typedef enum logic [2:0] {R_IDLE, R_CMD, R_WAIT, R_READ, R_FREE, R_OCC} st_t;    // R_FREE: until np_data has fallen
    st_t                st      [NP];
    int                 left    [NP];                       // R_OCC: cycles
    int                 turn    [NP];                       // a read waits: so many free cycles until it has its turn
    logic [NP-1:0]      early;                              // it waited when the plane was given back,
    logic [47:0]        back    [NP];                       // in this cycle
    logic [PAGE_W-1:0]  pg      [NP];
    int                 want    [2*NP];                     // pair that a page buffer waits for, -1: none
    logic [PAGE_W-1:0]  recent  [32];
    typedef struct packed {
        logic               ok;
        logic [PAGE_W-1:0]  page;
        logic [47:0]        t;                              // cycle of the look-up that led to the sense
    } held_t;
    held_t              held    [2*NP];                     // page buffers, 2 for each plane
    int                 n_rec;
    logic [NP-1:0]      b1, b2, b3;                         // wr_busy, 3 cycles old
    int                 cur     [2];                        // plane that is being fetched
    int                 beat    [2];
    typedef struct packed {
        logic [PAGE_W-1:0]  page;
        logic [4:0]         pair;
    } exp_t;
    exp_t               exq     [2][$];                     // what comes on nq_*
    typedef struct packed {
        logic               ok, keep;                       // keep: no inv_* has hit the page since
        logic [PAGE_W-1:0]  page;
        logic [PL_LG:0]     tag;
    } ask_t;
    ask_t               qs      [LK];                       // look-ups on their way, the answer of the last one comes now
    logic               q1;
    logic [PAGE_W-1:0]  q1_page;
    logic [PL_LG:0]     q1_tag;
    assign q1      = qs[LK-1].ok;
    assign q1_page = qs[LK-1].page;
    assign q1_tag  = qs[LK-1].tag;
    function automatic logic asked(input logic [PL_LG:0] t);        // a look-up for this buffer has no answer yet
        for (int i = 0; i < LK - 1; i++) if (qs[i].ok && qs[i].tag == t) return 1'b1;
        return pw_valid && pw_tag == t;
    endfunction
    function automatic logic leaves(input logic [PAGE_W-1:0] x);    // inv_* means this page
        return inv_valid && (inv_block ? {x[PAGE_W-1:PL_LG+BLK_LG], x[PL_LG-1:0]} == {inv_page[PAGE_W-1:PL_LG+BLK_LG], inv_page[PL_LG-1:0]} : x == inv_page);
    endfunction

    function automatic int plane_of(input logic [PL_LG:0] t);       // {kr_b, group}, two buffers per plane
        return int'({t[PL_LG:3], t[1:0]});
    endfunction
    function automatic logic [PL_LG:0] tag_of(input int p, input logic s);
        logic [PL_LG-1:0] x = PL_LG'(p);
        return {x[PL_LG-1:2], s, x[1:0]};
    endfunction
    assign nx_block = {q1_page[PL_LG+BLK_LG +: LB_W], q1_page[PL_LG-1:0]};

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int p = 0; p < NP; p++) st[p] = R_IDLE;
            for (int t = 0; t < 2 * NP; t++) want[t] = -1;
            for (int c = 0; c < 2; c++) begin
                cur[c] = -1;
                exq[c].delete();
            end
            n_rec    = 0;
            for (int i = 0; i < LK; i++) qs[i] <= '0;
            pw_valid <= 1'b0;
            fw_ready <= 1'b0;
            rc_valid <= '0;
            rd_valid <= '0;
            rd_free  <= '0;
            rd_lat   <= '0;
            rd_pend  <= '0;
            early    = '0;
            for (int p = 0; p < NP; p++) turn[p] = 0;
            for (int i = 0; i < 2 * NP; i++) held[i] = '0;
            {b1, b2, b3} <= '1;
        end else begin
            {b1, b2, b3} <= {wr_busy, b1, b2};
            // ---- reads that wait for their turn
            if (pend_go) turn[pend_plane] = int'(cfg_turn);
            if (int'($urandom_range(999)) < int'(cfg_pend_pm)) begin
                automatic int p = int'($urandom_range(NP - 1));
                if (turn[p] == 0) turn[p] = int'($urandom_range(cfg_turn, 1));
            end
            for (int p = 0; p < NP; p++) begin
                if (turn[p] > int'(cfg_turn)) turn[p] = int'(cfg_turn) > 0 ? int'(cfg_turn) : 1;
                if (wr_busy[p] && !b1[p]) begin
                    a_turn: assert (!early[p] || now - back[p] > 48'(3 << 16))
                        else $error("plane %0d taken again after %0d cycles, a read waited for it all the time", p, now - back[p]);
                    early[p] = 1'b0;
                end
                if (!wr_busy[p] && b1[p]) begin
                    back[p]  = now;
                    early[p] = turn[p] > 0;
                end
                if (st[p] != R_IDLE) early[p] = 1'b0;       // another read has the plane: that was the turn of the reads
                if (turn[p] > 0 && st[p] == R_IDLE && !b3[p] && np_idle[p]) begin
                    turn[p]--;
                    if (turn[p] == 0) begin
                        st[p]   = R_OCC;
                        left[p] = int'($urandom_range(cfg_occ_len, 1));
                        $fwrite(fd, "R %0d %0d %0d\n", now, p, early[p] ? now - back[p] : 0);
                        early[p] = 1'b0;
                    end
                end
            end
            for (int p = 0; p < 4; p++) if (aw_take[p]) begin
                recent[n_rec % 32] = aw_addr[p][12 +: PAGE_W];
                n_rec++;
            end
            // ---- pages that leave the buffers, also if they are still on their way from the array
            for (int i = 0; i < 2 * NP; i++) if (leaves(held[i].page)) held[i].ok = 1'b0;
            // ---- the answer of a look-up
            if (q1) begin
                automatic int p = int'(q1_page[PL_LG-1:0]);
                automatic int n;
                $fwrite(fd, "K %0d %0d %0d %0d %0d\n", now - 48'(LK - 1), q1_page, q1_tag, pw_hit, pw_part);
                if (pw_hit && pw_part) want[q1_tag] = 0;
                else if (!pw_hit && st[p] == R_IDLE && !b3[p] && np_idle[p] && !rc_valid[p % 2] && 23'(q1_page >> IN_W) == '0
                         && int'(q1_page[PL_LG +: BLK_LG]) < nx_next) begin
                    st[p]            = R_CMD;
                    pg[p]            = q1_page;
                    rc_valid[p % 2] <= 1'b1;
                    rc_op[p % 2]    <= OP_SENSE;
                    rc_plane[p % 2] <= PL_LG'(p);
                    rc_row[p % 2]   <= q1_page[PAGE_W-1:PL_LG];
                    rc_lvl[p % 2]   <= '0;
                    $fwrite(fd, "s %0d %0d\n", now - 48'(LK - 1), q1_page);
                    n = 2 * p + int'($urandom_range(1));
                    for (int i = 2 * p; i < 2 * p + 2; i++) if (!held[i].ok || held[i].page == q1_page) n = i;     // a free place first
                    held[n] = '{ok: qs[LK-1].keep && !leaves(q1_page), page: q1_page, t: now - 48'(LK - 1)};
                end
            end
            qs[0] <= '{ok: pw_valid, keep: !leaves(pw_page), page: pw_page, tag: pw_tag};
            for (int i = 1; i < LK; i++) qs[i] <= '{ok: qs[i-1].ok, keep: qs[i-1].keep && !leaves(qs[i-1].page), page: qs[i-1].page, tag: qs[i-1].tag};
            // ---- a new look-up
            pw_valid <= 1'b0;
            if (look_go || int'($urandom_range(999)) < int'(cfg_pw_pm)) begin
                automatic logic [PAGE_W-1:0] x = PAGE_W'($urandom_range((1 << IN_W) - 1));
                automatic logic [PL_LG:0] t;
                automatic held_t h = held[$urandom_range(2 * NP - 1)];
                if (n_rec > 0 && $urandom_range(3) != 0) x = recent[$urandom_range(n_rec > 32 ? 31 : n_rec - 1)];
                else if (h.ok && $urandom_range(1) != 0) x = h.page;
                if (look_go) x = look_page;
                // served from a buffer; the question goes on all the same, as if the place had been given away just now
                for (int i = 0; i < 2 * NP; i++)
                    if (held[i].ok && held[i].page == x) $fwrite(fd, "h %0d %0d %0d\n", now, x, held[i].t);
                t = tag_of(int'(x[PL_LG-1:0]), 1'($urandom));
                if (look_go && want[t] >= 0) t[2] = !t[2];
                if (want[t] < 0 && !asked(t)) begin
                    pw_valid <= 1'b1;
                    pw_page  <= x;
                    pw_tag   <= t;
                end
            end
            // ---- data of a page that waits
            fw_ready <= int'($urandom_range(999)) >= int'(cfg_fstall_pm);
            if (fw_valid && fw_ready) begin
                $fwrite(fd, "F %0d %0d %0d %0d %0h %0h\n", now, fw_tag, fw_pair, fw_there, fw_there[1] ? fw_data[1] : '0,
                        fw_there[0] ? fw_data[0] : '0);
                assert (want[fw_tag] == int'(fw_pair)) else $error("rd_model: pair %0d for buffer %0d, not %0d", fw_pair, fw_tag, want[fw_tag]);
                want[fw_tag] = fw_pair == 5'd31 ? -1 : want[fw_tag] + 1;
            end
            // ---- planes that are taken for nothing
            if (occ_go) begin
                assert (st[occ_plane] == R_IDLE && !b3[occ_plane] && np_idle[occ_plane]) else $error("rd_model: plane %0d is not free", occ_plane);
                st[occ_plane]   = R_OCC;
                left[occ_plane] = int'(cfg_occ_len);
            end
            if (int'($urandom_range(999)) < int'(cfg_occ_pm)) begin
                automatic int p = int'($urandom_range(NP - 1));
                if (st[p] == R_IDLE && !b3[p] && np_idle[p]) begin
                    st[p]   = R_OCC;
                    left[p] = int'($urandom_range(cfg_occ_len, 1));
                end
            end
            // ---- the planes
            for (int c = 0; c < 2; c++) begin
                rd_valid[c] <= 1'b0;
                rd_free[c]  <= 1'b0;
                if (rc_valid[c] && rc_ready[c]) begin
                    rc_valid[c] <= 1'b0;
                    st[rc_plane[c]] = R_WAIT;
                end
                if (cur[c] < 0)
                    for (int p = c; p < NP; p += 2)
                        if (cur[c] < 0 && st[p] == R_WAIT && np_data[p]) begin
                            cur[c]  = p;
                            beat[c] = 0;
                            st[p]   = R_READ;
                        end
                if (cur[c] >= 0) begin
                    rd_valid[c] <= 1'b1;
                    rd_plane[c] <= PL_LG'(cur[c]);
                    rd_beat[c]  <= 5'(beat[c]);
                    rd_free[c]  <= beat[c] == 31;
                    exq[c].push_back('{page: pg[cur[c]], pair: 5'(beat[c])});
                    beat[c]++;
                    if (beat[c] == 32) begin
                        st[cur[c]] = R_FREE;
                        cur[c]     = -1;
                    end
                end
                if (nq_valid[c]) begin
                    automatic exp_t e = exq[c].pop_front();
                    if (e.pair[1:0] == 2'd0) $fwrite(fd, "S %0d %0d %0d %0h\n", now, e.page, e.pair, nq_data[c]);
                end
            end
            for (int p = 0; p < NP; p++) begin
                if (st[p] == R_OCC) begin
                    left[p]--;
                    if (left[p] <= 0) st[p] = R_IDLE;
                end
                if (st[p] == R_FREE && !rd_valid[p % 2] && !np_data[p]) st[p] = R_IDLE;
                rd_lat[p]  <= !(st[p] inside {R_IDLE, R_FREE});
                rd_pend[p] <= !(st[p] inside {R_IDLE, R_FREE}) || turn[p] > 0;
            end
        end
    always_comb begin
        idle = !pw_valid;
        for (int i = 0; i < LK; i++) if (qs[i].ok) idle = 1'b0;
        for (int p = 0; p < NP; p++) if ((st[p] != R_IDLE && st[p] != R_OCC) || turn[p] > 0) idle = 1'b0;
        for (int t = 0; t < 2 * NP; t++) if (want[t] >= 0) idle = 1'b0;
        for (int c = 0; c < 2; c++) if (exq[c].size() != 0) idle = 1'b0;
    end
endmodule
`default_nettype wire
