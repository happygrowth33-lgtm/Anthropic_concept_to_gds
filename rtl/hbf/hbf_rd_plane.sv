// hbf_rd_plane: what the base die knows about one plane, which is above all what is in its
// two page buffers (NCBB = 2).
//
//   question of a port -> the page is there or on its way: one command more for it
//                      -> it is not: the older of the two pages makes room, once every beat
//                         asked of it so far has gone out; until then the port has to ask again
//
//   life of a buffer:   FULL -> CHK -> CHKG -> NEED -> SENS -> XFER -> FULL
//                               look up the    wait    sensed   on its way from
//                               block          for the or in a  the I/O latch
//                                              plane   latch    to the buffer
//                               the page waits for the rest of a write -> COPY -> FULL: the pieces that have
//                               arrived come from the write path (5.4.3)
//
// FULL with v = 0 is an empty buffer. Rules of 5.3.1 kept here: pages of one plane are
// sensed in the order in which they were asked for (rule 6), a page stays until a third
// one needs its place, and the older one goes first (rule 7), a hit is served at once
// (rule 8). A page that a third one waits for takes no new commands, so the wait ends.
//
// A question takes two cycles: its row is compared with both pages in the first one; in the
// second one it is answered and acted on, so that the next question finds the new state. If
// the question right before got a buffer, its row stands in for the comparison. The counters
// follow a cycle later still, the events on their way to them (more_q) are looked at, too.
`default_nettype none
module hbf_rd_plane
    import hbf_pkg::*;
#(
    parameter int ROW_W  = 16,
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together
    parameter int CNT_W  = 8,                   // commands per page, more have to wait
    parameter bit NP_Q   = 1                    // np_idle, np_data, wr_busy through a register here; 0: they come out of registers
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_retry_host,
    input  wire  [2:0]          cfg_max_lvl,
    input  wire                 cfg_gather,     // regular reads wait for go_all
    input  wire                 go_all,

    // question or invalidation for a row, first cycle
    input  wire  [ROW_W-1:0]    n_row,
    input  wire                 n_blk,          // invalidation of the whole block of n_row
    input  wire  [2:0]          n_stage,
    // second cycle; the answer does not depend on q_ask and q_queued
    input  wire                 q_ask,
    input  wire                 q_inv,
    input  wire                 q_twin,         // the same row (or block) as in the cycle before
    input  wire  [ROW_W-1:0]    q_row,
    input  wire  [2:0]          q_stage,
    input  wire                 q_batch,
    input  wire                 q_queued,       // another port has been waiting longer for a place in here
    output logic                a_hit,          // the page is there or on its way,
    output logic                a_yes,          // and can take one command more
    output logic                a_room,         // it is not, but there is a place for it
    output logic                a_e,            // which buffer

    input  wire  [1:0]          done,           // a command has read its last beat of this buffer

    // the plane itself
    input  wire                 np_idle,        // array idle, sense latch empty
    input  wire                 np_data,        // a sensed page in the I/O latch
    input  wire                 wr_busy,        // belongs to the write path
    output logic                rd_pend,        // reads want something from the array
    output logic                rd_lat,         // reads use the array or a latch

    // wanted: look-up of the block, sense, way out of the latch; which buffer, and "granted"
    output logic                ck_rq, sn_rq, xf_rq,
    output logic                ck_e,  sn_e,  xf_e,
    input  wire                 ck_ld, sn_ld, xf_ld,
    // result of the look-up
    input  wire                 kr_valid,
    input  wire                 kr_e,
    input  wire                 kr_retired,
    input  wire                 kr_over,
    input  wire                 kr_blank,       // the block holds nothing
    input  wire                 kr_pend,        // a write of the page is not finished,
    input  wire                 kr_part,        // and its pieces are on their way to the buffer
    // the page is being written into its buffer
    input  wire                 fe_valid,
    input  wire                 fe_e,
    input  wire                 fe_last,        // with the last pair of beats
    input  wire                 fe_bad,         // something uncorrectable so far
    input  wire                 dd_valid,       // the block has been given up because of this page
    input  wire                 dd_e,

    output logic [1:0]              full,       // the whole page is there, or none is wanted
    output logic                    held_any,
    output logic [1:0][ROW_W-1:0]   row,
    output logic [1:0][2:0]         lvl,        // retry stage
    output logic [1:0]              over,       // read count above the threshold; with err = 2: some pieces are there
    output logic [1:0][1:0]         err,        // not from the array: 1 retired block, 2 unfinished write, 3 blank block
    output logic [1:0]              bad,        // some word of it is uncorrectable
    output logic [1:0]              dead        // the block was given up because of this page
);
    typedef enum logic [2:0] {S_FULL, S_CHK, S_CHKG, S_NEED, S_SENS, S_XFER, S_COPY} st_t;

    st_t  [1:0]             st;
    logic [1:0]             v;                  // takes new commands for its page
    logic [1:0]             held;               // regular read, waits for others (5.3.2)
    logic [1:0][CNT_W-1:0]  cnt;                // commands with beats to come, as of the last cycle
    logic [1:0]             more, more_q, done_q;
    logic                   newest;             // which of the two was asked for last,
    logic                   sent;               // and which was sensed last

    // ------------------------------------------------------------ questions
    logic [1:0] eq, later, mine;                // from the first cycle; mine: given to the question before
    logic [1:0] same, again, hit, gone, free, many;
    logic       e_old, fresh;
    always_ff @(posedge clk)
        for (int i = 0; i < 2; i++) begin
            eq[i]    <= row[i][ROW_W-1:BLK_LG] == n_row[ROW_W-1:BLK_LG] && (row[i][BLK_LG-1:0] == n_row[BLK_LG-1:0] || n_blk);
            later[i] <= n_stage > lvl[i];
            mine[i]  <= fresh && e_old == 1'(i);
        end
    always_comb
        for (int i = 0; i < 2; i++) begin
            same[i]  = v[i] && (mine[i] ? q_twin : eq[i]);
            // read retry by the host: what is in the buffer is of no use any more
            // (bad comes long after the last change of lvl)
            again[i] = same[i] && bad[i] && later[i];
            hit[i]   = same[i] && !again[i];
            gone[i]  = !v[i] || again[i];
            free[i]  = st[i] == S_FULL && cnt[i] == '0 && !more_q[i];
            many[i]  = &cnt[i][CNT_W-1:1];      // room for one that is not counted yet
        end
    // a buffer without a useful page goes first, then the one with the older page
    assign e_old = gone[newest] && !gone[!newest] ? newest : !newest;
    assign a_hit  = |hit;
    assign a_e    = a_hit ? hit[1] : e_old;
    assign a_yes  = |(hit & ~many);
    assign a_room = !a_hit && free[e_old];
    assign fresh  = q_ask && a_room && !q_queued;
    always_comb for (int i = 0; i < 2; i++) more[i] = (q_ask && hit[i] && !many[i]) || (fresh && e_old == 1'(i));

    // ------------------------------------------------------------ what comes next
    logic idle_q, data_q, wrb_q;
    logic s_guard;                              // sense given, plane not seen busy yet
    logic x_guard;                              // page taken out, latch not seen empty yet
    logic o;
    assign o = !newest;
    always_comb begin
        // the older page first; the I/O latch holds the page that was sensed first
        ck_e  = st[o] == S_CHK  ? o : newest;
        ck_rq = st[0] == S_CHK  || st[1] == S_CHK;
        sn_e  = st[o] == S_NEED ? o : newest;
        sn_rq = ((st[o] == S_NEED && !held[o]) ||
                 (st[newest] == S_NEED && !held[newest] && !(st[o] inside {S_CHK, S_CHKG, S_NEED})))
              && idle_q && !s_guard && !wrb_q;
        xf_e  = st[!sent] == S_SENS ? !sent : sent;
        xf_rq = (st[0] == S_SENS || st[1] == S_SENS) && data_q && !x_guard;
    end
    if (NP_Q) begin : np_q
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {idle_q, data_q, wrb_q} <= '0;
            else        {idle_q, data_q, wrb_q} <= {np_idle, np_data, wr_busy};
    end else begin : np_d
        assign {idle_q, data_q, wrb_q} = {np_idle, np_data, wr_busy};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s_guard <= 1'b0;
            x_guard <= 1'b0;
        end else begin
            s_guard <= sn_ld || (s_guard && idle_q);
            x_guard <= xf_ld || (x_guard && data_q);
        end

    // ------------------------------------------------------------ life of the buffers
    logic fe_again;                             // the base die repeats the sense at the next stage
    assign fe_again = fe_valid && fe_last && fe_bad && !cfg_retry_host && lvl[fe_e] < cfg_max_lvl;

    // Events of one cycle never meet in the same buffer, except for cnt: a page is only
    // replaced in state FULL, and in every other state one unit is in charge of it.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st     <= {2{S_FULL}};
            v      <= '0;
            held   <= '0;
            cnt    <= '0;
            more_q <= '0;
            done_q <= '0;
            newest <= 1'b0;
        end else begin
            more_q <= more;
            done_q <= done;
            if (go_all) held <= '0;
            if (ck_ld)  st[ck_e] <= S_CHKG;
            if (sn_ld)  st[sn_e] <= S_SENS;
            if (xf_ld)  st[xf_e] <= S_XFER;
            if (kr_valid) begin
                st[kr_e] <= kr_pend && kr_part ? S_COPY : kr_retired || kr_pend || kr_blank ? S_FULL : S_NEED;
                if (kr_retired || kr_pend || kr_blank) v[kr_e] <= 1'b0;         // answer who asked, then forget
            end
            if (fe_valid && fe_last) st[fe_e] <= fe_again ? S_NEED : S_FULL;

            for (int i = 0; i < 2; i++) begin
                if (q_inv && same[i])  v[i] <= 1'b0;
                if (q_ask && again[i]) v[i] <= 1'b0;
                // a block that has been given up: what comes later gets 0x1 from the look-up (table 12)
                if (dd_valid && row[i][ROW_W-1:BLK_LG] == row[dd_e][ROW_W-1:BLK_LG]) v[i] <= 1'b0;
                if (more_q[i] != done_q[i]) cnt[i] <= more_q[i] ? cnt[i] + 1'b1 : cnt[i] - 1'b1;
            end
            if (q_ask && !a_hit && !free[e_old]) v[e_old] <= 1'b0;
            if (fresh) begin
                st[e_old]   <= S_CHK;
                v[e_old]    <= 1'b1;
                held[e_old] <= cfg_gather && !q_batch;
                newest      <= e_old;
            end
        end

    always_ff @(posedge clk) begin
        if (fresh) begin
            row[e_old]  <= q_row;
            lvl[e_old]  <= q_stage;
            bad[e_old]  <= 1'b0;
            dead[e_old] <= 1'b0;
        end
        if (sn_ld) sent <= sn_e;
        if (kr_valid) begin
            over[kr_e] <= kr_pend ? kr_part : kr_over;
            err[kr_e]  <= kr_retired ? 2'd1 : kr_pend ? 2'd2 : kr_blank ? 2'd3 : 2'd0;
        end
        if (fe_valid && fe_last && fe_bad && !fe_again) bad[fe_e] <= 1'b1;
        if (fe_again) lvl[fe_e] <= lvl[fe_e] + 1'b1;
        if (dd_valid) dead[dd_e] <= 1'b1;
    end

    assign held_any = |held;
    assign rd_pend  = st[0] != S_FULL || st[1] != S_FULL;
    assign rd_lat   = st[0] inside {S_SENS, S_XFER} || st[1] inside {S_SENS, S_XFER};
    always_comb for (int i = 0; i < 2; i++) full[i] = st[i] == S_FULL;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one:   assert property (@(posedge clk) disable iff (!rst_n) q_ask |-> same != 2'b11)
        else $error("a page in both buffers");
    a_fresh: assert property (@(posedge clk) disable iff (!rst_n) fresh |-> st[e_old] == S_FULL && cnt[e_old] == '0)
        else $error("a page was replaced that is still needed");
    a_chk:   assert property (@(posedge clk) disable iff (!rst_n) kr_valid |-> st[kr_e] == S_CHKG);
    a_fill:  assert property (@(posedge clk) disable iff (!rst_n) fe_valid |-> st[fe_e] inside {S_XFER, S_COPY});
    a_read:  assert property (@(posedge clk) disable iff (!rst_n)
                              |done |-> !(done[0] && cnt[0] == CNT_W'(done_q[0])) && !(done[1] && cnt[1] == CNT_W'(done_q[1])))
        else $error("a beat was read that nobody has asked for");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
