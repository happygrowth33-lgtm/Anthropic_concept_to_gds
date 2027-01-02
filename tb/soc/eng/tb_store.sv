// Bench of chan_store alone. What the strip does stands in play.txt (made by test_store.py); the memory behind the store is a plain array.
//
// The strip's last stage holds writes (4 beats) and reads (1 beat) in one FIFO of 16 beats, in the order in which they were sent; a read is sent when the whole row stands
// in the FIFO or behind it, `dep` + `dmin` cycles after the last write of the row at the earliest. So a read may arrive one cycle after the write.
//
// Reference: every write has a number of its own (how often the group has been written); a read must bring the newest one that was sent before it. The memory starts with
// numbers that no write has. A read of the memory brings what stood there when it was taken, with all writes taken before it or in the same cycle, nothing more.
`default_nettype none
module tb_store import eng_pkg::*; ();
    logic              clk = 1'b0, rst_n = 1'b0;
    logic [GD_W:0]     cfg_gd;
    logic [24:0]       base;
    logic              pw_valid, pw_ready, pr_valid, pr_ready, pd_valid, cw_valid, cw_ready, cr_valid, cr_ready, cd_valid, ev_fill;
    logic [PS_W-1:0]   pw_addr, pr_addr;
    logic [511:0]      pw_data, pd_data;
    logic [24:0]       cw_addr, cr_addr;
    logic [2047:0]     cw_data, cd_data;
    always #500 clk = !clk;
    chan_store dut (.*);

    function automatic logic [511:0] word(input int a, input int e);               // the number e of group a, all bits used
        logic [63:0] x = {32'(a) * 32'h9E3779B1, 32'(e) * 32'h85EBCA77 ^ 32'(a)} ^ 64'h5851F42D4C957F2D;
        for (int i = 0; i < 8; i++) begin
            x = x * 64'h5851F42D4C957F2D + 64'h14057B7EF767814F;
            word[64*i +: 64] = x ^ x >> 29;
        end
    endfunction

    // ---------------------------------------------------------------- the play
    typedef struct packed { int op, addr, dep, after; } line_t;                     // op 0 write, 1 read; dep: line that must have been sent dmin cycles ago (-1 none); after: answers that must have come
    line_t             play [$];
    longint            sent_at [$];
    string             work;
    int                gd, dmin, seed, gap, wrun, rrun, wstop, rstop, latency, spread, eat, n_play, at;
    longint            now, moved;
    int                wrong, n_w, n_r, n_cw, n_cr, n_fill, n_ww, n_rw, n_pd, out;
    int                number [int];                                                // of each group: writes sent so far
    logic [511:0]      want [$];
    int                want_a [$];
    typedef struct packed { logic wr; int a; logic [511:0] d; } beat_t;
    beat_t             ff [$];
    int                beats;                                                       // in the FIFO
    function automatic void bad(input string s);
        wrong++;
        if (wrong < 20) $display("WRONG %0d: %s", now, s);
    endfunction
    int                fid, gone, wait_n, freed;
    initial begin
        line_t l;
        if (!$value$plusargs("work=%s", work)) $fatal(1, "no work");
        if (!$value$plusargs("gd=%d", gd)) gd = 4;
        if (!$value$plusargs("dmin=%d", dmin)) dmin = 0;
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("gap=%d", gap)) gap = 0;                               // of 1000 cycles in which the strip sends nothing
        if (!$value$plusargs("wrun=%d", wrun)) wrun = 1000;                         // of 1000 cycles in which the memory takes a write
        if (!$value$plusargs("rrun=%d", rrun)) rrun = 1000;
        if (!$value$plusargs("wstop=%d", wstop)) wstop = 0;                         // now and then it takes no write for so long
        if (!$value$plusargs("rstop=%d", rstop)) rstop = 0;
        if (!$value$plusargs("lat=%d", latency)) latency = 60;
        if (!$value$plusargs("spread=%d", spread)) spread = 40;
        if (!$value$plusargs("eat=%d", eat)) eat = 4;                               // cycles for a word in the adder
        void'($urandom(seed));
        fid = $fopen({work, "/play.txt"}, "r");
        while ($fscanf(fid, "%d %d %d %d", l.op, l.addr, l.dep, l.after) == 4) begin play.push_back(l); sent_at.push_back(-1); end
        $fclose(fid);
        n_play = play.size();
        cfg_gd = (GD_W+1)'(gd);
        base   = 25'(seed * 32'h1234567) & 25'h1FF_FFF0;
        #5200 rst_n = 1'b1;
    end

    // ---------------------------------------------------------------- the strip
    logic              h_v = 1'b0, h_wr;                                            // the oldest one in the FIFO
    int                h_a;
    logic [511:0]      h_d;
    assign pw_valid = h_v && h_wr;
    assign pr_valid = h_v && !h_wr;
    assign pw_addr  = pw_valid ? PS_W'(h_a) : 'x;
    assign pw_data  = pw_valid ? h_d : 'x;
    assign pr_addr  = pr_valid ? PS_W'(h_a) : 'x;
    always @(posedge clk) if (rst_n) begin
        automatic line_t l;
        automatic int    a, e;
        now <= now + 1;
        // what the store has taken
        if (pw_valid && pw_ready || pr_valid && pr_ready) begin
            moved <= now;
            void'(ff.pop_front());
            if (h_wr) beats -= 4; else beats -= 1;
        end
        // what is sent
        if (at < n_play && int'($urandom_range(999)) >= gap) begin
            l = play[at];
            if (l.after <= n_pd && (l.dep < 0 || sent_at[l.dep] >= 0 && now >= sent_at[l.dep] + longint'(dmin)) && beats + (l.op == 0 ? 4 : 1) <= 16 && (l.op == 0 || out < 32) && now >= longint'(wait_n)) begin
                sent_at[at] = now;
                a = l.addr;
                if (l.op == 0) begin
                    e = (number.exists(a) ? number[a] : 0) + 1;
                    number[a] = e;
                    ff.push_back('{1'b1, a, word(a, e)});
                    beats += 4;
                    n_w++;
                    if (a % 4 == 0) n_ww++;
                    wait_n <= int'(now) + 4;                                        // four beats on the wires
                end else begin
                    if (!number.exists(a)) $fatal(1, "bench: read of a group that nobody has written");
                    ff.push_back('{1'b0, a, '0});
                    want.push_back(word(a, number[a]));
                    want_a.push_back(a);
                    beats += 1;
                    n_r++;
                    out++;
                    if (a % 4 == 0) n_rw++;
                end
                at++;
                moved <= now;
            end
        end
        h_v <= ff.size() != 0;
        if (ff.size() != 0) begin h_wr <= ff[0].wr; h_a <= ff[0].a; h_d <= ff[0].d; end
        // answers
        if (pd_valid) begin
            moved <= now;
            n_pd++;
            if (want.size() == 0) bad("a word that nobody asked for");
            else begin
                automatic logic [511:0] w = want.pop_front();
                automatic int           q = want_a.pop_front();
                if (pd_data !== w) begin
                    automatic int k = -1;
                    for (int i = 0; i < number[q]; i++) if (pd_data === word(q, i)) k = i;
                    bad($sformatf("read %0d, layer %0d row %0d group %0d: %s", n_pd, q >> (ID_W + GD_W), q >> GD_W & (1 << ID_W) - 1, q & 15,
                                  k == 0 ? "what stood in HBM before the first write" : k > 0 ? $sformatf("write %0d instead of %0d", k, number[q]) : "numbers that nobody has written here"));
                end
            end
        end
        // the adder takes a word in `eat` cycles
        if (gone < n_pd) begin
            if (freed + 1 >= eat) begin freed = 0; gone++; out--; end else freed++;
        end
        if (ev_fill) n_fill++;
    end

    // ---------------------------------------------------------------- the memory
    logic [2047:0]     m [int];
    typedef struct packed { longint t; logic [2047:0] d; } back_t;
    back_t             back [$];
    longint            w_shut, r_shut, last;
    function automatic logic [2047:0] old(input int a);
        for (int i = 0; i < 4; i++) old[512*i +: 512] = word(a - int'(base) << 2 | i, 0);
    endfunction
    always @(posedge clk) begin
        cd_valid <= 1'b0;
        cd_data  <= 'x;
        if (!rst_n) begin
            cw_ready <= 1'b0;
            cr_ready <= 1'b0;
        end else begin
            automatic back_t b;
            if (cw_valid && cw_ready) begin
                m[int'(cw_addr)] = cw_data;
                n_cw++;
                if (cw_addr < base || int'(cw_addr) >= int'(base) + (1 << PS_W - 2)) bad($sformatf("write outside of the store, word %h", cw_addr));
            end
            if (cr_valid && cr_ready) begin
                n_cr++;
                if (cr_addr < base || int'(cr_addr) >= int'(base) + (1 << PS_W - 2)) bad($sformatf("read outside of the store, word %h", cr_addr));
                b.d = m.exists(int'(cr_addr)) ? m[int'(cr_addr)] : old(int'(cr_addr));
                b.t = now + longint'(latency) + longint'($urandom_range(spread));
                if (b.t <= last) b.t = last + 1;
                last = b.t;
                back.push_back(b);
                if (back.size() > 32) bad("more than 32 reads under way");
            end
            if (back.size() != 0 && back[0].t <= now) begin
                b = back.pop_front();
                cd_valid <= 1'b1;
                cd_data  <= b.d;
            end
            if (wstop != 0 && now > w_shut && $urandom_range(255) == 0) w_shut = now + longint'($urandom_range(wstop, 1));
            if (rstop != 0 && now > r_shut && $urandom_range(255) == 0) r_shut = now + longint'($urandom_range(rstop, 1));
            cw_ready <= now >= w_shut && int'($urandom_range(999)) < wrun;
            cr_ready <= now >= r_shut && int'($urandom_range(999)) < rrun;
        end
    end

    // ---------------------------------------------------------------- the wires stay as they are until they are taken
    logic              o_cw, o_cr;
    logic [24:0]       o_cwa, o_cra;
    logic [2047:0]     o_cwd;
    always @(posedge clk) begin
        o_cw  <= rst_n && cw_valid && !cw_ready;
        o_cr  <= rst_n && cr_valid && !cr_ready;
        o_cwa <= cw_addr;
        o_cwd <= cw_data;
        o_cra <= cr_addr;
        if (rst_n && o_cw && (!cw_valid || cw_addr != o_cwa || cw_data !== o_cwd)) bad("a write changes while it waits");
        if (rst_n && o_cr && (!cr_valid || cr_addr != o_cra)) bad("a read changes while it waits");
    end

    // ---------------------------------------------------------------- end
    always @(posedge clk) if (rst_n) begin
        if (at == n_play && ff.size() == 0 && want.size() == 0 && now > moved + 3000) begin
            // everything has gone out: words with all their groups cost one place of HBM each way
            if (n_cr != n_rw + n_fill) bad($sformatf("%0d reads of HBM for %0d words of rows and %0d fills", n_cr, n_rw, n_fill));
            // a word that had to leave once never gets complete in a line again: it goes out filled up every time, so its last write is one of the fills
            if (n_cw < n_ww || n_cw > n_ww + n_fill) bad($sformatf("%0d writes to HBM for %0d words of rows and %0d fills", n_cw, n_ww, n_fill));
            $display("COUNT groups written %0d read %0d, HBM words written %0d read %0d, filled up %0d, cycles %0d", n_w, n_r, n_cw, n_cr, n_fill, moved);
            if (wrong == 0) $display("END good"); else $display("END WRONG");
            $finish;
        end
        if (now > moved + 40000) begin
            bad($sformatf("nothing moves: %0d of %0d sent, %0d answers missing, HBM reads %0d writes %0d", at, n_play, want.size(), n_cr, n_cw));
            $display("END WRONG");
            $finish;
        end
    end
endmodule
`default_nettype wire
