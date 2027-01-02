// hbm_front: requests become row jobs.
//
// Consecutive words of port R are gathered into jobs of one row (64 words, 16 KiB); requests of
// port K that lie in one row share a job. A job is the unit that opens a bank pair.
//
// A request of port K names a 4 KiB block and the words of it that are wanted. The words wait in a
// table with one place per tag, so a tag has one open request at a time. The job only knows in which
// bank groups its row has to be opened: even words lie in the first, odd words in the second. A
// request joins if it needs no other bank group than the job, and a different block.
//
// Order: a read job waits for every older write job of the same row, a write job for every older
// read job of port R. As soon as one job waits for another, the older one takes no more words,
// so what is read is exactly what was written before; a write counts as older than a read that
// is accepted in the same cycle. Port K sees all writes accepted before its request or in the
// same cycle.
//
// While writes cannot be taken, no read is taken either. Otherwise a client that has offered a write
// and then reads the same word could get the old contents, because the read passes the write that
// still waits at the port.
`default_nettype none
module hbm_front
    import hbm_pkg::*;
#(
    parameter int A_W   = 25,           // address of a word
    parameter int N_SID = 3,            // stack IDs
    parameter int DW    = 2048,
    parameter int WB_LG = 7,            // write buffer, word pairs, log2
    parameter int WJ_LG = 3,            // write jobs, log2
    parameter int RJ_LG = 3,            // read jobs of port R, log2
    parameter int KS    = 20,           // read jobs of port K, all of them with a row in one bank group;
    parameter int KU    = 40,           // a job counts 2, with rows in both 5, and all together no more than this
    parameter int KQ_LG = 5,            // requests of port K waiting for a job, log2
    parameter int TAG_W = 5,
    localparam int WJ   = 1 << WJ_LG,
    localparam int RJ   = 1 << RJ_LG,
    localparam int NB   = 1 << BLK_W
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [7:0]          cfg_idle,

    input  wire                 hw_valid,
    output logic                hw_ready,
    input  wire  [A_W-1:0]      hw_addr,
    input  wire  [DW-1:0]       hw_data,
    input  wire                 hr_valid,
    output logic                hr_ready,
    input  wire  [A_W-1:0]      hr_addr,
    input  wire                 kr_valid,
    output logic                kr_ready,
    input  wire  [A_W-5:0]      kr_addr,        // 4 KiB block: word address / 16
    input  wire  [TAG_W-1:0]    kr_tag,
    input  wire  [15:0]         kr_mask,        // words that are wanted, at least one

    // write buffer, write side: one word into the even or odd half of a pair
    output logic [1:0]          wb_we,
    output logic [WB_LG-1:0]    wb_waddr,
    output logic [DW-1:0]       wb_wdata,

    output job_t [WJ-1:0]                   wj,
    output logic [WJ-1:0][WB_LG-1:0]        wj_base,        // first word pair in the write buffer
    output job_t [RJ-1:0]                   rj,
    output kjob_t [KS-1:0]                  kj,
    output logic [KS-1:0][NB-1:0][TAG_W-1:0] kj_tag,
    output logic [KS-1:0][KS-1:0]           kj_after,       // [i][j]: job i came after job j, if both are there
    input  wire  [TAG_W-1:0]                km_tag,         // the words that this request wants
    output logic [15:0]                     km_mask,
    output logic [WB_LG:0]                  w_used,         // word pairs in the write buffer
    output logic                            order_wait,     // a read waits for a write
    output logic                            w_stuck,        // no more writes can be taken

    input  wire                 yield_v,        // the open row of this bank pair is in the way
    input  wire  [PB_W-1:0]     yield_pb,
    input  wire                 claim,          // a job got its bank pair
    input  src_e                claim_src,
    input  wire  [KI_W-1:0]     claim_idx,
    input  wire                 w_done,         // last word pair of a job sent
    input  wire  [WJ_LG-1:0]    w_done_idx,
    input  wire                 r_done,
    input  wire  [RJ_LG-1:0]    r_done_idx,
    input  wire                 k_take,         // port K starts to read a block
    input  wire                 k_close,        // closes the job, unless another block came in
    input  wire  [KI_W-1:0]     k_idx,          // the job of both
    input  wire  [BLK_W-1:0]    k_take_blk
);
    localparam int C_W = A_W - OFF_W;           // 16 KiB chunk
    typedef logic [C_W-1:0]   chunk_t;
    typedef logic [OFF_W-1:0] off_t;

    // ------------------------------------------------------------------ requests, registered
    logic           w0_v, r0_v;
    logic [A_W-1:0] w0_a, r0_a;
    logic [DW-1:0]  w0_d;
    logic [WJ_LG:0] wj_cnt;
    logic [RJ_LG:0] rj_cnt;
    logic           w_room;
    // three words can be on their way when the counters are looked at, each may open a job
    assign w_room = wj_cnt <= (WJ_LG+1)'(WJ - 3) && w_used <= (WB_LG+1)'((1 << WB_LG) - 3);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            w0_v     <= 1'b0;
            r0_v     <= 1'b0;
            hw_ready <= 1'b0;
            hr_ready <= 1'b0;
            w_stuck  <= 1'b0;
        end else begin
            w0_v     <= hw_valid && hw_ready;
            r0_v     <= hr_valid && hr_ready;
            hw_ready <= w_room;
            hr_ready <= w_room && rj_cnt <= (RJ_LG+1)'(RJ - 3);
            w_stuck  <= !hw_ready;
        end
    always_ff @(posedge clk) begin
        if (hw_valid && hw_ready) begin
            w0_a <= hw_addr;
            w0_d <= hw_data;
        end
        if (hr_valid && hr_ready) r0_a <= hr_addr;
    end

    // ------------------------------------------------------------------ job tables
    logic   [WJ-1:0]            wv, wact, wseal, wdec, wfin;
    logic   [RJ-1:0]            rv, ract, rseal, rdec;
    chunk_t [WJ-1:0]            wch;
    chunk_t [RJ-1:0]            rch;
    off_t   [WJ-1:0]            wfirst, wlast;
    off_t   [RJ-1:0]            rfirst, rlast;
    logic   [WJ-1:0][PB_W+ROW_W-1:0] wplace;
    logic   [RJ-1:0][PB_W+ROW_W-1:0] rplace;
    logic   [WJ-1:0][RJ-1:0]    wdep;           // read jobs a write job waits for
    logic   [RJ-1:0][WJ-1:0]    rdep;           // write jobs a read job waits for

    chunk_t             w_ch, r_ch;
    off_t               w_off, r_off;
    logic               w_open, r_open;         // the newest job still takes words; never beyond its row
    logic [A_W-1:0]     w_nxt, r_nxt;
    logic [WJ_LG-1:0]   w_tail, w_ni, w_rel;
    logic [RJ_LG-1:0]   r_tail, r_ni;
    logic               same, w_app, w_new, r_app, r_new, w_idle, r_idle;
    logic [WJ-1:0]      w_done_m, rw_hit, kw_hit;
    logic [RJ-1:0]      r_done_m, wr_hit;
    logic               k_alloc;
    logic [WJ-1:0]      k1_wh;
    // new jobs, one cycle later: bank and row are being worked out
    logic               d_w_v, d_r_v, d_k_v;
    logic [WJ_LG-1:0]   d_w_i;
    logic [RJ_LG-1:0]   d_r_i;
    logic [KI_W-1:0]    d_k_i;

    assign {w_ch, w_off} = w0_a;
    assign {r_ch, r_off} = r0_a;
    assign w_ni  = w_tail + 1'b1;
    assign r_ni  = r_tail + 1'b1;
    assign same  = w_ch == r_ch;
    assign w_app = w0_v && w_open && w0_a == w_nxt;
    assign w_new = w0_v && !w_app;
    // a write job made in this very cycle comes before the read of this cycle
    assign r_app = r0_v && r_open && r0_a == r_nxt && !(w_new && same);
    assign r_new = r0_v && !r_app;
    always_comb begin
        w_done_m = '0;
        r_done_m = '0;
        w_done_m[w_done_idx] = w_done;
        r_done_m[r_done_idx] = r_done;
        for (int i = 0; i < WJ; i++) rw_hit[i] = wv[i] && !w_done_m[i] && wch[i] == r_ch;
        for (int i = 0; i < RJ; i++) wr_hit[i] = rv[i] && !r_done_m[i] && rch[i] == w_ch;
    end

    // A job that gets no more words although it could is closed after a while: reads soon, because
    // half a pair and the open row wait for it; writes later, because small jobs cost activates.
    logic [10:0] w_quiet;
    logic [7:0]  r_quiet;
    assign w_idle = w_quiet == {cfg_idle, 3'd0} && !w0_v;
    assign r_idle = r_quiet == cfg_idle && !r0_v;

    // so is a read job whose row stops a refresh or a write, however slowly it still grows;
    // what was found for the job before says nothing about a new one
    logic r_yield;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) r_yield <= 1'b0;
        else        r_yield <= yield_v && ract[r_tail] && rplace[r_tail][ROW_W +: PB_W] == yield_pb && !r_new;

    logic w_full, r_full;                       // last word of the row
    assign w_full = &w_off;
    assign r_full = &r_off;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {wv, wact, wseal, wdec} <= '0;
            {rv, ract, rseal, rdec} <= '0;
            wdep    <= '0;
            rdep    <= '0;
            w_open  <= 1'b0;
            r_open  <= 1'b0;
            w_tail  <= '1;
            r_tail  <= '1;
            w_quiet <= '0;
            r_quiet <= '0;
        end else begin
            w_quiet <= w0_v || !(hw_ready || wj_cnt == (WJ_LG+1)'(1)) ? '0 : w_quiet + 11'(w_quiet != {cfg_idle, 3'd0});
            r_quiet <= r0_v || !(hr_ready || rj_cnt == (RJ_LG+1)'(1)) ? '0 : r_quiet + 8'(r_quiet != cfg_idle);
            for (int i = 0; i < RJ; i++) rdep[i] <= rdep[i] & ~w_done_m;
            for (int i = 0; i < WJ; i++) wdep[i] <= wdep[i] & ~r_done_m;
            wv <= wv & ~w_done_m;
            rv <= rv & ~r_done_m;
            if (d_w_v) wdec[d_w_i] <= 1'b1;
            if (d_r_v) rdec[d_r_i] <= 1'b1;
            if (claim && claim_src == SRC_W) wact[claim_idx[WJ_LG-1:0]] <= 1'b1;
            if (claim && claim_src == SRC_R) ract[claim_idx[RJ_LG-1:0]] <= 1'b1;

            if (w_new) begin
                wseal[w_tail] <= 1'b1;
                w_tail        <= w_ni;
                wv[w_ni]      <= 1'b1;
                wact[w_ni]    <= 1'b0;
                wdec[w_ni]    <= 1'b0;
                wdep[w_ni]    <= wr_hit;
                wseal[w_ni]   <= w_full || (r_new && same);
                w_open        <= !(w_full || (r_new && same));
            end else if (w_open && ((w_app && w_full) || (r_new && rw_hit[w_tail]) || (k_alloc && k1_wh[w_tail]) || w_idle)) begin
                wseal[w_tail] <= 1'b1;
                w_open        <= 1'b0;
            end

            if (r_new) begin
                rseal[r_tail] <= 1'b1;
                r_tail        <= r_ni;
                rv[r_ni]      <= 1'b1;
                ract[r_ni]    <= 1'b0;
                rdec[r_ni]    <= 1'b0;
                rdep[r_ni]    <= rw_hit;
                if (w_new && same) rdep[r_ni][w_ni] <= 1'b1;
                rseal[r_ni]   <= r_full;
                r_open        <= !r_full;
            end else if (r_open && ((r_app && r_full) || (w_new && wr_hit[r_tail]) || r_idle || r_yield)) begin
                rseal[r_tail] <= 1'b1;
                r_open        <= 1'b0;
            end
        end

    always_ff @(posedge clk) begin
        if (w0_v) w_nxt <= w0_a + 1'b1;
        if (r0_v) r_nxt <= r0_a + 1'b1;
        if (w_new) begin
            wch[w_ni]    <= w_ch;
            wfirst[w_ni] <= w_off;
            wlast[w_ni]  <= w_off;
        end else if (w_app) wlast[w_tail] <= w_off;
        if (r_new) begin
            rch[r_ni]    <= r_ch;
            rfirst[r_ni] <= r_off;
            rlast[r_ni]  <= r_off;
        end else if (r_app) rlast[r_tail] <= r_off;
    end

    // ------------------------------------------------------------------ write buffer space
    logic               w_pair;                 // the word starts a new pair
    logic [WB_LG-1:0]   w_pp;                   // pair being filled
    logic               rel_v;
    logic [COL_W:0]     rel_n;
    assign w_pair   = w_new || (w_app && !w_off[0]);
    assign wb_waddr = w_pair ? w_pp + 1'b1 : w_pp;
    assign wb_we    = {w0_v && w_off[0], w0_v && !w_off[0]};
    assign wb_wdata = w0_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            w_pp   <= '1;
            w_used <= '0;
            w_rel  <= '0;
            wfin   <= '0;
            wj_cnt <= '0;
            rj_cnt <= '0;
            rel_v  <= 1'b0;
        end else begin
            if (w_pair) w_pp <= w_pp + 1'b1;
            // two write jobs can be in work at once, but the buffer is a ring: space comes back in order
            if (w_done) wfin[w_done_idx] <= 1'b1;
            rel_v <= wfin[w_rel];
            if (wfin[w_rel]) begin
                wfin[w_rel] <= 1'b0;
                w_rel       <= w_rel + 1'b1;
            end
            w_used <= w_used + (WB_LG+1)'(w_pair) - (rel_v ? (WB_LG+1)'(rel_n) : '0);
            wj_cnt <= wj_cnt + (WJ_LG+1)'(w_new) - (WJ_LG+1)'(rel_v);
            rj_cnt <= rj_cnt + (RJ_LG+1)'(r_new) - (RJ_LG+1)'(r_done);
        end
    always_ff @(posedge clk) begin
        rel_n <= (COL_W+1)'(wlast[w_rel][OFF_W-1:1]) - (COL_W+1)'(wfirst[w_rel][OFF_W-1:1]) + 1'b1;
        if (w_new) wj_base[w_ni] <= w_pp + 1'b1;
    end

    // ------------------------------------------------------------------ port K
    logic [(1<<TAG_W)-1:0][15:0] k_words;       // what the open requests want
    always_ff @(posedge clk) if (kr_valid && kr_ready) k_words[kr_tag] <= kr_mask;
    assign km_mask = k_words[km_tag];

    // bank groups of a request: both for all words of the block, otherwise those with a wanted word
    localparam logic [1:0] WHOLE = 2'b00;
    localparam int U1 = 2, U2 = 5;              // what a job counts
    logic [(1<<KQ_LG)-1:0][A_W-5+TAG_W+2:0] kq; // {need, tag, block address}
    logic [KQ_LG-1:0]   kq_wp, kq_rp;
    logic [KQ_LG:0]     kq_cnt;
    logic               k0_v, k0_load, k1_v;    // k1_v: the comparisons for k0 are done
    chunk_t             k0_ch;
    logic [BLK_W-1:0]   k0_blk;
    logic [TAG_W-1:0]   k0_tag;
    logic [1:0]         k0_need, k0_m;
    logic [KS-1:0]      kv, kact, kdec, kwhole, k1_sh, k_join;
    logic [KS-1:0][1:0]              km;        // bank groups in which the row is opened
    logic [KS-1:0][NB-1:0]           kblk;      // blocks still to be read
    logic [KS-1:0][NB-1:0]           kgot;      // blocks that ever belonged to the job
    logic [KS-1:0][WJ-1:0]           kdep;
    logic [KS-1:0][PB_W+ROW_W-1:0]   kplace;
    logic [KS-1:0][KS-1:0]           k_aft;     // [i][j], i < j: job i came after job j
    chunk_t [KS-1:0]    kch;
    logic [KI_W-1:0]    k_free, k_join_i;
    logic [5:0]         k_units;                // all jobs together
    logic               k_merge, k_leave, k_fits, k_over;

    assign k0_load = (!k0_v || k_leave) && kq_cnt != '0;
    assign k0_m    = k0_need == WHOLE ? 2'b11 : k0_need;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            kr_ready <= 1'b0;
            kq_wp    <= '0;
            kq_rp    <= '0;
            kq_cnt   <= '0;
            k0_v     <= 1'b0;
        end else begin
            kr_ready <= w_room && kq_cnt <= (KQ_LG+1)'((1 << KQ_LG) - 2);
            kq_wp    <= kq_wp + KQ_LG'(kr_valid && kr_ready);
            kq_rp    <= kq_rp + KQ_LG'(k0_load);
            kq_cnt   <= kq_cnt + (KQ_LG+1)'(kr_valid && kr_ready) - (KQ_LG+1)'(k0_load);
            k0_v     <= k0_load || (k0_v && !k_leave);
        end
    always_ff @(posedge clk) begin
        if (kr_valid && kr_ready) kq[kq_wp] <= {&kr_mask ? WHOLE : {|(kr_mask & 16'haaaa), |(kr_mask & 16'h5555)}, kr_tag, kr_addr};
        if (k0_load) {k0_need, k0_tag, k0_ch, k0_blk} <= kq[kq_rp];
    end

    // A request joins a job of its row unless a write is in between; otherwise it needs a free job.
    // A job takes each block once only: repeated reads of one block must not keep a row open for ever.
    always_comb begin
        for (int i = 0; i < WJ; i++) kw_hit[i] = wv[i] && !w_done_m[i] && wch[i] == k0_ch;
        k_free   = '0;
        k_join_i = '0;
        for (int i = 0; i < KS; i++) k_join[i] = k1_sh[i] && kv[i] && !kgot[i][k0_blk] && !(k_close && k_idx == KI_W'(i)) && k1_wh == '0;
        for (int i = KS - 1; i >= 0; i--) begin
            if (!kv[i])    k_free   = KI_W'(i);
            if (k_join[i]) k_join_i = KI_W'(i);
        end
    end
    assign k_fits  = k_units <= (k0_m == 2'b11 ? 6'(KU - U2) : 6'(KU - U1));
    assign k_merge = k1_v && |k_join;
    assign k_alloc = k1_v && !(|k_join) && k_fits;
    assign k_leave = k_merge || k_alloc;
    // the block that is being taken out in this cycle still stands in the table
    assign k_over  = k_close && (kblk[k_idx] & ~(k_take ? NB'(1) << k_take_blk : '0)) == '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            k1_v     <= 1'b0;
            {kv, kact, kdec} <= '0;
            kblk     <= '0;
            kgot     <= '0;
            kdep     <= '0;
            k_units  <= '0;
        end else begin
            k1_v <= k0_v && !k_leave;
            for (int i = 0; i < KS; i++) kdep[i] <= kdep[i] & ~w_done_m;
            if (d_k_v) kdec[d_k_i] <= 1'b1;
            if (claim && claim_src == SRC_K) kact[claim_idx] <= 1'b1;
            if (k_take)  kblk[k_idx][k_take_blk] <= 1'b0;
            if (k_over)  kv[k_idx] <= 1'b0;
            if (k_merge) kblk[k_join_i][k0_blk] <= 1'b1;
            if (k_merge) kgot[k_join_i][k0_blk] <= 1'b1;
            if (k_alloc) begin
                kv[k_free]   <= 1'b1;
                kact[k_free] <= 1'b0;
                kdec[k_free] <= 1'b0;
                kblk[k_free] <= NB'(1) << k0_blk;
                kgot[k_free] <= NB'(1) << k0_blk;
                kdep[k_free] <= k1_wh & ~w_done_m;
            end
            k_units <= k_units + (!k_alloc ? 6'd0 : k0_m == 2'b11 ? 6'(U2) : 6'(U1)) - (!k_over ? 6'd0 : km[k_idx] == 2'b11 ? 6'(U2) : 6'(U1));
        end
    always_ff @(posedge clk) begin
        k1_wh <= k1_v ? k1_wh & ~w_done_m : kw_hit;
        if (!k1_v) for (int i = 0; i < KS; i++) k1_sh[i] <= kv[i] && kch[i] == k0_ch && (k0_m & ~km[i]) == '0;
        if (k_alloc) begin
            kch[k_free]    <= k0_ch;
            km[k_free]     <= k0_m;
            kwhole[k_free] <= k0_need == WHOLE;
            for (int i = 0; i < KS; i++) begin
                if (KI_W'(i) < k_free) k_aft[i][k_free] <= 1'b0;
                if (KI_W'(i) > k_free) k_aft[k_free][i] <= 1'b1;
            end
        end
        if (k_leave) kj_tag[k_merge ? k_join_i : k_free][k0_blk] <= k0_tag;
    end
    always_comb
        for (int i = 0; i < KS; i++)
            for (int j = 0; j < KS; j++) kj_after[i][j] = i < j ? k_aft[i][j] : i > j ? !k_aft[j][i] : 1'b0;

    // ------------------------------------------------------------------ bank and row, one cycle later
    chunk_t             d_w_c, d_r_c, d_k_c;
    logic [PB_W+ROW_W-1:0] d_w_p, d_r_p, d_k_p;
    assign d_w_p = chunk_place(20'(d_w_c), N_SID);
    assign d_r_p = chunk_place(20'(d_r_c), N_SID);
    assign d_k_p = chunk_place(20'(d_k_c), N_SID);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {d_w_v, d_r_v, d_k_v} <= '0;
        else        {d_w_v, d_r_v, d_k_v} <= {w_new, r_new, k_alloc};
    always_ff @(posedge clk) begin
        d_w_i <= w_ni;
        d_r_i <= r_ni;
        d_k_i <= k_free;
        d_w_c <= w_ch;
        d_r_c <= r_ch;
        d_k_c <= k0_ch;
        if (d_w_v) wplace[d_w_i] <= d_w_p;
        if (d_r_v) rplace[d_r_i] <= d_r_p;
        if (d_k_v) kplace[d_k_i] <= d_k_p;
    end

    // ------------------------------------------------------------------ what the schedulers see
    always_comb begin
        order_wait = 1'b0;
        for (int i = 0; i < WJ; i++)
            wj[i] = '{v: wv[i], rdy: wdec[i] && wdep[i] == '0, act: wact[i], sealed: wseal[i], first: wfirst[i], last: wlast[i],
                      pb: wplace[i][ROW_W +: PB_W], row: wplace[i][ROW_W-1:0]};
        for (int i = 0; i < RJ; i++) begin
            rj[i] = '{v: rv[i], rdy: rdec[i] && rdep[i] == '0, act: ract[i], sealed: rseal[i], first: rfirst[i], last: rlast[i],
                      pb: rplace[i][ROW_W +: PB_W], row: rplace[i][ROW_W-1:0]};
            if (rv[i] && rdep[i] != '0) order_wait = 1'b1;
        end
        for (int i = 0; i < KS; i++) begin
            kj[i] = '{v: kv[i], rdy: kdec[i] && kdep[i] == '0, act: kact[i], whole: kwhole[i], m: km[i], blk: kblk[i],
                      pb: kplace[i][ROW_W +: PB_W], row: kplace[i][ROW_W-1:0]};
            if (kv[i] && kdep[i] != '0) order_wait = 1'b1;
        end
    end

`ifndef SYNTHESIS
    // verilator lint_off SYNCASYNCNET
    a_wj:   assert property (@(posedge clk) disable iff (!rst_n) w_new |-> !wv[w_ni] && !wfin[w_ni]);
    a_rj:   assert property (@(posedge clk) disable iff (!rst_n) r_new |-> !rv[r_ni]);
    a_wbuf: assert property (@(posedge clk) disable iff (!rst_n) int'(w_used) <= 1 << WB_LG);
    a_kq:   assert property (@(posedge clk) disable iff (!rst_n) int'(kq_cnt) <= 1 << KQ_LG);
    a_mask0: assert property (@(posedge clk) disable iff (!rst_n) kr_valid && kr_ready |-> kr_mask != '0);
    a_kfree: assert property (@(posedge clk) disable iff (!rst_n) k_alloc |-> !kv[k_free]);
    a_kunit: assert property (@(posedge clk) disable iff (!rst_n) int'(k_units) <= KU && (k_units == '0) == (kv == '0));
    a_ktake: assert property (@(posedge clk) disable iff (!rst_n) k_take |-> kv[k_idx] && kact[k_idx] && kblk[k_idx][k_take_blk]);
    a_pass: assert property (@(posedge clk) disable iff (!rst_n) hr_ready || kr_ready |-> hw_ready);
    a_wseal: assert property (@(posedge clk) disable iff (!rst_n) w_done |-> wseal[w_done_idx] && wv[w_done_idx]);
    a_rseal: assert property (@(posedge clk) disable iff (!rst_n) r_done |-> rseal[r_done_idx] && rv[r_done_idx]);
    // verilator lint_on SYNCASYNCNET
`endif
endmodule
`default_nettype wire
