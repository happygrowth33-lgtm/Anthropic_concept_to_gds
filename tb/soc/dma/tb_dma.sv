// tb_dma: one channel strip with its DMA between a model of the flash channel and a model of its HBM port.
//
// Everything that happens comes from files in +work=<dir>, everything that was seen goes to files there; ref_dma.py writes the first and judges the second.
//   cmds.txt    <not before> <after command, -1: none, -2: all before it> <tag> <win> <list> <write> <page of the channel> <word> <count>     tag 256: a reset;
//               not before: cycle, or -n: when n words of the weights have come
//   parts.txt   <kind> <first page of a lane> <1: nobody wants it, known before it comes>    the stream of weights
//   win.txt     <opens> <planned end> <really shut>    cycles since the start; or -n words of the weights, and how long from then on
//   lost.txt, pfail.txt   see dma_flash.sv          hbm.txt   see dma_hbm.sv
// Checked here: the words that reach the staging are those of the flash, in order; rules of the handshakes; nobody waits for ever.
`default_nettype none
`ifndef DMA_BEH
`ifndef OLD_STRIP
`ifndef NO_PORT
`define HAS_PORT                                         // the DMA is there and can be watched
`endif
`endif
`endif
`define STAGE u_dut.u_strip.u_mid.u_stage
module tb_dma import eng_pkg::*, dma_tb_pkg::*; #(
    parameter int PL_LG   = 5,                  // planes of the channel
    parameter int BLK_LG  = 3,
    parameter int SLOT_LG = 6,
    parameter int ROWS    = 4,
    parameter int HA_W    = 13,
    parameter int PART_LG = 5
);
    /* verilator lint_off SYNCASYNCNET */
    logic clk = 1'b0, rst_n = 1'b1;             // the reset has to fall once: registers start with anything, those of the reset itself as well
    /* verilator lint_on SYNCASYNCNET */
    always #2 clk = !clk;
    initial #1 rst_n = 1'b0;
    string dir;
    int    fo;
`ifdef FAULTS
    initial if (!$value$plusargs("fault=%d", dma_fault::f)) dma_fault::f = 0;     // one of the planted faults of mutate.py
`endif
    int    a_ [string];
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction

    // ------------------------------------------------------------ device under test
    logic                cm_v;
    logic [1:0]          cm_op;
    logic [CM_W-1:0]     cm_d;
    logic [EV_W-1:0]     ev;
    logic                cp_valid, cp_ready, dn_valid, er_valid, win_open;
    logic [75:0]         cp_d;                  // {tag 8, win, list, write, page 22, lane 2, word 25, count 16}
    logic [7:0]          dn_tag, share;
    logic [3:0]          dn_err, er_code;
    logic [21:0]         er_page;
    logic [1:0]          er_lane;
    logic [15:0]         win_close_in;
    logic [15:0]         cfg_t_prog, cfg_t_erase, cfg_t_read;      // units of 64 cycles
    logic [7:0]          cfg_open, cfg_erases;
    logic [24:0]         cfg_lo, cfg_hi;
    logic [HA_W:0]       cfg_ring;
    logic [1:0][5:0]     cfg_grps, cfg_pad;
    logic [1:0][6:0]     cfg_units;
    logic [1:0][15:0]    cfg_pages;
    logic [3:0]          ar_valid, ar_ready, r_valid, r_ready, b_valid;
    logic [3:0][13:0]    ar_id, r_id;
    logic [3:0][35:0]    ar_addr;
    logic [3:0][7:0]     ar_len;
    logic [3:0][8:0]     ar_user, r_user;
    logic [3:0][511:0]   r_data;
    logic [3:0][25:0]    b;
    logic                hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, st_v;
    logic [24:0]         hw_addr, hr_addr;
    logic [2047:0]       hw_data, hd_data, st_d;
    logic [3:0]          lost_v;
    logic [3:0][25:0]    lost_d;
    logic [3:0]          aw_valid, aw_ready, w_valid, w_ready;
    logic [3:0][66:0]    aw;
    logic [3:0][511:0]   w;
    logic [31:0]         cfg_err;
    logic                link_up;
    dma_dut #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .SLOT_LG(SLOT_LG), .ROWS(ROWS), .HA_W(HA_W), .PART_LG(PART_LG)) u_dut (.*);

    // ------------------------------------------------------------ flash
    logic                dump = 1'b0;
    logic [9:0]          f_viol;
    logic [31:0]         n_sense, n_prog, n_erase, n_w, n_r;
    logic [7:0]          max_plane;
    logic [31:0]         f_tr, f_lat, f_tprog, f_terase;
    logic [9:0]          f_pfail, f_rate, f_retry, f_cecc, f_stall, f_wstall, f_full, h_rate, h_stop, h_wstop;
    logic [19:0]         f_hot, f_link;
    logic [15:0]         f_stop;
    logic [9:0]          f_store;                       // cycles per 1,000 in which words of the store take the wires up
    logic                cu_busy = 0;
    always @(posedge clk) cu_busy <= $urandom_range(999) < 32'(f_store);
    logic                f_keep, f_shuffle, f_half;
    logic [24:0]         f_cap;
    logic [7:0]          f_units, f_mprog, f_merase;
    logic [15:0]         h_lat;
    logic                up;                    // the flash takes commands
    longint              t_now = 0;
    always @(negedge clk) t_now = now;
`ifdef REAL_BASE
    dma_base #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_flash (.clk, .up, .cfg_tr(f_tr), .cfg_tprog(f_tprog), .cfg_terase(f_terase), .cfg_rate(f_rate), .cfg_keep(f_keep),
        .cfg_max_units(f_units), .cfg_max_prog(f_mprog), .cfg_max_erase(f_merase), .cfg_pfail_pm(f_pfail), .cfg_shift_pm(f_retry), .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid, .r_ready, .r_id, .r_data, .r_user, .aw_valid, .aw_ready, .aw, .w_valid, .w_ready, .w, .b_valid, .b_d(b));
    assign {f_viol, n_sense, n_prog, n_erase, max_plane} = '0;
`else
    assign up = 1'b1;
    dma_flash #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_flash (.clk, .rst_n, .t_now, .cfg_half(f_half), .cfg_tr(f_tr), .cfg_lat(f_lat), .cfg_tprog(f_tprog), .cfg_terase(f_terase), .cfg_rate(f_rate), .cfg_shuffle(f_shuffle),
        .cfg_retry_pm(f_retry), .cfg_cecc_pm(f_cecc), .cfg_stall_pm(f_stall), .cfg_wstall_pm(f_wstall), .cfg_full_pm(f_full), .cfg_hot_ppm(f_hot), .cfg_link_ppm(f_link), .cfg_stop(f_stop), .cfg_keep(f_keep), .cfg_cap(f_cap),
        .cfg_max_units(f_units), .cfg_max_prog(f_mprog), .cfg_max_erase(f_merase), .dump, .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid, .r_ready, .r_id, .r_data, .r_user, .aw_valid, .aw_ready, .aw, .w_valid, .w_ready, .w, .b_valid, .b_d(b), .viol(f_viol), .n_sense, .n_prog, .n_erase, .max_plane);
`endif
    dma_hbm u_hbm (.clk, .rst_n, .t_now, .cfg_rate(h_rate), .cfg_lat(h_lat), .cfg_stop_pm(h_stop), .cfg_wstop_pm(h_wstop), .cfg_fair(h_fair), .dump, .w_valid(hw_valid), .w_ready(hw_ready), .w_addr(hw_addr), .w_data(hw_data),
        .r_valid(hr_valid), .r_ready(hr_ready), .r_addr(hr_addr), .d_valid(hd_valid), .d_data(hd_data), .n_w, .n_r, .most(h_most));
    logic [15:0]         h_fair;
    int                  h_most;

    // ------------------------------------------------------------ files
    typedef struct {longint at; int after, tag, win, list, write, page, word, count; bit sent, done;} cmd_t;
    typedef struct {int kind, page, nil;} part_t;
    cmd_t   cmds [$];
    part_t  parts [$];
    longint wo [$], wc [$], ws [$];
    bit     img;                                // the weights lie in the flash as copies of HBM words that nobody has written, from img_word on
    int     img_page, img_word;
    function automatic logic [511:0] was(input int pg, input int bt);
        return img ? fill(1, 32'(img_word * 4 + (pg - img_page) * 64 + bt)) : fill(0, 32'(pg * 64 + bt));
    endfunction
    int     limit, er_max, n_er = 0;            // the run is given up after so many cycles without an answer, or so many lost pages
    int     progress;                           // a line on the screen every so many cycles
    int     rows;                               // tokens with up to so many rows want the parts, so the tiles work and the ring in HBM is read; 0: nobody wants any part
    int     lots, n_lot = 0, n_q = 0;           // lots of tokens for every part: each reads it out of the ring again, while nothing comes from the flash; given for this one; all
    int     shake, p_after, tk_after;           // shake: chance per 1,000 cycles that the firmware sets another share; the weights start, and get their tokens, when so many commands have their answer
    initial begin
        automatic int f, k, p, n;
        automatic longint x, y, z;
        automatic cmd_t c;
        if (!$value$plusargs("work=%s", dir)) dir = ".";
        void'($urandom(arg("seed", 1)));
        f_tr = arg("tr", 300); f_lat = arg("lat", 40); f_tprog = arg("tprog", 2000); f_terase = arg("terase", 5000); f_rate = 10'(arg("rate", 192));
        f_shuffle = arg("shuffle", 0) != 0; f_retry = 10'(arg("retry", 0)); f_cecc = 10'(arg("cecc", 0)); f_stall = 10'(arg("stall", 0)); f_wstall = 10'(arg("wstall", 0));
        f_full = 10'(arg("full", 0)); f_hot = 20'(arg("hot", 0)); f_link = 20'(arg("link", 0)); f_stop = 16'(arg("stop", 0)); f_store = 10'(arg("store", 0)); f_half = arg("half", 0) != 0; cfg_err = 32'(arg("err", 0)); f_pfail = 10'(arg("pfail", 0));
        p_after = arg("parts_after", 0); tk_after = arg("tokens_after", 0); img = arg("img", 0) != 0; img_page = arg("img_page", 0); img_word = arg("img_word", 0);
        f_keep = arg("keep", 1) != 0; f_cap = 25'(arg("cap", 1 << 24));
        f_units = 8'(arg("units", 64)); f_mprog = 8'(arg("mprog", 128)); f_merase = 8'(arg("merase", 16));
        h_rate = 10'(arg("hrate", 205)); h_lat = 16'(arg("hlat", 100)); h_fair = 16'(arg("hfair", 0)); h_stop = 10'(arg("hstop", 0)); h_wstop = 10'(arg("wstop", 0));
        share = 8'(arg("share", 16)); shake = arg("shake", 0); cfg_t_prog = 16'(arg("t_prog", (int'(f_tprog + f_tr) + 3000) / 64 + 1)); cfg_t_erase = 16'(arg("t_erase", int'(f_terase) / 64 + 1)); cfg_t_read = 16'(arg("t_read", 0));
        cfg_open = 8'(arg("open", 64)); cfg_erases = 8'(arg("erases", 16)); cfg_lo = 25'(arg("lo", 1 << HA_W)); cfg_hi = 25'(arg("hi", 18_874_368));
        cfg_ring = (HA_W+1)'(arg("ring", 4320)); limit = arg("limit", 200_000); er_max = arg("er_max", 5000); progress = arg("progress", 0); rows = arg("rows", 0); lots = arg("lots", 1);
        cfg_grps = {6'(arg("grps1", 16)), 6'(arg("grps0", 20))}; cfg_units = {7'(arg("units1", 5)), 7'(arg("units0", 8))};
        cfg_pad = {6'(arg("pad1", 48)), 6'(arg("pad0", 32))}; cfg_pages = {16'(arg("pages1", 12)), 16'(arg("pages0", 23))};
        fo = $fopen({dir, "/seen.out"}, "w");
        f = $fopen({dir, "/cmds.txt"}, "r");
        if (f != 0) begin
            while ($fscanf(f, "%d %d %d %d %d %d %d %d %d", x, c.after, c.tag, c.win, c.list, c.write, c.page, c.word, c.count) == 9) begin
                c.at = x; c.sent = 0; c.done = 0;
                cmds.push_back(c);
            end
            $fclose(f);
        end
        f = $fopen({dir, "/parts.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d %d", k, p, n) == 3) parts.push_back('{k, p, n}); $fclose(f); end
        f = $fopen({dir, "/win.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d %d", x, y, z) == 3) begin wo.push_back(x); wc.push_back(y); ws.push_back(z); end $fclose(f); end
        repeat (20) @(posedge clk);
        while (!up) @(posedge clk);
        @(negedge clk) rst_n = 1'b1;
    end

    // ------------------------------------------------------------ commands, windows, weights: inputs change away from the clock edge
    longint now = 0, still = 0;
    int     at_cmd = 0, first_open = 0, n_pt = 0, n_tk = 0, n_known = 0, n_come = 0, pt_free = 1 << PT_LG, tk_free = 1 << TK_LG, resetting = 0, fresh = 0, ending = 0;
    longint n_words = 0, t_first = 0, t_last = 0, asked = 0, most_asked = 0;       // beats that the flash owes
    int     bad_words = 0, open_n = 0;
    int     by_tag [256];
    logic [31:0] wq [$];                        // first page and beat of the words that the staging must see next: {page of a lane, beat} of every page
    int     w_beat = 0;
    logic   idle;
    logic [NQ-1:0] lot = '0;                    // lots of a down part whose results are not all in the store
    logic [2047:0] want;
    logic [15:0]   left;
    initial begin
        /* verilator unroll_disable */ for (int i = 0; i < 256; i++) by_tag[i] = -1;
        cp_valid = 1'b0; cp_d = '0; cm_v = 1'b0; cm_op = '0; cm_d = '0; win_open = 1'b0; win_close_in = '0;
    end
    assign idle = at_cmd == cmds.size() && first_open == cmds.size() && n_pt == parts.size() && n_come == parts.size() && (rows == 0 || n_tk == parts.size() && lot == '0);

    // what was seen at this edge
    logic cp_go;
    always @(posedge clk) if (rst_n || resetting != 0) begin
        now++;
        cp_go <= cp_valid && cp_ready;
        if (rst_n) begin
            if (cp_valid && cp_ready) begin
                $fwrite(fo, "S %0d %0d\n", at_cmd, now);
                cmds[at_cmd].sent = 1;
                if (by_tag[cp_d[75:68]] >= 0) begin $display("tag %0d is given twice by the bench", cp_d[75:68]); $finish; end
                by_tag[cp_d[75:68]] = at_cmd;
                at_cmd++;
                still = 0;
            end
            if (er_valid) begin $fwrite(fo, "E %0d %0d %0d\n", {er_page, er_lane}, er_code, now); n_er++; end
`ifdef HAS_PORT
            if (u_dut.begun) $fwrite(fo, "B %0d %0d %0d\n", u_dut.begun_d[23:0], now, u_dut.begun_d[24]);      // a page has begun, with its window
`endif
            if (dn_valid) begin
                $fwrite(fo, "D %0d %0d %0d\n", by_tag[dn_tag], dn_err, now);
                if (by_tag[dn_tag] >= 0) begin cmds[by_tag[dn_tag]].done = 1; by_tag[dn_tag] = -1; end
                still = 0;
            end
            for (int p = 0; p < 4; p++) begin
                if (lost_v[p]) $fwrite(fo, "L %0d %0d %0d\n", {lost_d[p][21:0], 2'(p)}, lost_d[p][25:22], now);        // a lane gives a page up, for whomever
                if (b_valid[p] || (ar_valid[p] && ar_ready[p])) still = 0;
                asked += (ar_valid[p] && ar_ready[p] ? 64 : 0) - (r_valid[p] && r_ready[p] ? 1 : 0);
            end
            if (asked > most_asked) most_asked = asked;
            if (ev[EV_PT]) begin pt_free++; n_known++; end
            if (ev[EV_TK]) tk_free++;
            if (ev[EV_PART]) n_come++;
            lot &= ~ev[EV_DOWN +: NQ];
            if (hd_valid) still = 0;
            if (st_v) begin                     // a word goes into the staging
                if (wq.size() == 0) begin
                    if (bad_words == 0) $display("%0d: a word for the staging that nobody asked for", now);
                    bad_words++;
                end else begin
                    for (int l = 0; l < 4; l++) want[512*l +: 512] = was(int'({wq[0][21:0], 2'(l)}), w_beat);
`ifndef REAL_BASE
                    for (int l = 0; l < 4; l++) if (u_flash.lost.exists(int'({wq[0][21:0], 2'(l)}))) want[512*l +: 512] = st_d[512*l +: 512];     // cannot be read: whatever comes
`endif
                    if (st_d != want) begin
                        if (bad_words == 0) $display("%0d: wrong word for the staging, page %0d beat %0d\n  got  %h\n  want %h", now, wq[0], w_beat, st_d, want);
                        bad_words++;
                    end
                    if (n_words == 0) t_first = now;
                    t_last = now;
                    n_words++;
                    if (w_beat == 63) begin w_beat = 0; void'(wq.pop_front()); end else w_beat++;
                end
            end
            still++;
            if (progress != 0 && now % longint'(progress) == 0) begin $display("%0d: commands %0d given, %0d answered, words of weights %0d", now, at_cmd, first_open, n_words); $fflush; end
            if (still > longint'(limit) || bad_words > 20 || n_er > er_max) begin
                $fwrite(fo, "X %0d\n", now);
                $display("%0d: stuck: commands %0d of %0d given, first open one %0d, parts %0d of %0d", now, at_cmd, cmds.size(), first_open, n_come, parts.size());
`ifndef REAL_BASE
                u_flash.show();
`endif
`ifdef DMA_BEH
                u_dut.u_dma.show();
`else
                $display("  staging: state %0d, parts ordered %0d, at the stream %0d, freed %0d, group %0d, beats left %0d, word %0d ready %0d, tokens there %0d, ring %0d to %0d, HBM side %0d, waits %0d",
                    `STAGE.ss, `STAGE.a_ptr, `STAGE.s_ptr, `STAGE.f_ptr, `STAGE.s_grp, `STAGE.s_cnt, `STAGE.i_valid, `STAGE.i_ready, `STAGE.p_rdy[`STAGE.s_i], `STAGE.ring_rp, `STAGE.ring_wp, `STAGE.rs, `STAGE.fr_wait);
                $display("  tokens: %0d sent, places for more %0d, one waits %0d ready %0d for part %0d; by part: ready %h last %h nobody %h stored %h, now %0d fetched %0d", n_tk, tk_free, `STAGE.tk_valid, `STAGE.tk_ready, `STAGE.tk_slot,
                    `STAGE.p_rdy, `STAGE.p_last, `STAGE.p_nil, `STAGE.p_str, `STAGE.p_st[`STAGE.f_i], `STAGE.p_rp[`STAGE.f_i]);
`endif
                finish_up();
            end
        end
    end
    // what comes next
    always @(negedge clk) if (rst_n || resetting != 0) begin
        while (first_open < cmds.size() && cmds[first_open].done) first_open++;
        if (cp_go) cp_valid = 1'b0;
        if (resetting != 0) begin
            resetting--;
            if (resetting == 0) rst_n = 1'b1;
        end else if (fresh < 64) fresh += int'(link_up);        // the reset takes some cycles along the strip, and the link comes up
        else if (!cp_valid && at_cmd < cmds.size() && (cmds[at_cmd].at < 0 ? n_words >= -cmds[at_cmd].at : now >= cmds[at_cmd].at)
                     && (cmds[at_cmd].after == -1 || (cmds[at_cmd].after == -2 ? first_open == at_cmd : cmds[cmds[at_cmd].after].done))) begin
            if (cmds[at_cmd].tag == 256) begin          // reset of the strip and of the channel; what was under way is lost
                rst_n = 1'b0; resetting = 20; fresh = 0; asked = 0;
                $fwrite(fo, "Z %0d %0d\n", at_cmd, now);
                /* verilator unroll_disable */ for (int i = 0; i <= at_cmd; i++) cmds[i].done = 1;
                /* verilator unroll_disable */ for (int i = 0; i < 256; i++) by_tag[i] = -1;
                at_cmd++;
                n_pt = 0; n_tk = 0; n_lot = 0; n_q = 0; n_known = 0; n_come = 0; pt_free = 1 << PT_LG; tk_free = 1 << TK_LG; wq.delete(); w_beat = 0; lot = '0;       // the parts begin anew
            end else if (by_tag[cmds[at_cmd].tag] < 0) begin
                cp_valid = 1'b1;
                cp_d = {8'(cmds[at_cmd].tag), 1'(cmds[at_cmd].win), 1'(cmds[at_cmd].list), 1'(cmds[at_cmd].write), 24'(cmds[at_cmd].page), 25'(cmds[at_cmd].word), 16'(cmds[at_cmd].count)};
            end
        end
        if (shake != 0 && $urandom_range(999) < 32'(shake)) case ($urandom_range(7))
            0, 1:    share = 8'd0;
            2:       share = 8'd1;
            3:       share = 8'($urandom_range(8, 2));
            4, 5:    share = 8'($urandom_range(64, 9));
            default: share = 8'd255;
        endcase
        // window: the time until its planned end in units of 64 cycles
        if (open_n < wo.size() && wo[open_n] < 0 && n_words >= -wo[open_n]) begin
            wo[open_n] = now; wc[open_n] += now; ws[open_n] += now;
            $fwrite(fo, "W %0d %0d\n", now, ws[open_n]);
        end
        while (open_n < wo.size() && wo[open_n] >= 0 && now >= ws[open_n]) begin open_n++; end
        win_open = open_n < wo.size() && wo[open_n] >= 0 && now >= wo[open_n];
        left = open_n < wo.size() && (wc[open_n] - now) / 64 < 65535 ? 16'((wc[open_n] - now) / 64) : 16'hffff;
        win_close_in = win_open ? left : '0;
        // the stream of weights: first the order for a part, then what becomes of it
        cm_v = 1'b0;
        if (rst_n && fresh == 64 && first_open >= p_after) begin
            if (n_tk < n_known && first_open >= tk_after && tk_free > 0 && (parts[n_tk].nil != 0 || n_come > n_tk) && !lot[Q_W'(n_q)]) begin        // never before the part is known, as in eng_lots
                automatic tk_t t = '0;
                automatic logic wish = rows != 0 && (n_lot != 0 || $urandom_range(7) != 0);
                t.kind = 1'(parts[n_tk].kind); t.last = !wish || n_lot == lots - 1; t.part = PN_W'(n_tk);
                if (wish) begin t.tok = (ROW_W+1)'($urandom_range(rows, 1)); t.q = Q_W'(n_q); lot[t.q] = t.kind; n_q++; end
                cm_v = 1'b1; cm_op = TK; cm_d = CM_W'(t);
                tk_free--;
                if (t.last) begin n_tk++; n_lot = 0; end else n_lot++;
            end else if (n_pt < parts.size() && pt_free > 0 && n_pt - n_tk < 16) begin
                automatic pt_t t;
                t = '{kind: 1'(parts[n_pt].kind), layer: 2'd0, page: 22'(parts[n_pt].page)};
                cm_v = 1'b1; cm_op = PT; cm_d = CM_W'(t);
                /* verilator unroll_disable */ for (int i = 0; i < int'(cfg_pages[parts[n_pt].kind]); i++) wq.push_back(32'(parts[n_pt].page + i));
                pt_free--; n_pt++;
            end
        end
        if (idle && resetting == 0) begin
            ending++;
            if (ending == 2000) finish_up();
        end else ending = 0;
    end
    logic over = 1'b0;
    task automatic finish_up();
        if (!over) begin
            over = 1'b1;
            $fwrite(fo, "V %0d %0d %0d %0d %0d %0d\n", f_viol, bad_words, n_words, t_first, t_last, wq.size());
            $fwrite(fo, "M %0d\n", (most_asked + 63) / 64);
            $fwrite(fo, "N %0d %0d %0d %0d %0d %0d %0d\n", now, n_sense, n_prog, n_erase, n_w, n_r, max_plane);
`ifdef HAS_PORT
            $fwrite(fo, "K %0d %0d %0d\n", u_dut.ring_rd, u_dut.ring_no, h_most);
`endif
`ifdef REAL_BASE
            $fwrite(fo, "T %0d %0d\n", now, u_flash.u_side.u_nand.now);         // the clock of the core dies at the same moment
`endif
            $fclose(fo);
            dump = !$test$plusargs("nodump");
            repeat (3) @(posedge clk);
            $finish;
        end
    endtask

`ifndef SYNTHESIS
    // handshakes of the device under test
    a_cp: assert property (@(posedge clk) disable iff (!rst_n) !$isunknown({cp_ready, dn_valid, er_valid, ar_valid, aw_valid, hw_valid, hr_valid}));
    a_hw: assert property (@(posedge clk) disable iff (!rst_n) hw_valid && !hw_ready |=> hw_valid && $stable({hw_addr, hw_data}));
    a_hr: assert property (@(posedge clk) disable iff (!rst_n) hr_valid && !hr_ready |=> hr_valid && $stable(hr_addr));
`ifndef DMA_BEH
    // orders of copies out of the flash as they go up the strip. +only_win: all commands have win = 1, so none leaves while the window is shut or has no more than cfg_t_read left;
    // +never_win: all have win = 0, so none leaves while the share is 0. Between the decision and the wires lie some cycles.
    int  shut = 0, zero = 0;
    bit  only_win, never_win;
    initial begin only_win = $test$plusargs("only_win") != 0; never_win = $test$plusargs("never_win") != 0; end
    always @(posedge clk) begin
        shut <= win_open && win_close_in > cfg_t_read ? 0 : shut + 1;
        zero <= share != 0 ? 0 : zero + 1;
    end
    a_win:   assert property (@(posedge clk) disable iff (!rst_n) only_win && u_dut.cu_k == 3'd2 |-> shut < 64);
    a_share: assert property (@(posedge clk) disable iff (!rst_n) never_win && u_dut.cu_k == 3'd2 |-> zero < 64);
`endif
    for (genvar p = 0; p < 4; p++) begin : port
        a_ar: assert property (@(posedge clk) disable iff (!rst_n) ar_valid[p] && !ar_ready[p] |=> ar_valid[p] && $stable({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}));
`ifndef LINK
        a_r:  assert property (@(posedge clk) disable iff (!rst_n) r_valid[p] |-> r_ready[p]);
`endif
    end
`endif
endmodule
`default_nettype wire
