// Bench of the single parts of the shell, without xs_copy around them: xs_copy never gives a command, a `clear` or a strange answer at a bad moment, so it
// hides what the masters do then; but other images use them alone. Each of the four parts below keeps its own account of what must happen and compares
// in every cycle. Self-checking, started by run.py; the last line is PASS or FAIL.
//
//   pt_rd     xs_rd: random commands, stops from 1 cycle on, `clear` at any time, wrong answers, answers held back, answers nobody asked for
//   pt_wr     xs_wr: the same, and a confirmation before its data are there
//   pt_axil   xs_axil: overlapping reads and writes, addresses and data in any order, registers that answer late or for a long time not at all
//   pt_crc    xs_crc32 with PARTIAL = 0
`timescale 1ns/1ps
module tb_parts;
    int   n = 4000, na = 400000, seed = 1;                              // +N= commands per master, +NA= cycles of the register bridge, +SEED=
    logic clk = 0, rst_n = 1, on = 0;
    always #5 clk = !clk;
    bit   d0, d1, d2, d3;
    int   e0, e1, e2, e3;
    pt_rd   u0 (.N(n), .SEED(seed), .clk, .rst_n, .on, .done(d0), .errs(e0));
    pt_wr   u1 (.N(n), .SEED(seed + 77), .clk, .rst_n, .on, .done(d1), .errs(e1));
    pt_axil u2 (.N(na), .SEED(seed + 78), .clk, .rst_n, .on, .done(d2), .errs(e2));
    pt_crc  u3 (.SEED(seed + 79), .clk, .rst_n, .on, .done(d3), .errs(e3));
    initial begin
        void'($value$plusargs("N=%d", n));
        void'($value$plusargs("NA=%d", na));
        void'($value$plusargs("SEED=%d", seed));
        repeat (3) @(posedge clk);
        rst_n <= 0;                                                     // a real falling edge
        repeat (4) @(posedge clk);
        rst_n <= 1;
        on    <= 1;
        while (!(d0 && d1 && d2 && d3) && e0 < 5 && e1 < 5 && e2 < 5 && e3 < 5) @(posedge clk);
        if (e0 + e1 + e2 + e3 == 0) $display("PASS parts");
        else begin
            $display("FAIL parts: %0d findings in xs_rd, %0d in xs_wr, %0d in xs_axil, %0d in xs_crc32", e0, e1, e2, e3);
            $fatal(1);
        end
        $finish;
    end
endmodule

package pt;
    localparam int CL = 12;                                             // chunks of 4 KiB, so that many commands cross one
    typedef logic [31:CL]   idx_t;
    typedef logic [39-CL:0] base_t;
    function automatic bit    there(input idx_t i);  return i % 11 != 7;            endfunction
    function automatic base_t place(input idx_t i);  return base_t'(i) * 28'h3A5C1B7; endfunction    // odd factor: no two chunks share a place
    function automatic logic [39:0] pa(input logic [31:4] o);  return {place(o[31:CL]), o[CL-1:4], 4'd0}; endfunction
    function automatic logic [127:0] word(input logic [39:0] a);
        logic [63:0] x = {24'd0, a} * 64'h9E3779B97F4A7C15;
        x ^= x >> 29;
        return {x * 64'hBF58476D1CE4E5B9, x};
    endfunction
    function automatic int burst_len(input logic [31:4] o, input int left);         // to the next border of 256 bytes
        int r = 16 - int'(o[7:4]);
        return left < r ? left : r;
    endfunction
    function automatic int unsigned turn(input int unsigned s);
        s ^= s << 13; s ^= s >> 17; s ^= s << 5;
        return s;
    endfunction
endpackage

// ================================================================ read master
module pt_rd import pt::*; (input int N, input int SEED, input logic clk, input logic rst_n, input logic on, output bit done, output int errs);
    logic         stop = 0, clear = 0, cmd_valid = 0, q_ready = 0, map_ok = 0, m_arready = 0, m_rvalid = 0, m_rlast = 0;
    logic [31:0]  limit = 0;
    logic [31:4]  cmd_off = 0;
    logic [28:0]  cmd_beats = 1;
    base_t        map_base = 0;
    logic [127:0] m_rdata = 0, q_data;
    logic [1:0]   m_rresp = 0;
    logic         cmd_ready, q_valid, q_last, run, fin, quiet, e_resp, e_time, e_map, e_proto, burst, m_arvalid, m_rready;
    idx_t         idx;
    logic [39:0]  m_araddr;
    logic [7:0]   m_arlen;
    xs_rd #(.CHUNK_LG(CL), .PA_W(40)) dut (.*);
    always_ff @(posedge clk) begin map_ok <= there(idx); map_base <= there(idx) ? place(idx) : '1; end

    int unsigned rs;
    function automatic int rnd(input int n);  rs = turn(rs); return int'((rs >> 3) % n); endfunction
    function automatic bit dice(input int p); return rnd(256) < p; endfunction              // true with p / 256
    task automatic bad(input string s);
        errs++;
        if (errs <= 5) $display("xs_rd, command %0d, %0t: %s", n_cmd, $time, s);
    endtask

    // what must be
    bit           x_resp = 0, x_time = 0, x_proto = 0, xq;
    int           owed = 0, idle = 0, stored = 0;
    logic [31:4]  c_off = 0;
    int           c_n = 0, c_asked = 0, c_got = 0, n_cmd = 0, since = 0;
    // the memory
    typedef struct {logic [39:0] a; int n; int hold;} req_t;
    req_t         mq [$];
    int           k = 0;
    // plan of a command
    int           p_ar = 0, p_r = 0, p_q = 0, f_kind = 0, f_at = 0, f_hold = 0, beats_seen = 0, bursts_seen = 0, stop_in = -1, stop_len = 0, pause = 5;
    bit           stray;
    // the cycle before
    bit           l_ar = 0, l_arr = 0, l_run = 0, l_stop = 0, l_err = 0, l_end = 0, l_map = 0, l_clr = 0;
    logic [39:0]  l_a = 0;
    logic [7:0]   l_l = 0;
    int           c_stop = 0, c_bits [4] = '{0, 0, 0, 0}, c_fin = 0, c_clr = 0;

    always @(posedge clk) if (!on) rs = SEED * 7919 + 1; else if (!done && errs < 5) begin
        automatic bit err = e_resp || e_time || e_map || e_proto;
        automatic int bl;
        // ---- what the circuit shows in this cycle
        if (m_arvalid && (!l_ar || l_arr)) begin                        // a new burst
            bl = burst_len(c_off + 28'(c_asked), c_n - c_asked);
            if (!l_run || l_stop || l_err)                       bad("a burst starts after stop, an error or the end");
            if (c_asked >= c_n)                                  bad("a burst too many");
            else if (!there(idx_t'((c_off + 28'(c_asked)) >> (CL - 4)))) bad("a burst to a chunk without an entry");
            else if (m_araddr != pa(c_off + 28'(c_asked)) || int'(m_arlen) + 1 != bl) bad("address or length of a burst");
            owed += bl; c_asked += bl;
            if (owed + stored > 64)                              bad("more beats under way than the buffer holds");
        end else if (l_ar && !l_arr && (!m_arvalid || m_araddr != l_a || m_arlen != l_l)) bad("a waiting request changed");
        xq = !m_arvalid && owed == 0;
        if (quiet != xq)                                         bad($sformatf("quiet is %0d, %0d beats are owed", quiet, owed));
        if (!m_rready)                                           bad("the memory is held up");
        if (cmd_ready && (!quiet || stop || err || run))         bad("takes a command while it is not free");
        if ({e_resp, e_time, e_proto} != {x_resp, x_time, x_proto}) bad($sformatf("sticky bits resp, time, proto are %b, not %b", {e_resp, e_time, e_proto}, {x_resp, x_time, x_proto}));
        if (e_map && !l_map && (!l_run || c_asked >= c_n || there(idx_t'((c_off + 28'(c_asked)) >> (CL - 4))))) bad("says no entry, but there is one");
        if (!e_map && l_map && !l_clr)                           bad("the bit for a missing entry went away by itself");
        if (fin && (c_got != c_n || !l_end))                     bad("fin without the last beat");
        if (l_end && !fin)                                       bad("no fin after the last beat");
        if (l_run && !run && !fin && !l_stop && !l_err)          bad("gave up for no reason");
        if (l_run && run && (l_stop || l_err))                   bad("goes on after stop or an error");
        if (q_valid && !run)                                     bad("data after the end");
        // ---- hand-shakes of this cycle
        l_end = 0;
        if (q_valid && q_ready) begin
            if (q_data != word(pa(c_off + 28'(c_got))))          bad($sformatf("wrong data in beat %0d", c_got));
            if (q_last != (c_got == c_n - 1))                    bad("last beat");
            c_got++; stored--;
            l_end = c_got == c_n;
        end
        l_clr = clear && xq;
        if (l_clr) begin c_clr += int'(err); x_resp = 0; x_time = 0; x_proto = 0; end
        if (xq || (m_arvalid && m_arready) || m_rvalid) idle = 0;
        else if (idle < int'(limit)) idle++;
        else if (limit != 0) x_time = 1;
        if (m_arvalid && m_arready) begin
            mq.push_back('{m_araddr, int'(m_arlen) + 1, f_kind == 3 && bursts_seen == f_at ? f_hold : 0});
            bursts_seen++;
        end
        if (m_rvalid) begin
            if (owed == 0) x_proto = 1;
            else begin
                owed--; beats_seen++;
                if (m_rresp[1]) x_resp = 1;
                if (m_rlast != (k == mq[0].n - 1)) x_proto = 1;
                if (!err && run && !m_rresp[1] && m_rlast == (k == mq[0].n - 1)) stored++;
                k++;
                if (k == mq[0].n) begin void'(mq.pop_front()); k = 0; end
            end
        end
        // ---- remember
        l_ar = m_arvalid; l_arr = m_arready; l_a = m_araddr; l_l = m_arlen; l_run = run; l_stop = stop; l_err = err;
        for (int i = 0; i < 4; i++) c_bits[i] += int'({e_map && !l_map, 3'd0} >> i & 1);
        l_map = e_map;
        c_fin += int'(fin);
        since++;
        if (since > 30000) begin bad("nothing ends any more"); since = 0; end
        // ---- the next cycle: memory
        m_arready <= !dice(p_ar);
        stray = 0;
        if (mq.size() > 0 && mq[0].hold > 0) mq[0].hold--;
        if (mq.size() > 0 && mq[0].hold == 0 && !dice(p_r)) begin
            m_rvalid <= 1;
            m_rdata  <= word(mq[0].a + 40'(16 * k));
            m_rresp  <= dice(20) ? 2'd1 : 2'd0;                          // 1 is no error
            m_rlast  <= k == mq[0].n - 1;
            if (f_kind == 1 && beats_seen == f_at) begin m_rresp <= 2'd2 + 2'(rnd(2)); m_rdata <= '1; c_bits[0]++; end
            if (f_kind == 2 && beats_seen == f_at) begin m_rlast <= k != mq[0].n - 1; c_bits[2]++; end
        end else begin
            m_rvalid <= 0; m_rdata <= '1; m_rlast <= 1'(rnd(2)); m_rresp <= 2'(rnd(4));
            stray = xq && !run && !cmd_valid && mq.size() == 0 && dice(1);
            if (stray) m_rvalid <= 1;
        end
        q_ready <= !dice(p_q);
        // ---- the next cycle: commands, stop, clear
        if (run && q_valid && q_ready && stored < 0) bad("more beats than the memory gave");
        if (!run && !(cmd_valid && cmd_ready)) stored = 0;
        if (cmd_valid && cmd_ready) begin
            cmd_valid <= 0;
            c_off = cmd_off; c_n = int'(cmd_beats); c_asked = 0; c_got = 0; stored = 0; beats_seen = 0; bursts_seen = 0;
            n_cmd++; since = 0;
            pause = dice(128) ? 0 : rnd(40);
            stop_in = dice(80) ? rnd(200) : -1;
            stop_len = dice(128) ? 1 : 1 + rnd(60);
        end else if (!cmd_valid && !stray) begin
            if (pause > 0) pause--;
            else if (n_cmd >= N) begin if (xq && !run) begin
                done <= 1;
                $display("RESULT xs_rd: %0d commands, %0d whole, %0d cut by stop, faults planted: %0d error answers, %0d wrong RLAST, %0d missing entries; %0d time-outs; bits cleared %0d times",
                         n_cmd, c_fin, c_stop, c_bits[0], c_bits[2], c_bits[3], c_bits[1], c_clr);
                if (c_fin < N / 4 || c_stop < N / 20 || c_bits[0] < N / 40 || c_bits[1] < N / 100 || c_bits[2] < N / 40 || c_bits[3] < N / 40) bad("too few cases");
            end end
            // offered also while the old one runs; the plan of faults belongs to the old one until it is over
            else if (!run && xq) begin
                cmd_valid <= 1;
                cmd_off   <= 28'(rnd(1 << 20)) * 28'd16 - 28'(dice(128) ? rnd(40) : 0);
                cmd_beats <= 29'(1 + (dice(100) ? rnd(300) : rnd(40)));
                case (rnd(4)) 0: begin p_ar = 0; p_r = 0; p_q = 0; end 1: begin p_ar = 200; p_r = 235; p_q = 20; end 2: begin p_ar = 20; p_r = 20; p_q = 240; end
                              default: begin p_ar = rnd(250); p_r = rnd(250); p_q = rnd(250); end endcase
                f_kind = dice(110) ? 1 + rnd(3) : 0;
                f_at   = f_kind == 3 ? rnd(4) : rnd(60);
                f_hold = 10 + rnd(250);
                limit <= dice(80) ? 0 : 32'(30 + rnd(100));
            end else if (dice(30)) begin                                 // a command much too early: it has to wait, and then to be right
                cmd_valid <= 1;
                cmd_off   <= 28'(rnd(1 << 20)) * 28'd16 - 28'(rnd(20));
                cmd_beats <= 29'(1 + rnd(40));
            end
        end
        if (x_time && !e_time) c_bits[1]++;
        if (stop_in > 0) stop_in--;
        if (stop_in == 0 && stop_len > 0) begin
            if (!stop && run) c_stop++;
            stop <= 1; stop_len--;
        end else stop <= 0;
        clear <= dice(err ? 12 : 2);
    end
endmodule

// ================================================================ write master
module pt_wr import pt::*; (input int N, input int SEED, input logic clk, input logic rst_n, input logic on, output bit done, output int errs);
    logic         stop = 0, clear = 0, cmd_valid = 0, d_valid = 0, map_ok = 0, m_awready = 0, m_wready = 0, m_bvalid = 0;
    logic [31:0]  limit = 0;
    logic [31:4]  cmd_off = 0;
    logic [28:0]  cmd_beats = 1;
    base_t        map_base = 0;
    logic [1:0]   m_bresp = 0;
    logic [127:0] d_data, m_wdata;
    logic [15:0]  d_strb, m_wstrb;
    logic         cmd_ready, d_ready, run, fin, quiet, e_resp, e_time, e_map, e_proto, burst, m_awvalid, m_wvalid, m_wlast, m_bready;
    idx_t         idx;
    logic [39:0]  m_awaddr;
    logic [7:0]   m_awlen;
    xs_wr #(.CHUNK_LG(CL), .PA_W(40)) dut (.*);
    always_ff @(posedge clk) begin map_ok <= there(idx); map_base <= there(idx) ? place(idx) : '1; end

    int unsigned rs;
    function automatic int rnd(input int n);  rs = turn(rs); return int'((rs >> 3) % n); endfunction
    function automatic bit dice(input int p); return rnd(256) < p; endfunction
    task automatic bad(input string s);
        errs++;
        if (errs <= 5) $display("xs_wr, command %0d, %0t: %s", n_cmd, $time, s);
    endtask
    function automatic logic [143:0] beat(input int c, input int i);    // what the logic hands over as beat i of command c
        logic [127:0] x = word({c[19:0], i[19:0]});
        return {x[90:75], x};
    endfunction

    bit           x_resp = 0, x_time = 0, x_proto = 0, xq;
    int           idle = 0, n_cmd = 0, since = 0, taken = 0;
    logic [31:4]  c_off = 0;
    int           c_n = 0, c_asked = 0, c_sent = 0;
    int           owed = 0, lens [$], w_left = 0, w_k = 0;              // bursts started and not confirmed; beats of started bursts still to come
    int           aw_done = 0, w_done = 0, b_done = 0;                  // since the start, in bursts
    assign {d_strb, d_data} = beat(n_cmd, taken);

    int           p_aw = 0, p_w = 0, p_b = 0, p_d = 0, f_kind = 0, f_at = 0, f_hold = 0, hold = 0, b_seen = 0, stop_in = -1, stop_len = 0, pause = 5;
    bit           l_aw = 0, l_awr = 0, l_w = 0, l_wr = 0, l_run = 0, l_stop = 0, l_err = 0, l_map = 0, l_clr = 0, early = 0;
    logic [39:0]  l_a = 0;
    logic [7:0]   l_l = 0;
    logic [144:0] l_wp = 0;
    int           c_fin = 0, c_stop = 0, c_resp = 0, c_early = 0, c_stray = 0, c_time = 0, c_map = 0, c_most = 0, c_clr = 0;

    always @(posedge clk) if (!on) rs = SEED * 7919 + 1; else if (!done && errs < 5) begin
        automatic bit err = e_resp || e_time || e_map || e_proto;
        automatic int bl;
        automatic bit stray = 0;
        if (m_awvalid && (!l_aw || l_awr)) begin
            bl = burst_len(c_off + 28'(c_asked), c_n - c_asked);
            if (!l_run || l_stop || l_err)                       bad("a burst starts after stop, an error or the end");
            if (c_asked >= c_n)                                  bad("a burst too many");
            else if (!there(idx_t'((c_off + 28'(c_asked)) >> (CL - 4)))) bad("a burst to a chunk without an entry");
            else if (m_awaddr != pa(c_off + 28'(c_asked)) || int'(m_awlen) + 1 != bl) bad("address or length of a burst");
            if (taken < c_asked + bl)                            bad("a burst starts before its data are there");
            c_asked += bl; w_left += bl; owed++;
            lens.push_back(bl);
            if (owed > 8)                                        bad("more than 8 bursts under way");
            if (owed > c_most) c_most = owed;
        end else if (l_aw && !l_awr && (!m_awvalid || m_awaddr != l_a || m_awlen != l_l)) bad("a waiting address changed");
        if (l_w && !l_wr && (!m_wvalid || {m_wlast, m_wstrb, m_wdata} != l_wp)) bad("a waiting beat changed");
        xq = !m_awvalid && w_left == 0 && owed == 0;
        if (quiet != xq)                                         bad($sformatf("quiet is %0d, %0d beats and %0d confirmations are open", quiet, w_left, owed));
        if (!m_bready)                                           bad("the memory is held up");
        if (m_wvalid != (w_left != 0))                           bad("data without a burst, or a burst that waits for its data");
        if (cmd_ready && (!quiet || stop || err || run))         bad("takes a command while it is not free");
        if ({e_resp, e_time, e_proto} != {x_resp, x_time, x_proto}) bad($sformatf("sticky bits resp, time, proto are %b, not %b", {e_resp, e_time, e_proto}, {x_resp, x_time, x_proto}));
        if (e_map && !l_map && (!l_run || c_asked >= c_n || there(idx_t'((c_off + 28'(c_asked)) >> (CL - 4))))) bad("says no entry, but there is one");
        if (!e_map && l_map && !l_clr)                           bad("the bit for a missing entry went away by itself");
        if (fin && (c_sent != c_n || !xq))                       bad("fin before everything is confirmed");
        if (l_run && !run && !fin && !l_stop && !l_err)          bad("gave up for no reason");
        if (l_run && run && (l_stop || l_err))                   bad("goes on after stop or an error");
        if (d_ready && (!run || taken >= c_n))                   bad("takes data that belong to no command");
        // ---- hand-shakes
        l_clr = clear && xq;
        if (l_clr) begin c_clr += int'(err); x_resp = 0; x_time = 0; x_proto = 0; end
        if (xq || (m_awvalid && m_awready) || (m_wvalid && m_wready) || m_bvalid) idle = 0;
        else if (idle < int'(limit)) idle++;
        else if (limit != 0) x_time = 1;
        if (m_bvalid) begin
            if (b_done < aw_done && b_done < w_done) begin
                b_done++; owed--;
                if (m_bresp[1]) x_resp = 1;
            end else x_proto = 1;
        end
        if (m_awvalid && m_awready) aw_done++;
        if (m_wvalid && m_wready && lens.size() > 0) begin
            if ({m_wstrb, m_wdata} != beat(n_cmd, c_sent))       bad($sformatf("wrong data in beat %0d", c_sent));
            if (m_wlast != (w_k == lens[0] - 1))                 bad("WLAST");
            c_sent++; w_left--; w_k++;
            if (w_k == lens[0]) begin void'(lens.pop_front()); w_k = 0; w_done++; end
        end
        if (d_valid && d_ready) taken <= taken + 1;
        l_aw = m_awvalid; l_awr = m_awready; l_a = m_awaddr; l_l = m_awlen; l_w = m_wvalid; l_wr = m_wready; l_wp = {m_wlast, m_wstrb, m_wdata};
        l_run = run; l_stop = stop; l_err = err;
        c_map += int'(e_map && !l_map); l_map = e_map;
        c_fin += int'(fin);
        if (x_time && !e_time) c_time++;
        since++;
        if (since > 30000) begin bad("nothing ends any more"); since = 0; end
        // ---- the next cycle: memory
        m_awready <= !dice(p_aw);
        m_wready  <= !dice(p_w);
        m_bvalid  <= 0;
        m_bresp   <= 2'(rnd(4));
        if (hold > 0) hold--;
        if (b_done < aw_done && b_done < w_done && hold == 0 && !dice(p_b)) begin       // (one confirmation is never offered longer than a cycle: m_bready is 1)
            m_bvalid <= 1;
            m_bresp  <= dice(20) ? 2'd1 : 2'd0;
            if (f_kind == 1 && b_seen == f_at) begin m_bresp <= 2'd2 + 2'(rnd(2)); c_resp++; end
            b_seen++;
            if (f_kind == 2 && b_seen == f_at) hold = f_hold;
        end else if (f_kind == 3 && !early && owed == 1 && w_left > 0 && w_left < 9) begin     // a confirmation although data are still missing
            m_bvalid <= 1; m_wready <= 0; early = 1; c_early++;
        end else if (xq && !run && !cmd_valid && dice(1)) begin m_bvalid <= 1; stray = 1; c_stray++; end
        d_valid <= !dice(p_d);
        // ---- the next cycle: commands, stop, clear
        if (cmd_valid && cmd_ready) begin
            cmd_valid <= 0;
            c_off = cmd_off; c_n = int'(cmd_beats); c_asked = 0; c_sent = 0; b_seen = 0; early = 0;
            taken <= 0;
            n_cmd <= n_cmd + 1; since = 0;
            hold = f_kind == 2 && f_at == 0 ? f_hold : 0;
            pause = dice(128) ? 0 : rnd(40);
            stop_in = dice(80) ? rnd(250) : -1;
            stop_len = dice(128) ? 1 : 1 + rnd(60);
        end else if (!cmd_valid && !stray) begin
            if (pause > 0) pause--;
            else if (n_cmd >= N) begin if (xq && !run && !m_bvalid) begin
                done <= 1;
                $display("RESULT xs_wr: %0d commands, %0d whole, %0d cut by stop, faults planted: %0d error answers, %0d confirmations too early, %0d for nobody, %0d missing entries; %0d time-outs; at most %0d bursts under way; bits cleared %0d times",
                         n_cmd, c_fin, c_stop, c_resp, c_early, c_stray, c_map, c_time, c_most, c_clr);
                if (c_fin < N / 4 || c_stop < N / 20 || c_resp < N / 50 || c_early < N / 50 || c_stray < 3 || c_map < N / 40 || c_time < N / 100 || c_most != 8) bad("too few cases");
            end end
            else if (!run && xq) begin
                cmd_valid <= 1;
                cmd_off   <= 28'(rnd(1 << 20)) * 28'd16 - 28'(dice(128) ? rnd(40) : 0);
                cmd_beats <= 29'(1 + (dice(100) ? rnd(300) : rnd(40)));
                case (rnd(4)) 0: begin p_aw = 0; p_w = 0; p_b = 0; p_d = 0; end 1: begin p_aw = 200; p_w = 200; p_b = 200; p_d = 20; end 2: begin p_aw = 20; p_w = 20; p_b = 20; p_d = 240; end
                              default: begin p_aw = rnd(250); p_w = rnd(250); p_b = rnd(250); p_d = rnd(250); end endcase
                f_kind = dice(110) ? 1 + rnd(3) : 0;
                f_at   = rnd(6);
                f_hold = 10 + rnd(250);
                limit <= dice(80) ? 0 : 32'(30 + rnd(100));
            end else if (dice(30)) begin
                cmd_valid <= 1;
                cmd_off   <= 28'(rnd(1 << 20)) * 28'd16 - 28'(rnd(20));
                cmd_beats <= 29'(1 + rnd(40));
            end
        end
        if (stop_in > 0) stop_in--;
        if (stop_in == 0 && stop_len > 0) begin
            if (!stop && run) c_stop++;
            stop <= 1; stop_len--;
        end else stop <= 0;
        clear <= dice(err ? 12 : 2);
    end
endmodule

// ================================================================ register bridge
module pt_axil import pt::*; (input int N, input int SEED, input logic clk, input logic rst_n, input logic on, output bit done, output int errs);
    localparam int LIMIT = 32;
    logic        s_awvalid = 0, s_wvalid = 0, s_bready = 0, s_arvalid = 0, s_rready = 0;
    logic        s_awready, s_wready, s_bvalid, s_arready, s_rvalid, reg_valid, reg_ready, reg_write, late;
    logic [15:0] s_awaddr, s_araddr;
    logic [31:0] s_wdata, s_rdata, reg_wdata, reg_rdata;
    logic [3:0]  s_wstrb, reg_strb;
    logic [1:0]  s_bresp, s_rresp;
    logic [23:0] reg_addr;
    xs_axil #(.ADDR_W(16), .LIMIT(LIMIT)) dut (.*);

    int unsigned rs;
    function automatic int rnd(input int n);  rs = turn(rs); return int'((rs >> 3) % n); endfunction
    function automatic bit dice(input int p); return rnd(256) < p; endfunction
    int          cyc = 0;
    task automatic bad(input string s);
        errs++;
        if (errs <= 5) $display("xs_axil, cycle %0d: %s", cyc, s);
    endtask
    function automatic logic [127:0] of(input int kind, input int i); return word({kind[7:0], i}); endfunction    // address, data, strobes of access i
    int          n_aw = 0, n_w = 0, n_ar = 0, n_b = 0, n_r = 0;         // hand-shakes so far on each channel
    assign s_awaddr = of(1, n_aw)[15:0];
    assign {s_wstrb, s_wdata} = of(2, n_w)[35:0];
    assign s_araddr = of(3, n_ar)[15:0];
    // the registers
    int          v = 0, lat = 0, n_bus = 0;                             // cycles that the access stands already; when it is answered
    assign reg_ready = reg_valid && v >= lat;
    assign reg_rdata = reg_ready ? of(4, n_bus)[31:0] : 32'hBAD0BAD0;

    int          p_aw = 0, p_w = 0, p_ar = 0, p_b = 0, p_r = 0, p_late = 0;
    bit          given = 0, l_v = 0, l_hs = 0, l_bv = 0, l_bh = 0, l_rv = 0, l_rh = 0, l_dead = 0, l_both = 0, l_wr = 0;
    bit          g_wr = 0, g_rd = 0, g_lw = 0, g_lr = 0;                // why an answer may come now: done, or given up
    logic [31:0] g_d = 0, l_rd = 0;
    logic [60:0] l_p = 0;
    int          wait_w = 0, wait_r = 0, other_w = 0, other_r = 0;
    int          c_late = 0, c_lost = 0, c_dead = 0, c_both = 0, c_most = 0;
    always @(posedge clk) if (!on) rs = SEED * 7919 + 1; else if (!done && errs < 5) begin
        automatic bit b_up = s_bvalid && (!l_bv || l_bh), r_up = s_rvalid && (!l_rv || l_rh);
        automatic bit w_waits = n_aw > n_b && n_w > n_b && !s_bvalid, r_waits = n_ar > n_r && !s_rvalid;
        automatic int lost = 0;
        // ---- the register bus
        if (reg_valid && (!l_v || l_hs)) begin
            given = 0; n_bus++;
            if (reg_write && (!w_waits || reg_addr != {8'd0, of(1, n_b)[15:2], 2'd0} || {reg_strb, reg_wdata} != of(2, n_b)[35:0])) bad("a write that nobody gave, or address and data of two writes mixed");
            if (!reg_write && (!r_waits || reg_addr != {8'd0, of(3, n_r)[15:2], 2'd0} || reg_strb != 0)) bad("a read that nobody gave");
            if (reg_write) other_r++; else other_w++;
            if (l_both && reg_write == l_wr)                     bad("both wait, and the kind that had the bus last gets it again");
            l_wr = reg_write;
        end else if (l_v && !l_hs && (!reg_valid || {reg_write, reg_strb, reg_addr, reg_wdata} != l_p)) bad("a waiting access changed");
        if (!r_waits) other_r = 0;
        if (!w_waits) other_w = 0;
        if (other_r > 2) bad("writes pass a waiting read again and again");
        if (other_w > 2) bad("reads pass a waiting write again and again");
        // ---- the answers
        if (l_bv && !l_bh && !s_bvalid)                          bad("an answer to a write went away");
        if (l_rv && !l_rh && (!s_rvalid || s_rdata != l_rd))     bad("an answer to a read changed");
        if (g_wr && !b_up || g_rd && !r_up || g_lw && !b_up || g_lr && !r_up) bad("an access has ended, its answer does not come");
        if (b_up && !g_wr) begin lost++; if (!g_lw && !l_dead)   bad("a write is answered that was not done"); end
        if (r_up && !g_rd) begin lost++; if (!g_lr && !l_dead)   bad("a read is answered that was not done"); end
        if (r_up && s_rdata != (g_rd ? g_d : 32'hDEADBEEF))      bad("data of a read");
        if (late != (lost > 0))                                  bad("`late` does not fit the answers");
        if ((b_up || r_up) && (s_bresp != 0 || s_rresp != 0))    bad("response code");
        c_lost += lost; c_both += int'(w_waits && r_waits);
        // ---- nobody waits for long; behind a register that is dead: two cycles
        wait_w = w_waits ? wait_w + 1 : 0;
        wait_r = r_waits ? wait_r + 1 : 0;
        if (wait_w > c_most) c_most = wait_w;
        if (wait_r > c_most) c_most = wait_r;
        if (wait_w > 3 * LIMIT + 10 || wait_r > 3 * LIMIT + 10)  bad("an access gets no answer");
        if (l_dead && given && reg_valid && (wait_w > 2 || wait_r > 2)) bad("an access waits behind a dead register");
        // ---- remember and count
        l_both = w_waits && r_waits && !reg_valid;
        l_hs = reg_valid && reg_ready;
        {g_wr, g_rd, g_lw, g_lr} = '0;
        l_dead = reg_valid && given;
        c_dead += int'(l_dead);
        if (l_hs && !given) begin g_wr = reg_write; g_rd = !reg_write; g_d = reg_rdata; end
        else if (reg_valid && !given && v == LIMIT - 1) begin given = 1; g_lw = reg_write; g_lr = !reg_write; c_late++; end
        l_v = reg_valid; l_p = {reg_write, reg_strb, reg_addr, reg_wdata};
        l_bv = s_bvalid; l_bh = s_bvalid && s_bready; l_rv = s_rvalid; l_rh = s_rvalid && s_rready; l_rd = s_rdata;
        v <= reg_valid && !reg_ready ? v + 1 : 0;
        if (l_hs) lat <= !dice(p_late) ? rnd(6) : dice(20) ? 1500 : dice(128) ? LIMIT - 3 + rnd(6) : rnd(90);
        // ---- the next cycle
        if (s_awvalid && s_awready) n_aw <= n_aw + 1;
        if (s_wvalid && s_wready)   n_w  <= n_w + 1;
        if (s_arvalid && s_arready) n_ar <= n_ar + 1;
        if (l_bh) n_b <= n_b + 1;
        if (l_rh) n_r <= n_r + 1;
        if (!s_awvalid || s_awready) s_awvalid <= !dice(p_aw);
        if (!s_wvalid  || s_wready)  s_wvalid  <= !dice(p_w);
        if (!s_arvalid || s_arready) s_arvalid <= !dice(p_ar);
        s_bready <= !dice(p_b);
        s_rready <= !dice(p_r);
        cyc++;
        if (cyc % 500 == 0) begin
            case (rnd(4)) 0: begin p_aw = 0; p_w = 0; p_ar = 0; p_b = 0; p_r = 0; end 1: begin p_aw = rnd(250); p_w = rnd(250); p_ar = rnd(250); p_b = 230; p_r = 230; end
                          2: begin p_aw = 240; p_w = 0; p_ar = 200; p_b = 0; p_r = 0; end default: begin p_aw = rnd(250); p_w = rnd(250); p_ar = rnd(250); p_b = rnd(250); p_r = rnd(250); end endcase
            p_late = dice(128) ? 0 : 60;
        end
        if (cyc >= N && !done) begin
            done <= 1;
            $display("RESULT xs_axil: %0d writes, %0d reads, %0d ended by the limit, %0d answered without a register, %0d of them while the bus was held by a dead one (%0d cycles); longest wait %0d cycles",
                     n_b, n_r, c_late, c_lost, c_lost - c_late, c_dead, c_most);
            if (c_late < N / 4000 || c_lost - c_late < N / 1000 || c_both < N / 20) bad("too few cases");
        end
    end
endmodule

// ================================================================ CRC without the path for partial beats
module pt_crc import pt::*; (input int SEED, input logic clk, input logic rst_n, input logic on, output bit done, output int errs);
    logic         init = 0, en = 0;
    logic [127:0] data = 0;
    logic [31:0]  crc;
    xs_crc32 #(.PARTIAL(0)) dut (.clk, .rst_n, .init, .en, .data, .keep(16'd0), .crc);
    int unsigned rs;
    function automatic int rnd(input int n);  rs = turn(rs); return int'((rs >> 3) % n); endfunction
    function automatic logic [31:0] add(input logic [31:0] c, input logic [127:0] d);       // byte by byte, as the text books have it
        for (int b = 0; b < 16; b++) begin
            c ^= {24'd0, d[8*b +: 8]};
            for (int i = 0; i < 8; i++) c = c[0] ? (c >> 1) ^ 32'hEDB88320 : c >> 1;
        end
        return c;
    endfunction
    initial begin
        automatic logic [31:0]  want;
        automatic logic [127:0] d;
        automatic int           n;
        wait (on);
        rs = SEED * 7919 + 1;
        for (int s = 0; s < 200; s++) begin
            n = s == 0 ? 256 : 1 + rnd(300);
            want = '1;
            @(posedge clk) init <= 1;
            @(posedge clk) init <= 0;
            for (int i = 0; i < n; ) begin
                d = word({8'(s), 32'(i)});
                if (s == 0) d = '0;
                if (s != 0 && rnd(4) == 0) begin en <= 0; data <= '1; end
                else begin en <= 1; data <= d; want = add(want, d); i++; end
                @(posedge clk);
            end
            en <= 0;
            repeat (3) @(posedge clk);
            if (crc != ~want || (s == 0 && crc != 32'hC71C0011)) begin errs++; $display("xs_crc32: stream %0d of %0d beats gives %h, not %h", s, n, crc, ~want); end
        end
        $display("RESULT xs_crc32 with PARTIAL = 0: 200 streams, a page of zeros gives C71C0011");
        done = 1;
    end
endmodule
