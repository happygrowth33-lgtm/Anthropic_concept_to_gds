// hbf_rd_lane: one of the four AXI read ports of an HBF host channel.
//
// Turns "read G groups of P pages, stream each group R times" into 4 KiB reads,
// keeps at most two pages outstanding per NAND bank (OCP HBF 5.3.1), accepts
// pages back in any order and hands them to the MAC array in request order.
// Pages that the base die cannot deliver now, for example while they are written
// again, are asked for once more every 2**LATER_LG cycles.
//
// A lane owns every fourth 4 KiB page of the channel, hence its own banks, so
// the four lanes share nothing and one lane is the unit to harden.
`default_nettype none
module hbf_rd_lane #(
    parameter int BANK_LG = 4,          // banks owned by the lane: 16 of 64 per channel
    parameter int SLOT_LG = 6,          // page slots: 64 x 4 KiB = 256 KiB per lane; above 6 needs cfg_burst
    parameter int WIN     = 8,          // pages the scheduler looks ahead over
    parameter int PAGE_W  = 22,         // lane-local page index
    parameter int LATER_LG  = 12,       // 4 us; programming a page takes 50 to 200, an erase 1,000 to 3,000
    parameter int ROUNDS_LG = 15        // 134 ms without a single page: give up
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [1:0]          lane_id,        // strap, position in the 4-way page interleave
    input  wire                 cfg_burst,      // 1: one 64-beat burst, 0: 64 single reads

    // command
    input  wire                 cmd_valid,
    output logic                cmd_ready,
    input  wire  [PAGE_W-1:0]   cmd_page,       // first page
    input  wire  [15:0]         cmd_groups,     // G >= 1
    input  wire  [SLOT_LG:0]    cmd_grp_pages,  // P, 1..2**SLOT_LG
    input  wire  [7:0]          cmd_replay,     // R >= 1

    // AXI AR (HBF profile widths: 14b ID, 36b address, 9b user)
    output logic                ar_valid,
    input  wire                 ar_ready,
    output logic [13:0]         ar_id,
    output logic [35:0]         ar_addr,
    output logic [7:0]          ar_len,
    output logic [8:0]          ar_user,

    // AXI R
    input  wire                 r_valid,
    output logic                r_ready,
    input  wire  [13:0]         r_id,
    input  wire  [511:0]        r_data,
    input  wire  [8:0]          r_user,

    // page buffer: one write port, one read port, 1-cycle read latency
    output logic                buf_we,
    output logic [SLOT_LG+5:0]  buf_waddr,
    output logic [511:0]        buf_wdata,
    output logic                buf_re,
    output logic [SLOT_LG+5:0]  buf_raddr,
    input  wire  [511:0]        buf_rdata,

    // weights, in order
    output logic                w_valid,
    input  wire                 w_ready,
    output logic [511:0]        w_data,

    // events, one cycle each
    output logic                ev_fatal,       // page lost, data must not be used
    output logic                ev_refresh,     // data fine, block needs a refresh
    output logic [3:0]          ev_code,
    output logic [PAGE_W-1:0]   ev_page
);
    localparam int NSLOT = 1 << SLOT_LG;
    localparam int NBANK = 1 << BANK_LG;
    localparam logic [2:0] MAX_RETRY = 3'd7;
    // 14-bit AXI ID. Single 64-byte reads need an ID per beat, {lane, slot, beat},
    // which covers 64 slots. A larger buffer has one ID per 4 KiB burst, {lane, slot}.
    localparam bit BEAT_ID = SLOT_LG <= 6;

    // Table 12 status codes carried in RUSER[5:2]
    localparam logic [3:0] ST_OK = 4'h0, ST_CECC = 4'h5, ST_RETRY = 4'h6, ST_UECC = 4'h4;
    // not now: flash is stopped or starting, too hot or repairing itself, the page is being written
    localparam logic [3:0] ST_OFF = 4'h2, ST_BLOCKED = 4'h9, ST_PENDING = 4'hA;

    typedef logic [SLOT_LG-1:0] slot_t;
    typedef logic [PAGE_W-1:0]  page_t;

    // ------------------------------------------------------------- request side
    logic               rq_act;
    page_t              rq_page;
    logic [15:0]        rq_grp;
    logic [SLOT_LG:0]   rq_pg, rq_grp_pages;
    slot_t              alloc_ptr;
    logic [SLOT_LG:0]   used;

    logic               inf_full, inf_empty;
    logic               alloc, slot_free;
    logic               win_space;

    assign cmd_ready = !rq_act && !inf_full;
    assign alloc     = rq_act && win_space && !used[SLOT_LG];

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rq_act    <= 1'b0;
            alloc_ptr <= '0;
            used      <= '0;
        end else begin
            if (cmd_valid && cmd_ready) rq_act <= 1'b1;
            else if (alloc && rq_pg == rq_grp_pages - 1'b1 && rq_grp == 16'd1) rq_act <= 1'b0;
            if (alloc) alloc_ptr <= alloc_ptr + 1'b1;
            used <= used + (SLOT_LG+1)'(alloc) - (SLOT_LG+1)'(slot_free);
        end

    always_ff @(posedge clk)
        if (cmd_valid && cmd_ready) begin
            rq_page      <= cmd_page;
            rq_grp       <= cmd_groups;
            rq_grp_pages <= cmd_grp_pages;
            rq_pg        <= '0;
        end else if (alloc) begin
            rq_page <= rq_page + 1'b1;
            if (rq_pg == rq_grp_pages - 1'b1) begin
                rq_pg  <= '0;
                rq_grp <= rq_grp - 1'b1;
            end else rq_pg <= rq_pg + 1'b1;
        end

    page_t slot_page [NSLOT];
    always_ff @(posedge clk) if (alloc) slot_page[alloc_ptr] <= rq_page;

    // ------------------------------------ look-ahead window, entry 0 is oldest
    logic  [WIN-1:0]        win_v;
    slot_t [WIN-1:0]        win_slot;
    page_t [WIN-1:0]        win_page;
    logic  [NBANK-1:0][1:0] bank_cnt;           // pages outstanding per bank, 0..2
    logic  [WIN-1:0]        elig;
    logic  [$clog2(WIN)-1:0] pick;
    logic                   pick_v, take, retry_v, iss_free;

    // Picking the oldest page whose bank has room keeps same-bank order: a
    // younger page of a bank is never eligible unless the older one is too.
    always_comb begin
        for (int i = 0; i < WIN; i++)
            elig[i] = win_v[i] && !bank_cnt[win_page[i][BANK_LG-1:0]][1];
        pick   = '0;
        pick_v = 1'b0;
        for (int i = WIN-1; i >= 0; i--)
            if (elig[i]) begin
                pick   = ($clog2(WIN))'(i);
                pick_v = 1'b1;
            end
    end
    assign take      = pick_v && iss_free && !retry_v;
    assign win_space = !win_v[WIN-1];

    logic [WIN:0]          sh_v;
    slot_t [WIN:0]         sh_slot;
    page_t [WIN:0]         sh_page;
    assign sh_v    = {1'b0, win_v};
    assign sh_slot = {slot_t'(0), win_slot};
    assign sh_page = {page_t'(0), win_page};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) win_v <= '0;
        else for (int i = 0; i < WIN; i++) begin
            automatic logic mv    = take && (i >= int'(pick));
            automatic logic v_now = mv ? sh_v[i+1] : sh_v[i];
            automatic logic v_bel = (i == 0) ? 1'b1 : (take && (i-1 >= int'(pick))) ? sh_v[i] : sh_v[i-1];
            win_v[i] <= v_now || (alloc && v_bel);
        end
    always_ff @(posedge clk)
        for (int i = 0; i < WIN; i++) begin
            automatic logic mv    = take && (i >= int'(pick));
            automatic logic v_now = mv ? sh_v[i+1] : sh_v[i];
            if (v_now) begin
                if (mv) begin
                    win_slot[i] <= sh_slot[i+1];
                    win_page[i] <= sh_page[i+1];
                end
            end else if (alloc) begin
                win_slot[i] <= alloc_ptr;
                win_page[i] <= rq_page;
            end
        end

    // ------------------------------------------------------ issue, retry first
    logic  [NSLOT-1:0]      retry_pend;
    logic  [NSLOT-1:0][2:0] retry_stage, retry_cnt;
    slot_t                  retry_slot;
    logic                   iss_v;
    slot_t                  iss_slot;
    page_t                  iss_page;
    logic  [2:0]            iss_stage;
    logic  [5:0]            iss_beat;
    logic                   iss_last;

    // 2-level split priority select: finds lowest set bit in retry_pend and muxes
    // slot_page/retry_stage in parallel across groups to break the 64-way SS path.
    localparam int RG_LG = SLOT_LG / 2;
    localparam int RG_N  = 1 << RG_LG;
    localparam int RS_LG = SLOT_LG - RG_LG;
    localparam int RS_N  = 1 << RS_LG;
    logic [RG_N-1:0]             rg_v;
    logic [RG_N-1:0][RS_LG-1:0]  rg_sub;
    page_t [RG_N-1:0]            rg_page;
    logic [RG_N-1:0][2:0]        rg_stage;
    logic [RG_LG-1:0]            rg_top;
    page_t                       retry_page;
    logic [2:0]                  retry_stage_sel;
    always_comb begin
        for (int g = 0; g < RG_N; g++) begin
            rg_v[g]   = |retry_pend[g*RS_N +: RS_N];
            rg_sub[g] = '0;
            for (int s = RS_N-1; s >= 0; s--)
                if (retry_pend[g*RS_N + s]) rg_sub[g] = RS_LG'(s);
            rg_page[g]  = slot_page[slot_t'({RG_LG'(g), rg_sub[g]})];
            rg_stage[g] = retry_stage[slot_t'({RG_LG'(g), rg_sub[g]})];
        end
        rg_top = '0;
        for (int g = RG_N-1; g >= 0; g--)
            if (rg_v[g]) rg_top = RG_LG'(g);
        retry_slot      = {rg_top, rg_sub[rg_top]};
        retry_page      = rg_page[rg_top];
        retry_stage_sel = rg_stage[rg_top];
    end
    assign retry_v  = |rg_v;
    assign iss_last = cfg_burst || (&iss_beat);
    assign iss_free = !iss_v || (ar_ready && iss_last);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            iss_v    <= 1'b0;
            iss_beat <= '0;
        end else begin
            if (iss_free) iss_v <= retry_v || pick_v;
            if (iss_v && ar_ready) iss_beat <= iss_last ? '0 : iss_beat + 1'b1;
        end
    always_ff @(posedge clk)
        if (iss_free) begin
            iss_slot  <= retry_v ? retry_slot      : win_slot[pick];
            iss_page  <= retry_v ? retry_page      : win_page[pick];
            iss_stage <= retry_v ? retry_stage_sel : 3'd0;
        end

    assign ar_valid = iss_v;
    assign ar_id    = BEAT_ID ? 14'({lane_id, iss_slot, iss_beat}) : 14'({lane_id, iss_slot});
    assign ar_addr  = 36'({iss_page, lane_id, iss_beat, 6'd0});
    assign ar_len   = cfg_burst ? 8'd63 : 8'd0;
    assign ar_user  = {iss_stage, 3'b000, 1'b1, 2'b00};     // Flash IO, batch-read hint

    // ------------------------------------------------------------ response side
    // Every issued page owns a slot, so the R channel never has to wait.
    assign r_ready = 1'b1;

    logic         rq1_v;
    logic [13:0]  rq1_id;
    logic [511:0] rq1_data;
    logic [8:0]   rq1_user;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rq1_v <= 1'b0;
        else        rq1_v <= r_valid;
    always_ff @(posedge clk)
        if (r_valid) begin
            rq1_id   <= r_id;
            rq1_data <= r_data;
            rq1_user <= r_user;
        end

    logic [NSLOT-1:0][5:0] beat_cnt;
    logic [NSLOT-1:0]      sl_retry, sl_fatal, sl_cecc, sl_later;
    logic [NSLOT-1:0][3:0] sl_code;
    slot_t      rs;
    logic [3:0] st;
    logic       st_retry, st_cecc, st_fatal, st_later, beat_end;
    assign rs       = rq1_id[(BEAT_ID ? 6 : 0) +: SLOT_LG];
    assign st       = rq1_user[5:2];
    assign st_retry = st == ST_RETRY;
    assign st_cecc  = st == ST_CECC;
    assign st_later = st inside {ST_OFF, ST_BLOCKED, ST_PENDING};
    assign st_fatal = !(st inside {ST_OK, ST_RETRY, ST_CECC}) && !st_later;
    assign beat_end = rq1_v && (&beat_cnt[rs]);

    assign buf_we    = rq1_v;
    assign buf_waddr = {rs, cfg_burst ? beat_cnt[rs] : rq1_id[5:0]};
    assign buf_wdata = rq1_data;

    // A page can carry a different status on each beat; judge it on the last one.
    logic       cp_v, cp_retry, cp_fatal, cp_cecc, cp_later, cp_max;
    slot_t      cp_slot;
    page_t      cp_page;
    logic [3:0] cp_code;
    logic       cp_give_up;
    logic [ROUNDS_LG-1:0] rounds;                      // since a page last came through
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            beat_cnt <= '0;
            sl_retry <= '0;
            sl_fatal <= '0;
            sl_cecc  <= '0;
            sl_later <= '0;
            cp_v     <= 1'b0;
        end else begin
            cp_v <= beat_end;
            if (rq1_v) begin
                beat_cnt[rs] <= beat_cnt[rs] + 1'b1;
                sl_retry[rs] <= !beat_end && (sl_retry[rs] || st_retry);
                sl_fatal[rs] <= !beat_end && (sl_fatal[rs] || st_fatal);
                sl_cecc[rs]  <= !beat_end && (sl_cecc[rs]  || st_cecc);
                sl_later[rs] <= !beat_end && (sl_later[rs] || st_later);
            end
        end
    always_ff @(posedge clk) begin
        if (rq1_v && (st_fatal || st_later && !sl_fatal[rs])) sl_code[rs] <= st;
        if (rq1_v && st_retry)  retry_stage[rs]      <= rq1_user[8:6];
        if (cp_v && !cp_retry) retry_stage[cp_slot]  <= '0;      // new data later: start with the usual levels
        cp_slot  <= rs;
        cp_page  <= slot_page[rs];
        cp_max   <= retry_cnt[rs] == MAX_RETRY;
        cp_retry <= sl_retry[rs] || st_retry;
        cp_fatal <= sl_fatal[rs] || st_fatal;
        cp_cecc  <= sl_cecc[rs]  || st_cecc;
        cp_later <= sl_later[rs] || st_later;
        cp_code  <= st_fatal || st_later && !sl_fatal[rs] ? st : sl_code[rs];
    end
    assign cp_give_up = cp_retry ? cp_max : cp_later && (&rounds);

    logic cp_done;                                     // page leaves its bank buffer
    logic [NSLOT-1:0] done;
    assign cp_done = cp_v && (cp_fatal || cp_give_up || !(cp_retry || cp_later));

    // pages for later: all of them are asked for again when the timer ends
    logic [NSLOT-1:0]     later;
    logic [LATER_LG-1:0]  later_t;
    logic                 later_go;
    assign later_go = &later_t;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            later   <= '0;
            later_t <= '0;
            rounds  <= '0;
        end else begin
            later_t <= later == '0 ? '0 : later_t + 1'b1;
            if (later_go)                      later          <= '0;
            if (cp_v && !cp_done && !cp_retry) later[cp_slot] <= 1'b1;
            if (cp_done)                       rounds <= '0;
            else if (later_go && !(&rounds))   rounds <= rounds + 1'b1;
        end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            retry_pend <= '0;
            retry_cnt  <= '0;
            bank_cnt   <= '0;
        end else begin
            if (later_go)                          retry_pend             <= retry_pend | later;
            if (iss_free && retry_v)               retry_pend[retry_slot] <= 1'b0;
            if (cp_v && !cp_done && cp_retry)      retry_pend[cp_slot]    <= 1'b1;
            if (alloc)                             retry_cnt[alloc_ptr]   <= '0;
            if (cp_v && !cp_done)                  retry_cnt[cp_slot]     <= cp_retry ? retry_cnt[cp_slot] + 1'b1 : '0;
            for (int b = 0; b < NBANK; b++)
                bank_cnt[b] <= bank_cnt[b]
                             + 2'(take    && win_page[pick][BANK_LG-1:0] == BANK_LG'(b))
                             - 2'(cp_done && cp_page[BANK_LG-1:0]        == BANK_LG'(b));
        end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ev_fatal   <= 1'b0;
            ev_refresh <= 1'b0;
        end else begin
            ev_fatal   <= cp_v && (cp_fatal || cp_give_up);
            ev_refresh <= cp_done && cp_cecc;
        end
    always_ff @(posedge clk) begin
        ev_code <= cp_fatal || cp_give_up && !cp_retry ? cp_code : cp_give_up ? ST_UECC : ST_CECC;
        ev_page <= cp_page;
    end

    // -------------------------------------------- command info for the drain side
    logic [1:0]                       inf_wp, inf_rp;
    logic [2:0]                       inf_n;
    logic [3:0][15:0]                 inf_grp;
    logic [3:0][SLOT_LG:0]            inf_pages;
    logic [3:0][7:0]                  inf_rep;
    logic                             inf_pop;
    assign inf_full  = inf_n[2];
    assign inf_empty = inf_n == '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            inf_wp <= '0;
            inf_rp <= '0;
            inf_n  <= '0;
        end else begin
            if (cmd_valid && cmd_ready) inf_wp <= inf_wp + 1'b1;
            if (inf_pop)                inf_rp <= inf_rp + 1'b1;
            inf_n <= inf_n + 3'(cmd_valid && cmd_ready) - 3'(inf_pop);
        end
    always_ff @(posedge clk)
        if (cmd_valid && cmd_ready) begin
            inf_grp[inf_wp]   <= cmd_groups;
            inf_pages[inf_wp] <= cmd_grp_pages;
            inf_rep[inf_wp]   <= cmd_replay;
        end

    // --------------------------------------------- drain: in order, with replay
    logic             dr_act, dr_done, dr_go, dr_pg_end, dr_grp_end, dr_last_pass;
    logic [15:0]      dr_grp;
    logic [SLOT_LG:0] dr_pages, dr_pg;
    logic [7:0]       dr_rep, dr_pass;
    logic [5:0]       dr_beat;
    slot_t            dr_slot, grp_slot, dr_slot_p1, dr_slot_nxt;
    logic             done_p1, done_grp, dr_done_pre;
    logic             fifo_room;

    // Shadow dr_done == done[dr_slot] keeps the 64:1 mux off dr_go, buf_re, and slot_free -> used.
    assign dr_go        = dr_act && dr_done && fifo_room;
    assign dr_pg_end    = dr_go && (&dr_beat);
    assign dr_grp_end   = dr_pg_end && dr_pg == dr_pages - 1'b1;
    assign dr_last_pass = dr_pass == dr_rep - 1'b1;
    assign slot_free    = dr_pg_end && dr_last_pass;
    assign dr_slot_p1   = dr_slot + 1'b1;
    assign dr_slot_nxt  = (dr_grp_end && !dr_last_pass) ? grp_slot : (dr_pg_end ? dr_slot_p1 : dr_slot);
    assign done_p1      = done[dr_slot_p1];
    assign done_grp     = done[grp_slot];
    assign dr_done_pre  = (dr_grp_end && !dr_last_pass) ? done_grp : (dr_pg_end ? done_p1 : dr_done);
    assign inf_pop      = !dr_act && !inf_empty;
    assign buf_re       = dr_go;
    assign buf_raddr    = {dr_slot, dr_beat};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            dr_act   <= 1'b0;
            dr_done  <= 1'b0;
            dr_slot  <= '0;
            grp_slot <= '0;
            dr_beat  <= '0;
            done     <= '0;
        end else begin
            if (inf_pop) dr_act <= 1'b1;
            else if (dr_grp_end && dr_last_pass && dr_grp == 16'd1) dr_act <= 1'b0;
            if (dr_go) dr_beat <= dr_beat + 1'b1;
            dr_slot <= dr_slot_nxt;
            if (dr_grp_end && dr_last_pass)  grp_slot <= dr_slot_p1;
            if (cp_done)   done[cp_slot] <= 1'b1;
            if (slot_free) done[dr_slot] <= 1'b0;
            if (slot_free && dr_slot_nxt == dr_slot)      dr_done <= 1'b0;
            else if (cp_done && cp_slot == dr_slot_nxt)   dr_done <= 1'b1;
            else                                          dr_done <= dr_done_pre;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_dr_done_shadow: assert property (@(posedge clk) disable iff (!rst_n) dr_done == done[dr_slot]);
    /* verilator lint_on SYNCASYNCNET */
`endif
    always_ff @(posedge clk)
        if (inf_pop) begin
            dr_grp   <= inf_grp[inf_rp];
            dr_pages <= inf_pages[inf_rp];
            dr_rep   <= inf_rep[inf_rp];
            dr_pg    <= '0;
            dr_pass  <= '0;
        end else if (dr_pg_end) begin
            dr_pg <= dr_grp_end ? '0 : dr_pg + 1'b1;
            if (dr_grp_end) begin
                dr_pass <= dr_last_pass ? '0 : dr_pass + 1'b1;
                if (dr_last_pass) dr_grp <= dr_grp - 1'b1;
            end
        end

    // ------------------------------- 2-entry output FIFO absorbs the RAM latency
    logic              rd_q;
    logic [1:0]        f_n;
    logic [511:0]      f_d0, f_d1;
    logic              pop;
    assign pop       = w_valid && w_ready;
    assign w_valid   = f_n != 2'd0;
    assign w_data    = f_d0;
    assign fifo_room = (f_n + 2'(rd_q) - 2'(pop)) < 2'd2;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd_q <= 1'b0;
            f_n  <= '0;
        end else begin
            rd_q <= dr_go;
            f_n  <= f_n + 2'(rd_q) - 2'(pop);
        end
    always_ff @(posedge clk) begin
        if (pop || f_n == 2'd0) f_d0 <= (f_n == 2'd2) ? f_d1 : buf_rdata;
        if (rd_q)               f_d1 <= buf_rdata;
    end
endmodule
`default_nettype wire
