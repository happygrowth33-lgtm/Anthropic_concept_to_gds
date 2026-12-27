// tb_port: chan_mem alone between two random clients and an HBM that stops when it likes. The bench keeps its own memory: a read has to bring what was there
// when HBM took it, writes of the same cycle included, to the client that asked, in its order. +seed, +n: words per client, +mode: 0 mixed, 1 strip nearly full, 2 copies alone.
// port.py builds and runs it, and plants faults.
`default_nettype none
module tb_port;
    localparam int A_W = 25, HAD_W = 24;
    logic clk = 0, rst_n = 0;
    always #0.5 clk = ~clk;
    logic              s_hw_valid = 0, s_hw_ready, s_hr_valid = 0, s_hr_ready, s_hd_valid;              // the strip
    logic              cw_valid = 0, cw_ready, cr_valid = 0, cr_ready, cd_valid, soon = 0;              // the copies; words for a page of a window are missing
    logic              hw_valid, hw_ready = 0, hr_valid, hr_ready = 0, hd_valid = 0;                    // HBM
    logic [HAD_W-1:0]  s_hw_addr = 0, s_hr_addr = 0;
    logic [A_W-1:0]    cw_addr = 0, cr_addr = 0, hw_addr, hr_addr;
    logic [2047:0]     s_hw_data = 0, s_hd_data, cw_data = 0, cd_data, hw_data, hd_data = 0;
    chan_mem #(.A_W(A_W), .HAD_W(HAD_W)) dut (.*);

    int seed, n, mode, p_sw, p_sr, p_cw, p_cr, p_w, p_r, p_d, lat, max_lat;
    logic [63:0] mem [logic [A_W-1:0]];                             // what stands in HBM
    typedef struct {logic [2047:0] d; longint t;} word_t;
    word_t        way [$];                                           // on their way back
    logic [63:0]  want_s [$], want_c [$], tag = 1;
    longint       now = 0;
    int           got_s = 0, got_c = 0, wr_s = 0, wr_c = 0, bad = 0, age_w = 0, age_r = 0, age_s = 0, most_w = 0, most_r = 0, most_s = 0, quiet = 0, same = 0;
    logic         kept = 0;                                          // a copy got the port while words for a window are missing, and there is room for more
    int           n_kept = 0;
    logic         ph, pr;                                            // last cycle: something stood there and was not taken
    logic [A_W-1:0] pa, pb;
    logic [63:0]  pd;
    logic [A_W-1:0] a_s, a_c;

    function automatic int arg(string s, int d);
        int v;
        return $value$plusargs({s, "=%d"}, v) ? v : d;
    endfunction
    function automatic logic yes(int p);                             // p of 1,000
        return $urandom_range(999) < p;
    endfunction
    task automatic fail(string s);
        bad++;
        if (bad < 8) $display("%0d: %s", now, s);
    endtask
    function automatic logic [63:0] at(logic [A_W-1:0] a);
        return mem.exists(a) ? mem[a] : 64'(a) << 32;
    endfunction

    // the clients: what is offered stays until it is taken
    always @(posedge clk) if (rst_n) begin
        if (!s_hw_valid || s_hw_ready) begin s_hw_valid <= yes(p_sw); s_hw_addr <= HAD_W'($urandom_range(63)); s_hw_data <= {32{tag}}; tag = tag + 1; end
        if (!cw_valid || cw_ready) begin
            cw_valid <= yes(p_cw); cw_addr <= {1'($urandom_range(3) == 0), (A_W-1)'($urandom_range(63))}; cw_data <= {32{tag | 64'd1 << 63}}; tag = tag + 1;
        end
        if (!s_hr_valid || s_hr_ready) begin s_hr_valid <= yes(p_sr) && want_s.size() < 900; s_hr_addr <= HAD_W'($urandom_range(63)); end
        if (!cr_valid || cr_ready)     begin cr_valid   <= yes(p_cr);  cr_addr   <= {1'($urandom_range(3) == 0), (A_W-1)'($urandom_range(63))}; end
        if (now % 512 == 0) begin                                    // other habits from time to time
            p_w = mode == 1 ? 1000 : $urandom_range(1) == 1 ? 1000 : $urandom_range(50, 990);
            p_r = mode == 1 ? 1000 : $urandom_range(1) == 1 ? 1000 : $urandom_range(50, 990);
            p_sw = mode == 2 ? 0 : mode == 1 ? 1000 : $urandom_range(0, 1000); p_sr = mode == 2 ? 0 : mode == 1 ? 1000 : $urandom_range(0, 1000);
            soon <= yes(500);
            p_cw = $urandom_range(3) == 0 ? 0 : $urandom_range(5, 1000); p_cr = $urandom_range(3) == 0 ? 0 : $urandom_range(5, 1000);
            lat = $urandom_range(1, max_lat); p_d = $urandom_range(300, 1000);
        end
    end

    // HBM: takes when it likes, brings the words back in the order of the requests, not before lat cycles
    always @(posedge clk) begin
        now <= now + 1;
        hw_ready <= rst_n && yes(p_w); hr_ready <= rst_n && yes(p_r);
        if (rst_n) begin
            if (hw_valid && hw_ready) mem[hw_addr] = hw_data[63:0];
            if (s_hw_valid && s_hw_ready && cw_valid && cw_ready) fail("two writes at once");
            if ((s_hw_valid && s_hw_ready || cw_valid && cw_ready) != (hw_valid && hw_ready))
                fail("a word is taken that HBM has not seen, or the other way round");
            if (s_hw_valid && s_hw_ready && (hw_addr != A_W'(s_hw_addr) || hw_data != s_hw_data)) fail("wrong word of the strip");
            if (cw_valid && cw_ready && (hw_addr != cw_addr || hw_data != cw_data)) fail("wrong word of a copy");
            if (s_hr_valid && s_hr_ready && cr_valid && cr_ready) fail("two reads at once");
            if ((s_hr_valid && s_hr_ready || cr_valid && cr_ready) != (hr_valid && hr_ready))
                fail("a request is taken that HBM has not seen, or the other way round");
            if (hr_valid && hr_ready) begin
                automatic word_t w;
                a_s = A_W'(s_hr_addr); a_c = cr_addr;
                if (s_hr_ready && s_hr_valid) begin want_s.push_back(at(a_s)); if (hr_addr != a_s) fail("wrong address of the strip"); end
                if (cr_ready && cr_valid) begin
                    want_c.push_back(at(a_c));
                    if (hr_addr != a_c) fail("wrong address of a copy");
                    if (s_hd_valid && want_c.size() == 1) same++;
                end
                w.d = {32{at(hr_addr)}}; w.t = now + longint'(lat);
                way.push_back(w);
            end
            wr_s += int'(s_hw_valid && s_hw_ready); wr_c += int'(cw_valid && cw_ready);
            // words that come back
            if (s_hd_valid && cd_valid) fail("one word for both");
            if (hd_valid && !s_hd_valid && !cd_valid) fail("a word for nobody");
            if (s_hd_valid) begin
                got_s++;
                if (want_s.size() == 0) fail("the strip gets a word that it has not asked for");
                else begin
                    automatic logic [63:0] e = want_s.pop_front();
                    if (s_hd_data != {32{e}}) fail($sformatf("strip: %h instead of %h", s_hd_data[63:0], e));
                end
            end
            if (cd_valid) begin
                got_c++;
                if (want_c.size() == 0) fail("a copy gets a word that it has not asked for");
                else begin
                    automatic logic [63:0] e = want_c.pop_front();
                    if (cd_data != {32{e}}) fail($sformatf("copy: %h instead of %h", cd_data[63:0], e));
                end
            end
            // offered to HBM: it stays as it is
            if (ph && !(hw_valid && hw_addr == pa && hw_data[63:0] == pd)) fail("a write to HBM changed before it was taken");
            if (pr && !(hr_valid && hr_addr == pb)) fail("a read of HBM changed before it was taken");
            // nobody waits for ever, and with no copy in sight the strip has the port to itself
            age_w = cw_valid && !cw_ready ? age_w + int'(hw_ready) : 0; age_r = cr_valid && !cr_ready ? age_r + int'(hr_ready) : 0;
            age_s = soon && cr_valid && !cr_ready && want_c.size() < 30 ? age_s + int'(hr_ready) : 0;                       // not while the copies have as many under way as there is room for
            if (age_s > most_s) most_s = age_s;
            if (kept && s_hr_valid && s_hr_ready) fail("the strip gets the port between two reads for a page of a window");
            if (kept && cr_valid && cr_ready) n_kept++;
            kept <= soon && cr_valid && cr_ready && want_c.size() < 28;
            if (age_w > most_w) most_w = age_w;
            if (age_r > most_r) most_r = age_r;
            quiet = cw_valid || cr_valid ? 0 : quiet + 1;
            if (quiet > 1 && (hw_valid != s_hw_valid || s_hw_ready != hw_ready || hr_valid != s_hr_valid || s_hr_ready != hr_ready))
                fail("no copy in sight, but the strip does not pass");
        end
        ph <= rst_n && hw_valid && !hw_ready; pa <= hw_addr; pd <= hw_data[63:0];
        pr <= rst_n && hr_valid && !hr_ready; pb <= hr_addr;
        hd_valid <= 1'b0;
        if (rst_n && way.size() != 0 && way[0].t <= now && yes(p_d)) begin automatic word_t w = way.pop_front(); hd_valid <= 1'b1; hd_data <= w.d; end
    end

    initial begin
        seed = arg("seed", 1); n = arg("n", 100000); mode = arg("mode", 0); max_lat = arg("lat", 200);
        void'($urandom(seed));
`ifdef FAULTS
        port_fault::f = arg("fault", 0);
`endif
        {p_sw, p_sr, p_cw, p_cr, p_w, p_r, p_d, lat} = {32'd500, 32'd500, 32'd500, 32'd500, 32'd900, 32'd900, 32'd900, 32'd5};
        repeat (5) @(posedge clk);
        rst_n <= 1;
        repeat (n) @(posedge clk);
        if (most_w > 300 || most_r > 2300 || most_s > 20) fail($sformatf("a copy waited for %0d writes, %0d reads, with soon %0d reads", most_w, most_r, most_s));
        $write("%s seed %0d mode %0d: %0d cycles, strip %0d written %0d read, copies %0d written %0d read, ", bad == 0 ? "ok   " : "WRONG", seed, mode, now, wr_s, got_s, wr_c, got_c);
        $display("longest wait of a copy %0d writes %0d reads, with soon %0d, %0d right behind another, %0d times a read of a copy in the cycle of a word of the strip, %0d faults",
            most_w, most_r, most_s, n_kept, same, bad);
        $finish;
    end
endmodule
`default_nettype wire
