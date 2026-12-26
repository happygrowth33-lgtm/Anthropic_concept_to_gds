// chan_dma_wr: copies from HBM to flash, page by page.
//
//   start    A page starts when its plane has nothing under way, its lane is free, fewer than cfg_open pages wait for their answer, and the window is
//            open for long enough (win = 1) or fewer than share / 2 planes are busy (win = 0). So the pages of a block arrive in their order, and with
//            commands that run over all planes, page after page, all planes program at the same time.
//   page 0   It erases its block first, and the base die lets only some planes erase at a time (WRCFG, 16 after a reset); one more would wait there for a
//            whole erase and end behind the window. So no more than cfg_erases of them are under way.
//   lane     Each lane has one page on its way from HBM and one on its way to the flash, and 8 words of 256 bytes between them. The four lanes share the
//            128 wires up the strip, a beat of 64 bytes at a time; the places at the far end (two addresses, two beats a lane) are counted here.
//            As long as a page of the window waits for words, soon asks chan_mem for places at the HBM port even if the strip could use them all.
//   answer   What the page was for stands in a memory with a line per plane. No room (4) and too hot (9) are no errors: the page is sent again later.
//            Every other status is reported.
`default_nettype none
module chan_dma_wr #(
    parameter int A_W     = 25,
    parameter int BLK_LG  = 10,
    parameter int BANK_LG = 5,
    parameter int WAIT_LG = 10,                 // cycles without a new page after the flash had no room or was too hot
    localparam int PL_LG  = BANK_LG + 2,
    localparam int RW_W   = 22 - BANK_LG,       // page of a lane without its plane
    localparam int P_W    = 1 + 8 + RW_W + A_W  // line of a plane: {window, times sent again, page, word}
) (
    input  wire              clk,
    input  wire              rst_n,
    input  wire  [7:0]       share,
    input  wire  [7:0]       cfg_open,
    input  wire  [7:0]       cfg_erases,
    input  wire              win_ok, win_ok0,   // the window is open for a program; for an erase and a program
    // runs of the two contexts, [1] in the window
    input  wire  [1:0]       ru_v,
    input  wire  [1:0][21:0] ru_page,
    input  wire  [1:0][1:0]  ru_lane,
    input  wire  [1:0][A_W-1:0] ru_gb,
    output logic [1:0]       ad_v,
    output logic [1:0]       dec, bad,
    // up the strip: 1 address, 4 .. 7 data
    output logic             up_v,
    input  wire              up_r,
    output logic [2:0]       up_k,
    output logic [127:0]     up_d,
    // from the flash end
    input  wire  [3:0]       fr_w, fr_a,        // places given back
    input  wire              an_v,              // answer, at most one in 4 cycles
    input  wire  [1:0]       an_lane,
    input  wire  [4:0]       an_bank,
    input  wire  [3:0]       an_code,
    output logic             er_v,
    input  wire              er_r,
    output logic [21:0]      er_page,
    output logic [1:0]       er_lane,
    output logic [3:0]       er_code,
    // words from HBM
    output logic [3:0]       rq_v,
    input  wire  [3:0]       rq_r,
    output logic [3:0][A_W-1:0] rq_a,
    output logic             soon,
    input  wire  [3:0]       here,              // a word for this lane has come into the buffer ...
    output logic [3:0][2:0]  wa,                // ... at this place
    output logic             bf_v,              // a beat out of the buffer: it stands at bf_d from the next cycle on, until the next one is read
    input  wire              bf_r,
    output logic [6:0]       bf_a,              // {lane, word, quarter}
    output logic             bf_hold,           // it is still needed
    input  wire  [511:0]     bf_d,
    // memory with a line per plane, 1 cycle
    output logic             p_we,
    output logic [PL_LG-1:0] p_wa,
    output logic [P_W-1:0]   p_wd,
    output logic             p_re,
    output logic [PL_LG-1:0] p_ra,
    input  wire  [P_W-1:0]   p_rd
);
    typedef struct packed {logic win; logic [7:0] rep; logic [RW_W-1:0] row; logic [A_W-1:0] word;} line_t;
    localparam int NP = 1 << PL_LG;
    // ------------------------------------------------------------- pages start
    logic [NP-1:0]      busy, again;            // a page is under way or waits to be sent again; the second
    logic [PL_LG-1:0]   scan, c_pl;
    logic [7:0]         n_open, n_era, n_again, n_free, lim;       // pages without an answer, those that erase, waiting to be sent again, those with win = 0
    logic [WAIT_LG-1:0] pause;
    logic               m_low, m_open, m_era;   // fewer than share allows; than cfg_open; than cfg_erases
    typedef enum logic [2:0] {PICK, READ, LINE, CHECK, GO, REST} st_t;
    st_t                st;
    logic [1:0]         src;                    // 0, 1: context; 2: one that was sent before
    logic               c_old, c_first, c_free, c_time, start;
    line_t              c;
    logic [3:0]         l_free;                 // lanes that can take a page
    logic               a_rd, a_ok, a_more, a_first;       // answers: they need the line of the plane; a page has ended; it is sent again; a page 0
    logic [PL_LG-1:0]   a_pl;
    assign c_first = c.row[BLK_LG-1:0] == '0;
    assign start   = st == GO && c_free && c_time;
    assign ad_v    = {start && !c_old && c.win, start && !c_old && !c.win};
    assign p_re    = a_rd || st == READ;
    assign p_ra    = a_rd ? a_pl : c_pl;
    assign p_we    = start;
    assign p_wa    = c_pl;
    assign p_wd    = c;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st      <= PICK;
            src     <= '0;
            scan    <= '0;
            busy    <= '0;
            again   <= '0;
            n_open  <= '0;
            n_era   <= '0;
            n_again <= '0;
            n_free  <= '0;
            pause   <= '0;
            lim     <= '0;
            {m_low, m_open, m_era} <= '0;
        end else begin
            lim    <= 8'((9'(share) + 9'd1) >> 1);
            m_low  <= n_free < lim;
            m_open <= n_open < cfg_open;
            m_era  <= n_era < cfg_erases;
            unique case (st)
                PICK: begin
                    if (src == 2'd2) begin
                        scan <= scan + 1'b1;
                        if (again[scan]) st <= READ;
                    end else if (src != 2'd3 && ru_v[src[0]] && pause == '0) st <= CHECK;
                    if (src == 2'd2 ? !again[scan] : !ru_v[src[0]] || pause != '0) src <= src == 2'd2 ? '0 : src + 1'b1;
                end
                READ:    if (!a_rd) st <= LINE;
                LINE:    st <= CHECK;
                CHECK:   st <= GO;
                GO:      st <= REST;
                default: begin st <= PICK; src <= src == 2'd2 ? '0 : src + 1'b1; end
            endcase
            if (start) begin
                busy[c_pl]  <= 1'b1;
                again[c_pl] <= 1'b0;
            end
            if (a_ok)   busy[a_pl]  <= 1'b0;
            if (a_more) again[a_pl] <= 1'b1;
            n_open  <= n_open + 8'(start) - 8'(a_ok || a_more);
            n_era   <= n_era + 8'(start && c_first) - 8'((a_ok || a_more) && a_first);
            n_again <= n_again + 8'(a_more) - 8'(start && c_old);
            n_free  <= n_free + 8'(start && !c_old && !c.win) - 8'(dec[0]);
            pause   <= a_more ? '1 : pause != '0 ? pause - 1'b1 : '0;
        end
    always_ff @(posedge clk) begin
        if (st == PICK) begin
            c_old <= src == 2'd2;
            c_pl  <= src == 2'd2 ? scan : {ru_page[src[0]][BANK_LG-1:0], ru_lane[src[0]]};
            c     <= '{win: src[0], rep: '0, row: ru_page[src[0]][21:BANK_LG], word: ru_gb[src[0]] + A_W'({ru_lane[src[0]], 4'd0})};
        end
        if (st == LINE) c <= '{win: p_rd[P_W-1], rep: p_rd[P_W-2 -: 8] + 8'd1, row: p_rd[A_W +: RW_W], word: p_rd[A_W-1:0]};
        c_free <= (c_old || !busy[c_pl]) && l_free[c_pl[1:0]];
        c_time <= m_open && (m_era || !c_first) && pause == '0 && (c.win ? (c_first ? win_ok0 : win_ok) : share != '0 && (c_old || m_low));
    end

    // ------------------------------------------------------------- answers
    typedef enum logic [1:0] {A_READ, A_LINE, A_DO} at_t;
    at_t          as;
    logic         q_v, q_get, room, repeat_;
    logic [1:0]   q_lane;
    logic [4:0]   q_bank;
    logic [3:0]   q_code;
    line_t        a;
    logic         a_on;                         // the plane has a page under way; else it is an answer from before a reset
    eng_fifo #(.W(11), .LG(3)) u_an (.clk, .rst_n, .i_valid(an_v), .i_ready(room), .i_data({an_lane, an_bank, an_code}), .o_valid(q_v), .o_ready(q_get), .o_data({q_lane, q_bank, q_code}));
    assign a_pl    = {q_bank[BANK_LG-1:0], q_lane};
    assign a_first = a.row[BLK_LG-1:0] == '0;
    assign a_rd    = as == A_READ && q_v;
    assign repeat_ = (q_code == 4'd4 || q_code == 4'd9) && a.rep != '1;
    assign er_v    = as == A_DO && a_on && q_code != '0 && !repeat_;
    assign q_get   = as == A_DO && (!er_v || er_r);
    assign a_ok    = q_get && a_on && !repeat_;
    assign a_more  = q_get && a_on && repeat_;
    assign dec     = {a_ok && a.win, a_ok && !a.win};
    assign bad     = {er_v && er_r && a.win, er_v && er_r && !a.win};
    assign er_page = {a.row, a_pl[PL_LG-1:2]};
    assign er_lane = a_pl[1:0];
    assign er_code = q_code;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)     as <= A_READ;
        else unique case (as)
            A_READ:  if (q_v) as <= A_LINE;
            A_LINE:  as <= A_DO;
            default: if (q_get) as <= A_READ;
        endcase
    always_ff @(posedge clk) if (as == A_LINE) begin
        a    <= p_rd;
        a_on <= busy[a_pl] && !again[a_pl];
    end

    // ------------------------------------------------------------- lanes
    logic [3:0]              f_on, j_v, s_on, put;      // words are asked for; a page waits for its address to leave; its beats leave
    logic [3:0]              f_win, miss;       // a page of a window is among those whose words are on their way; some of them have not come yet
    logic [3:0][BANK_LG-1:0] j_bank;
    logic [3:0][RW_W-1:0]    j_row;
    logic [3:0][3:0]         f_n, used, have;   // words asked for, places taken in the buffer, words that stand there
    logic [3:0][A_W-1:0]     f_w;               // next one to ask for
    logic [3:0][2:0]         ra;                // word that leaves
    logic [3:0][5:0]         s_b;               // beat
    logic [3:0][1:0]         t_a, t_w;          // places at the far end
    logic [3:0]              w_a, w_b;          // an address, a beat could leave
    logic                    u_v, pick_a, pick_b;       // a beat stands at the output of the buffer
    logic [1:0]              u_q, u_l, at, l_a, l_b;
    for (genvar p = 0; p < 4; p++) begin : lane
        logic get;                              // the last beat of a word is on its way
        assign l_free[p] = !f_on[p] && !j_v[p];
        assign miss[p]   = f_win[p] && (f_on[p] || used[p] != have[p]);
        assign put[p]    = start && c_pl[1:0] == 2'(p);
        assign rq_v[p]   = f_on[p] && !used[p][3];
        assign rq_a[p]   = f_w[p];
        assign w_a[p]    = j_v[p] && !s_on[p] && t_a[p] != '0 && have[p] != '0;
        assign w_b[p]    = s_on[p] && t_w[p] != '0 && have[p] != '0;
        assign get       = pick_b && l_b == 2'(p) && s_b[p][1:0] == '1;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {f_on[p], j_v[p], s_on[p]} <= '0;
                {f_n[p], used[p], have[p], ra[p], wa[p], s_b[p]} <= '0;
                {t_a[p], t_w[p]} <= {2'd2, 2'd2};
            end else begin
                if (put[p])                  f_on[p] <= 1'b1;
                else if (rq_v[p] && rq_r[p] && f_n[p] == '1) f_on[p] <= 1'b0;
                f_n[p]  <= f_n[p] + 4'(rq_v[p] && rq_r[p]);
                used[p] <= used[p] + 4'(rq_v[p] && rq_r[p]) - 4'(get);
                have[p] <= have[p] + 4'(here[p]) - 4'(get);
                wa[p]   <= wa[p] + 3'(here[p]);
                ra[p]   <= ra[p] + 3'(get);
                if (put[p])                                  j_v[p] <= 1'b1;
                else if (pick_a && l_a == 2'(p))             j_v[p] <= 1'b0;
                if (pick_a && l_a == 2'(p))                  s_on[p] <= 1'b1;
                else if (pick_b && l_b == 2'(p) && s_b[p] == '1) s_on[p] <= 1'b0;
                s_b[p]  <= s_b[p] + 6'(pick_b && l_b == 2'(p));
                t_a[p]  <= t_a[p] + 2'(fr_a[p]) - 2'(pick_a && l_a == 2'(p));
                t_w[p]  <= t_w[p] + 2'(fr_w[p]) - 2'(pick_b && l_b == 2'(p));
            end
        always_ff @(posedge clk) begin
            if (put[p])                    {j_row[p], j_bank[p], f_w[p], f_win[p]} <= {c.row, c_pl[PL_LG-1:2], c.word, c.win || miss[p]};
            else if (rq_v[p] && rq_r[p])   f_w[p] <= f_w[p] + 1'b1;
        end
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) soon <= 1'b0;
        else        soon <= miss != '0;

    // One beat at a time stands at the output of the buffer and leaves in four words. An address goes between two beats, so before the first one of its page.
    logic        ad_v_, ad_now, u_end;          // an address waits; it goes now; the last quarter goes
    logic [1:0]  ad_l;
    logic [21:0] ad_p;
    always_comb begin
        l_a = at; l_b = at;
        for (int i = 3; i >= 0; i--) begin
            if (w_a[at + 2'(i)]) l_a = at + 2'(i);
            if (w_b[at + 2'(i)]) l_b = at + 2'(i);
        end
    end
    assign ad_now  = ad_v_ && (!u_v || u_q == '0);
    assign u_end   = u_v && u_q == '1 && up_r;
    assign pick_a  = w_a != '0 && !ad_v_;
    assign bf_v    = w_b != '0 && (!u_v || u_end);
    assign pick_b  = bf_v && bf_r;
    assign bf_a    = {l_b, ra[l_b], s_b[l_b][1:0]};
    assign bf_hold = u_v && !u_end;
    assign up_v    = ad_now || u_v;
    assign up_k    = ad_now ? 3'd1 : {1'b1, u_l};
    assign up_d    = ad_now ? 128'({ad_l, 14'(ad_p[BANK_LG-1:0]), ad_p, ad_l, 12'd0, 8'd63, 9'd0}) : bf_d[128*u_q +: 128];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            u_v   <= 1'b0;
            u_q   <= '0;
            ad_v_ <= 1'b0;
            at    <= '0;
        end else begin
            ad_v_ <= pick_a || (ad_v_ && !(ad_now && up_r));
            u_v   <= pick_b || (u_v && !u_end);
            u_q   <= u_q + 2'(u_v && !ad_now && up_r);
            if (pick_b) at <= l_b + 1'b1;
        end
    always_ff @(posedge clk) begin
        if (pick_b) u_l <= l_b;
        if (pick_a) {ad_l, ad_p} <= {l_a, j_row[l_a], j_bank[l_a]};
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room:  assert property (@(posedge clk) disable iff (!rst_n) an_v |-> room);
    a_plane: assert property (@(posedge clk) disable iff (!rst_n) start |-> busy[c_pl] == c_old && again[c_pl] == c_old);
    a_count: assert property (@(posedge clk) disable iff (!rst_n) n_open <= 8'(NP) && n_again <= 8'(NP) && n_era <= n_open);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
