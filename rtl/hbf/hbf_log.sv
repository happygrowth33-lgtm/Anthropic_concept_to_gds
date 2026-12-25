// hbf_log: events, counters and the pages of the ADMIN command Get Log Page (5.2.4.4) of one channel.
//
// Memory: ram_1r1w #(.AW(8), .DW(128)) in the channel
//   0 .. 63     HBF error log: entry with number k at place (k - 1) mod 64
//   64 .. 127   one bit per block of the host: it should be written anew
//   128 .. 159  UCIe error log, place (k - 1) mod 32
//   192 .. 255  16 telemetry snapshots of 4 words, place (k - 1) mod 16
// One sequencer does one thing after the other (an event, a snapshot, a page of 64 bytes), so what the
// host reads is never half old and half new. Memory, counters and time live through every reset but the first
// one after power-up (cold).
//
// Entry of both error logs, four words of 32 bits, lowest first:
//   0  running number, 1 is the first one since power-up
//   1  time in microseconds, low half
//   2  [31] 1: there is an entry  [30:27] kind (EV_*)  [26:23] code  [22:20] info  [19:17] read-retry stage  [15:0] time, high half
//   3  [29:23] physical block  [22:0] page, for EV_HEAT the temperature. In the UCIe error log the counters of the link:
//      [31:16] times that flits were sent again  [15:0] flits with a wrong check sum (low halves, since the link was reset)
// Smart log (128 bytes) and telemetry snapshot (64 bytes): see `num` below. A snapshot with a number above n_snp was cut short
// by a reset.
//
// Blocks to be written anew: a page of them was lost, or needed cfg_cecc_thr corrections in 64 bytes, or the block has been read
// too often (EV_REFRESH).
`default_nettype none
module hbf_log
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,                           // 2**PL_LG planes, 4..8. PL_LG + LB_W at most 13: 8,192 blocks
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int US_NS  = 1000,                        // ns in a microsecond, us in a second: smaller only in tests
    parameter int S_US   = 1_000_000
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         cold,           // as at hbf_csr: counters and map start from zero. The map needs it
                                                        // for 70 cycles after the reset

    // events. Read path (hbf_rd_core): every page that arrived, no back-pressure, at most one per 32 cycles each
    input  wire  [1:0]                  pe_valid,
    input  wire  [1:0][PAGE_W-1:0]      pe_page,
    input  wire  [1:0][2:0]             pe_lvl,
    input  wire  [1:0][2:0]             pe_ncorr,
    input  wire  [1:0]                  pe_uecc,
    input  wire  [1:0]                  pe_erased,
    input  wire                         we_valid,       // write path (hbf_wr_core)
    output logic                        we_ready,
    input  wire  event_t                we_event,
    input  wire                         lv_valid,       // block management (hbf_blk)
    output logic                        lv_ready,
    input  wire  event_t                lv_event,
    input  wire                         be_valid,       // start (hbf_boot)
    output logic                        be_ready,
    input  wire  event_t                be_event,
    input  wire                         he_valid,       // heat (hbf_therm)
    output logic                        he_ready,
    input  wire  event_t                he_event,
    input  wire                         lk_event_valid, // link, one cycle each, no back-pressure
    input  wire  [3:0]                  lk_event_code,
    input  wire  [7:0][31:0]            lk_stat,        // counters of the link; [1] wrong check sums, [3] repeats

    // numbers for the smart log and the telemetry
    input  wire                         run,
    input  wire                         en,
    input  wire                         fatal,
    input  wire  [1:0]                  shst,
    input  wire  [2:0]                  st_start,       // hbf_boot
    input  wire  [31:0]                 st_copy,
    input  wire                         light,          // hbf_therm
    input  wire                         severe,
    input  wire                         shutdown,
    input  wire                         ces,
    input  wire  [7:0]                  st_tj,
    input  wire  [15:0]                 st_share,
    input  wire  [31:0]                 st_units,       // hbf_wr_core: 4 KiB units, pages, erases, since the reset
    input  wire  [31:0]                 st_pages,
    input  wire  [31:0]                 st_erases,
    input  wire  [31:0]                 st_pec_sum,     // hbf_blk
    input  wire  [15:0]                 st_pec_max,
    input  wire  [31:0]                 st_avg,
    input  wire  [15:0]                 st_retired,
    input  wire  [15:0]                 st_bad,
    input  wire  [2:0]                  st_spare_min,
    input  wire                         ad_busy,
    input  wire  [15:0]                 ad_left,

    // hbf_csr
    input  wire  [2:0]                  cfg_max_lvl,    // the settings of the read path
    input  wire  [2:0]                  cfg_cecc_thr,
    input  wire                         lg_req,         // stands with lg_page, lg_beat until lg_ack
    input  wire  [2:0]                  lg_page,        // 0 smart, 1 HBF errors, 2 UCIe errors, 3 telemetry, 5 blocks to be
                                                        // written anew, 6 the same, and forget what was read
    input  wire  [5:0]                  lg_beat,        // 64 bytes each
    output logic                        lg_ack,         // one cycle, with lg_data and lg_none
    output logic [511:0]                lg_data,
    output logic                        lg_none,        // the whole log is empty
    input  wire  [1:0]                  lg_grade,       // 2**grade ns per cycle
    input  wire  [15:0]                 lg_interval,    // {value, 0 s, 1 min, 2 h} between two snapshots; value 0: none
    input  wire                         lg_snap,        // pulse: take a snapshot now
    input  wire                         lg_forget,      // pulse: no block is to be written anew
    input  wire  [10:0]                 lg_kind,        // events that go into the error log, one bit per kind; bit 0: pages with
                                                        // many corrections
    output logic [14:0]                 lg_cause,       // one cycle each, when the entry can be read: 0 an event was lost,
                                                        // 1 page lost, 2 program failed, 3 erase failed, 4 block to be written anew,
                                                        // 5 block retired, 6 last spare block, 7 heat, 8 link, 9 tables, 10 job done,
                                                        // 11 ready, 12 stop done, 13 fatal, 14 snapshot
    output logic [4:0][31:0]            lg_count,       // time in us, events lost, newest snapshot, link entry, error entry

    // memory
    output logic                        lm_we,
    output logic [7:0]                  lm_waddr,
    output logic [127:0]                lm_wdata,
    output logic                        lm_re,
    output logic [7:0]                  lm_raddr,
    input  wire  [127:0]                lm_rdata
);
    localparam logic [3:0] PE_LOST = ST_UECC, PE_MANY = ST_CECC;        // codes of EV_READ
    if (LB_W + PL_LG > 13 || PL_LG + BLK_LG + LB_W > PAGE_W) begin : g_sizes
        $error("hbf_log: the map has one bit for each of at most 8,192 blocks");
    end

    logic fresh, forget;                        // in a reset and in the first cycle after it; the same, and start from zero
    assign forget = fresh && cold;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) fresh <= 1'b1;
        else        fresh <= 1'b0;

    // ------------------------------------------------------------ time
    logic [9:0]  ns;
    logic [10:0] ns_nx;
    logic        us_t, s_t, min_t, h_t;
    logic [47:0] us;
    logic [19:0] s_cnt;
    logic [5:0]  min_cnt, h_cnt;
    logic [13:0] ivl;
    logic        ivl_t, snap_due;
    assign ns_nx = {1'b0, ns} + (11'd1 << lg_grade);
    assign ivl_t = lg_interval[1:0] == 2'd0 ? s_t : lg_interval[1:0] == 2'd1 ? min_t : h_t;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {ns, us_t, s_t, min_t, h_t} <= '0;
            {s_cnt, min_cnt, h_cnt}     <= '0;
            {ivl, snap_due}             <= '0;
        end else begin
            us_t  <= ns_nx >= 11'(US_NS);
            ns    <= ns_nx >= 11'(US_NS) ? '0 : ns_nx[9:0];
            s_t   <= us_t && s_cnt == 20'(S_US - 1);
            if (us_t)  s_cnt   <= s_cnt == 20'(S_US - 1) ? '0 : s_cnt + 1'b1;
            min_t <= s_t && min_cnt == 6'd59;
            if (s_t)   min_cnt <= min_cnt == 6'd59 ? '0 : min_cnt + 1'b1;
            h_t   <= min_t && h_cnt == 6'd59;
            if (min_t) h_cnt   <= h_cnt == 6'd59 ? '0 : h_cnt + 1'b1;
            snap_due <= 1'b0;
            if (ivl_t) begin
                ivl <= ivl + 1'b1;
                if (15'(ivl) + 15'd1 >= 15'(lg_interval[15:2])) begin
                    ivl      <= '0;
                    snap_due <= lg_interval[15:2] != '0;
                end
            end
        end

    // ------------------------------------------------------------ pages that were read
    typedef struct packed {
        logic              lost;                // else: many corrections
        logic [2:0]        lvl;
        logic [PAGE_W-1:0] page;
    } pg_t;
    logic [1:0]             p_v, p_lost, p_many, p_corr, p_retry, p_era, pf_full, pf_v, pf_pop, pf_ir;
    pg_t  [1:0]             p_e, pf_e;
    for (genvar c = 0; c < 2; c++) begin : rd
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) p_v[c] <= 1'b0;
            else        p_v[c] <= pe_valid[c];
        always_ff @(posedge clk) begin
            p_lost[c]  <= pe_uecc[c] && pe_lvl[c] >= cfg_max_lvl;
            p_many[c]  <= !pe_uecc[c] && !pe_erased[c] && cfg_cecc_thr != 3'd7 && pe_ncorr[c] >= cfg_cecc_thr;
            p_corr[c]  <= !pe_uecc[c] && !pe_erased[c] && pe_ncorr[c] != '0;
            p_retry[c] <= pe_lvl[c] != '0;
            p_era[c]   <= pe_erased[c];
            p_e[c]     <= {1'b0, pe_lvl[c], pe_page[c]};
        end
        hbf_fifo #(.W($bits(pg_t)), .LG(2)) u_q (
            .clk, .rst_n, .i_valid(p_v[c] && (p_lost[c] || p_many[c])), .i_ready(pf_ir[c]),
            .i_data({p_lost[c], p_e[c].lvl, p_e[c].page}), .o_valid(pf_v[c]), .o_ready(pf_pop[c]), .o_data(pf_e[c]));
        assign pf_full[c] = p_v[c] && (p_lost[c] || p_many[c]) && !pf_ir[c];
    end
    logic               lk_ir, lk_v, lk_pop, lk_full;
    logic [3:0]         lk_code;
    hbf_fifo #(.W(4), .LG(3)) u_lk (
        .clk, .rst_n, .i_valid(lk_event_valid), .i_ready(lk_ir), .i_data(lk_event_code),
        .o_valid(lk_v), .o_ready(lk_pop), .o_data(lk_code));
    assign lk_full = lk_event_valid && !lk_ir;

    // ------------------------------------------------------------ counters
    logic [47:0]        c_read;
    logic [31:0]        c_corr, c_many, c_retry, c_lost, c_era, c_pfail, c_efail, c_light, c_severe, c_drop;
    logic [15:0]        c_start, c_train, c_link;
    logic [2:0][31:0]   tot, prev;              // units, pages, erases of the write path over all resets
    logic [31:0]        diff;
    logic [1:0]         acc, acc_q;
    logic [7:0]         tj_top, tj_snap;        // highest temperature since power-up, since the last snapshot
    logic               run_q, fatal_q, stop_q, new_run, new_fatal, new_stop, snapped;
    logic [31:0]        n_err, n_lnk, n_snp;    // newest number of a log
    logic               w_err, w_lnk, w_snp;    // every place of the ring has been written
    logic [1:0]         lost_n;
    event_t             e;
    logic               e_end;                  // the event e has been dealt with
    function automatic logic [31:0] two(input logic [1:0] x);
        return 32'(x[0]) + 32'(x[1]);
    endfunction

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {run_q, fatal_q, stop_q, new_run, new_fatal, new_stop} <= '0;
            prev   <= '0;
            acc    <= '0;
            acc_q  <= '0;
            lost_n <= '0;
        end else begin
            {run_q, fatal_q, stop_q}       <= {run, fatal, shst == 2'd2};
            {new_run, new_fatal, new_stop} <= {run && !run_q, fatal && !fatal_q, shst == 2'd2 && !stop_q};
            lost_n    <= 2'(pf_full[0]) + 2'(pf_full[1]) + 2'(lk_full);
            acc       <= acc == 2'd2 ? '0 : acc + 1'b1;
            acc_q     <= acc;
            prev[acc] <= acc == 2'd0 ? st_units : acc == 2'd1 ? st_pages : st_erases;
        end
    always_ff @(posedge clk) begin
        diff <= (acc == 2'd0 ? st_units : acc == 2'd1 ? st_pages : st_erases) - prev[acc];
        if (forget) begin
            {us, c_read, tot}                             <= '0;
            {c_corr, c_many, c_retry, c_lost, c_era}      <= '0;
            {c_pfail, c_efail, c_light, c_severe, c_drop} <= '0;
            {c_start, c_train, c_link, tj_top, tj_snap}   <= '0;
        end else begin
            if (us_t) us <= us + 1'b1;
            c_read  <= c_read + 48'(two(p_v));
            c_corr  <= c_corr  + two(p_v & p_corr);
            c_many  <= c_many  + two(p_v & p_many);
            c_retry <= c_retry + two(p_v & p_retry);
            c_lost  <= c_lost  + two(p_v & p_lost);
            c_era   <= c_era   + two(p_v & p_era);
            c_drop  <= c_drop + 32'(lost_n);
            if (!fresh) tot[acc_q] <= tot[acc_q] + diff;
            if (e_end && e.kind == EV_PROG)  c_pfail <= c_pfail + 1'b1;
            if (e_end && e.kind == EV_ERASE) c_efail <= c_efail + 1'b1;
            if (e_end && e.kind == EV_LINK) begin
                if (e.code == 4'd2)                                    c_train <= c_train + 1'b1;
                if (e.code == 4'd3 || (e.code >= 4'd5 && e.code <= 4'd9)) c_link <= c_link + 1'b1;
            end
            if (s_t && light)  c_light  <= c_light + 1'b1;
            if (s_t && severe) c_severe <= c_severe + 1'b1;
            if (new_run)       c_start  <= c_start + 1'b1;
            if (st_tj > tj_top) tj_top <= st_tj;
            if (snapped)                tj_snap <= st_tj;
            else if (st_tj > tj_snap)   tj_snap <= st_tj;
        end
    end
    assign lg_count = {us[31:0], c_drop, n_snp, n_lnk, n_err};

    // ------------------------------------------------------------ smart log (0 .. 7) and snapshot (8 .. 11), 16 bytes each
    logic [3:0]         nsel;
    logic [127:0]       num, num_q;
    logic [15:0]        flags;
    assign flags = {3'd0, st_start, shst, 1'b0, ces, shutdown, severe, light, fatal, en, run};
    always_comb
        case (nsel)                             // word 3, 2, 1, 0
            4'd0:    num = {{16'd0, us[47:32]}, us[31:0], {st_share, tj_top, st_tj}, {c_start, flags}};
            4'd1:    num = {c_many, c_corr, {16'd0, c_read[47:32]}, c_read[31:0]};
            4'd2:    num = {tot[0], c_era, c_lost, c_retry};
            4'd3:    num = {c_efail, c_pfail, tot[2], tot[1]};
            4'd4:    num = {st_pec_sum, st_avg, {13'd0, st_spare_min, st_pec_max}, {st_bad, st_retired}};
            4'd5:    num = {c_drop, n_snp, n_lnk, n_err};
            4'd6:    num = {{c_link, c_train}, c_severe, c_light, st_copy};
            4'd7:    num = {96'd0, {15'd0, ad_busy, ad_left}};
            4'd8:    num = {{st_share, tj_snap, st_tj}, {flags, us[47:32]}, us[31:0], n_snp + 1'b1};
            4'd9:    num = {c_many, c_corr, {13'd0, st_spare_min, c_read[47:32]}, c_read[31:0]};
            4'd10:   num = {tot[1], tot[0], c_lost, c_retry};
            default: num = {c_drop, n_err, {st_bad, st_retired}, tot[2]};
        endcase
    always_ff @(posedge clk) num_q <= num;

    // ------------------------------------------------------------ the sequencer. Pages that were read go first: they
    // cannot wait, and at most 2 in 32 cycles leave more than half of the time to all others
    typedef enum logic [2:0] {WIPE, IDLE, TAKE, SORT, MARK, NOTE, SNAP, PAGE} st_t;
    st_t                st;
    logic [15:0]        rq;
    logic               any, snap_want, wipe_want;
    logic [3:0]         idx, who;
    logic [5:0]         k, k1, k2;              // step of the task, and one and two steps before
    logic               many;                   // e is a page with many corrections
    logic               mark, to_err, to_lnk;   // where e goes
    logic [12:0]        blk;                    // block of e
    logic               there;                  // the entry that comes out of the memory next has been written
    logic [127:0]       word;
    assign rq = pf_v != '0 ? {14'd0, pf_v}
                           : {6'd0, wipe_want, snap_want, lg_req && !lg_ack, lk_v, he_valid, be_valid, lv_valid, we_valid, 2'b00};
    hbf_rr #(.N(16)) u_rr (.clk, .rst_n, .req(rq), .any, .idx, .done(st == IDLE && any), .done_idx(idx));
    assign k1     = k - 6'd1;
    assign k2     = k - 6'd2;
    assign blk    = 13'({e.page[PL_LG+BLK_LG +: LB_W], e.page[PL_LG-1:0]});
    assign mark   = e.kind == EV_READ || e.kind == EV_REFRESH;
    assign e_end  = st == NOTE && !(to_lnk && to_err);
    assign pf_pop = {2{st == TAKE}} & {who == 4'd1, who == 4'd0};
    assign {lk_pop, he_ready, be_ready, lv_ready, we_ready} =
           {5{st == TAKE}} & {who == 4'd6, who == 4'd5, who == 4'd4, who == 4'd3, who == 4'd2};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st        <= WIPE;
            k         <= '0;
            {snap_want, wipe_want, snapped, lg_ack, lm_we, lm_re} <= '0;
        end else begin
            {snapped, lg_ack, lm_we, lm_re} <= '0;
            if (lg_snap || snap_due) snap_want <= 1'b1;
            if (lg_forget)           wipe_want <= 1'b1;
            k <= k + 1'b1;
            case (st)
                WIPE: begin                     // also after every reset, but without writing if it is not the first one
                    lm_we <= wipe_want || cold;
                    if (k == '1) begin
                        st        <= IDLE;
                        wipe_want <= lg_forget;
                    end
                end
                IDLE: begin
                    k <= '0;
                    if (any) st <= idx == 4'd7 ? PAGE : idx == 4'd8 ? SNAP : idx == 4'd9 ? WIPE : TAKE;
                    if (any && idx == 4'd8) snap_want <= 1'b0;      // who asks from now on gets one more
                end
                TAKE: st <= SORT;
                SORT: begin
                    k     <= '0;
                    lm_re <= mark;
                    st    <= mark ? MARK : NOTE;
                end
                MARK: if (k == 6'd1) begin      // the word is there
                    lm_we <= 1'b1;
                    st    <= NOTE;
                end
                NOTE: begin                     // one log after the other if both want it
                    lm_we <= to_lnk || to_err;
                    if (!(to_lnk && to_err)) st <= IDLE;
                end
                SNAP: begin
                    lm_we <= k >= 6'd2;
                    if (k == 6'd5) begin
                        st      <= IDLE;
                        snapped <= 1'b1;
                    end
                end
                default: begin                  // PAGE: asked for at k = 0 .. 3, there at k = 2 .. 5
                    lm_re <= k < 6'd4;
                    lm_we <= lg_page == 3'd6 && k >= 6'd2;
                    if (k == 6'd5) begin
                        st     <= IDLE;
                        lg_ack <= 1'b1;
                    end
                end
            endcase
        end

    assign nsel = st == SNAP ? {2'b10, k1[1:0]} : {1'b0, lg_beat[0], k1[1:0]};
    assign word = lg_page == 3'd0 ? num_q : there ? lm_rdata : '0;
    always_ff @(posedge clk) begin
        if (st == IDLE) who <= idx;
        if (st == TAKE) begin
            many <= 1'b0;
            case (who)
                4'd2:    e <= we_event;
                4'd3:    e <= lv_event;
                4'd4:    e <= be_event;
                4'd5:    e <= he_event;
                4'd6:    e <= {EV_LINK, lk_code, 36'd0};
                default: begin
                    e    <= {EV_READ, pf_e[who[0]].lost ? PE_LOST : PE_MANY, 3'd0, pf_e[who[0]].lvl, PB_W'(0), pf_e[who[0]].page};
                    many <= !pf_e[who[0]].lost;
                end
            endcase
        end
        if (st == SORT) begin
            to_err <= many ? lg_kind[0] : e.kind > 4'd10 || lg_kind[e.kind];
            to_lnk <= e.kind == EV_LINK;
        end else if (st == NOTE && to_lnk) to_lnk <= 1'b0;

        // memory
        case (st)
            SORT:    lm_raddr <= {2'b01, blk[12:7]};
            default: lm_raddr <= lg_page == 3'd1 ? {2'b00, lg_beat[3:0], k[1:0]} :
                                 lg_page == 3'd2 ? {3'b100, lg_beat[2:0], k[1:0]} :
                                 lg_page == 3'd3 ? {2'b11, lg_beat[3:0], k[1:0]} : {2'b01, lg_beat[3:0], k[1:0]};
        endcase
        case (st)
            WIPE: begin
                lm_waddr <= {2'b01, k};
                lm_wdata <= '0;
            end
            MARK: begin
                lm_waddr <= {2'b01, blk[12:7]};
                lm_wdata <= lm_rdata | (128'd1 << blk[6:0]);
            end
            NOTE: begin
                lm_waddr <= to_lnk ? {3'b100, n_lnk[4:0]} : {2'b00, n_err[5:0]};
                lm_wdata <= {to_lnk ? {lk_stat[3][15:0], lk_stat[1][15:0]} : {2'd0, e.phys, e.page},
                             {1'b1, e.kind, e.code, e.info, e.lvl, 1'b0, us[47:32]}, us[31:0], (to_lnk ? n_lnk : n_err) + 32'd1};
            end
            SNAP: begin
                lm_waddr <= {2'b11, n_snp[3:0], k2[1:0]};
                lm_wdata <= num_q;
            end
            default: begin
                lm_waddr <= {2'b01, lg_beat[3:0], k2[1:0]};
                lm_wdata <= '0;
            end
        endcase

        // a page
        case (lg_page)
            3'd1:    there <= w_err || {lg_beat[3:0], k1[1:0]} < n_err[5:0];
            3'd2:    there <= w_lnk || {lg_beat[2:0], k1[1:0]} < n_lnk[4:0];
            3'd3:    there <= w_snp || lg_beat[3:0] < n_snp[3:0];
            default: there <= 1'b1;
        endcase
        case (lg_page)
            3'd1:    lg_none <= !w_err && n_err == '0;
            3'd2:    lg_none <= !w_lnk && n_lnk == '0;
            3'd3:    lg_none <= !w_snp && n_snp == '0;
            default: lg_none <= 1'b0;
        endcase
        if (st == PAGE && k >= 6'd2) lg_data <= {word, lg_data[511:128]};

        // the numbers move on in the cycle in which the memory takes the (last) word: a reset cannot come between them and
        // leave a number without its entry
        if (forget) begin
            {n_err, n_lnk, n_snp} <= '0;
            {w_err, w_lnk, w_snp} <= '0;
        end else if (lm_we)
            case (lm_waddr[7:6])
                2'b00: begin
                    n_err <= n_err + 1'b1;
                    w_err <= w_err || n_err[5:0] == '1;
                end
                2'b10: begin
                    n_lnk <= n_lnk + 1'b1;
                    w_lnk <= w_lnk || n_lnk[4:0] == '1;
                end
                2'b11: if (lm_waddr[1:0] == '1) begin
                    n_snp <= n_snp + 1'b1;
                    w_snp <= w_snp || n_snp[3:0] == '1;
                end
                default: ;
            endcase
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) lg_cause <= '0;
        else lg_cause <= {snapped, new_fatal, new_stop, new_run,
                          {10{e_end}} & {e.kind == EV_JOB, e.kind == EV_TABLE, e.kind == EV_LINK, e.kind == EV_HEAT, e.kind == EV_SPARE,
                                         e.kind == EV_RETIRE, mark, e.kind == EV_ERASE, e.kind == EV_PROG,
                                         e.kind == EV_READ && !many},
                          lost_n != '0};

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_ack:  assert property (@(posedge clk) disable iff (!rst_n) lg_ack |-> lg_req) else $error("a page was no longer wanted");
    a_page: assert property (@(posedge clk) disable iff (!rst_n) lg_req && !lg_ack |=> lg_req && $stable({lg_page, lg_beat}));
    a_we:   assert property (@(posedge clk) disable iff (!rst_n) we_valid && !we_ready |=> we_valid && $stable(we_event));
    a_lv:   assert property (@(posedge clk) disable iff (!rst_n) lv_valid && !lv_ready |=> lv_valid && $stable(lv_event));
    a_be:   assert property (@(posedge clk) disable iff (!rst_n) be_valid && !be_ready |=> be_valid && $stable(be_event));
    a_he:   assert property (@(posedge clk) disable iff (!rst_n) he_valid && !he_ready |=> he_valid && $stable(he_event));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
