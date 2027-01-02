// tb_ring_link: a ring link (strip end, stations, HBM end) between a generator of reads and writes and a memory: a simple one, or with MEM_REAL the controller hbm_ctrl with its HBM4 model.
// The two ends have clocks of their own (+te, +tm: periods in ps) and leave the reset at different times. The reference is an array that every write changes in the cycle in which the strip end
// takes it: a read has to bring what stands there in the cycle in which it is taken, after the write of the same cycle. A read that passes a write shows as an old word; a later write may pass a read.
//   +mode=0 rates: reads and writes at +wr, +rr words per 1,024 cycles (1024: always one there), addresses in a row; +mode=1 few addresses (+few), chances of +wr and +rr, pauses
//   +mw, +mr   chance per 1,000 cycles that the simple memory takes no write, no read; +stop=n, +rstop=n: it takes no writes, no reads for up to n cycles now and then
`timescale 1ps/1ps
`default_nettype none
module tb_ring_link #(
    parameter int NST = 21,
    parameter int A_W = 25,
    parameter int M_LG = 15                     // words of the memory
);
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction
    int te, tm, mode, wr, rr, few, mw, mr, stop, rstop, run, lat, seed, re, rm, quiet_after;
    logic clk_e = 1'b0, clk_m = 1'b0, rst_e_n = 1'b1, rst_m_n = 1'b1;
    initial begin
        seed = arg("seed", 1); void'($urandom(seed));
        te = arg("te", 1000); tm = arg("tm", 1000); mode = arg("mode", 0); wr = arg("wr", 1024); rr = arg("rr", 1024); few = arg("few", 16); mw = arg("mw", 0); mr = arg("mr", 0); stop = arg("stop", 0); rstop = arg("rstop", 0);
        run = arg("run", 20000); lat = arg("lat", 100); re = arg("re", 20); rm = arg("rm", 35);
        fork
            begin #(arg("pe", 0)); forever #(te / 2) clk_e = !clk_e; end
            begin #(arg("pm", 130)); forever #(tm / 2) clk_m = !clk_m; end
        join
    end
    initial begin #10 {rst_e_n, rst_m_n} = '0; end
    initial begin #20 repeat (re) @(negedge clk_e); rst_e_n = 1'b1; end
    initial begin #20 repeat (rm) @(negedge clk_m); rst_m_n = 1'b1; end

    logic              e_hw_valid, e_hw_ready, e_hr_valid, e_hr_ready, e_hd_valid, m_hw_valid, m_hw_ready, m_hr_valid, m_hr_ready, m_hd_valid, up_e, up_m, e_hw_done;
    logic [A_W-1:0]    e_hw_addr, e_hr_addr, m_hw_addr, m_hr_addr;
    logic [2047:0]     e_hw_data, e_hd_data, m_hw_data, m_hd_data;
    ring_dut #(.NST(NST)) u_dut (.*);

    function automatic logic [2047:0] pat(input int a, input int v);
        automatic logic [31:0] x = a * 32'h9E3779B1 ^ v * 32'h85EBCA6B;
        x = (x ^ (x >> 16)) * 32'h45D9F3B;
        for (int i = 0; i < 64; i++) pat[32*i +: 32] = i == 0 ? a : i == 1 ? v : (x ^ (x >> 11)) + i * 32'h6C078965;
    endfunction

    // ------------------------------------------------------------ strip side
    int     ver [int], serial = 0;              // number of the last write of an address
    int     wa = 0, ra = 0;
    int     want_a [$], want_v [$];
    longint n_w = 0, n_r = 0, n_d = 0, n_dn = 0, bad = 0, cyc_e = 0, w0 = 0, d0 = 0, hot = 0, late = 0;
    logic   up_q = 1'b0, going;
    int     owe = 0, most_owe = 0;              // reads without an answer; +owe=n: no more than n
    int     pause_w = 0, pause_r = 0;
    assign going = cyc_e < longint'(run);
    always @(posedge clk_e) if (rst_e_n) begin
        automatic logic wt = e_hw_valid && e_hw_ready, rd = e_hr_valid && e_hr_ready;
        cyc_e <= cyc_e + 1;
        if (wt) begin
            ver[int'(e_hw_addr)] = int'(e_hw_data[63:32]);
            n_w <= n_w + 1;
        end
        if (rd) begin                           // sees the write of this cycle
            want_a.push_back(int'(e_hr_addr));
            want_v.push_back(ver.exists(int'(e_hr_addr)) ? ver[int'(e_hr_addr)] : 0);
            if (ver.exists(int'(e_hr_addr)) && serial - ver[int'(e_hr_addr)] < 80) hot <= hot + 1;     // the write can still be under way
            n_r <= n_r + 1;
            owe++;
        end
        if (e_hd_valid) begin
            n_d <= n_d + 1;
            owe--;
            if (want_a.size() == 0) begin bad <= bad + 1; $display("%0d: a word that nobody asked for", cyc_e); end
            else begin
                automatic int a = want_a.pop_front(), v = want_v.pop_front(), g = int'(e_hd_data[63:32]);
                // the write that stood there when the read was taken, or a later one of the same address: writes may pass a read, a read never a write
                automatic logic ok = g == 0 ? v == 0 : g >= v && ver.exists(a) && g <= ver[a] && e_hd_data === pat(a, g);
                if (g > v) late <= late + 1;
                if (!ok) begin
                    bad <= bad + 1;
                    if (bad < 5) $display("%0d: read of word %0d brings address %0d version %0d instead of version %0d", cyc_e, a, e_hd_data[31:0], g, v);
                end
            end
        end
        if (e_hw_done) n_dn <= n_dn + 1;
        if (owe > most_owe) most_owe <= owe;
        // next ones
        if (pause_w > 0) pause_w--; else if (mode == 1 && $urandom_range(999) < 10) pause_w = $urandom_range(60);
        if (pause_r > 0) pause_r--; else if (mode == 1 && $urandom_range(999) < 10) pause_r = $urandom_range(60);
        if (!e_hw_valid || e_hw_ready) begin
            automatic logic go = going && pause_w == 0 && $urandom_range(1023) < wr;
            e_hw_valid <= go;
            if (go) begin
                automatic int a = mode == 1 ? $urandom_range(few - 1) : wa;
                serial = serial + 1;
                wa = (wa + 1) % (1 << (M_LG - 1));
                e_hw_addr <= A_W'(a);
                e_hw_data <= pat(a, serial);
            end
        end
        if (!e_hr_valid || e_hr_ready) begin
            automatic logic go = going && pause_r == 0 && $urandom_range(1023) < rr && owe < arg("owe", 1 << 30) && (mode == 1 || n_w > 256);
            e_hr_valid <= go;
            if (go) begin
                e_hr_addr <= A_W'(mode == 1 ? $urandom_range(few - 1) : ra);
                ra = (ra + 1) % (1 << (M_LG - 1));
            end
        end
        if (cyc_e == longint'(run / 5)) begin w0 <= n_w; d0 <= n_d; end
        if (cyc_e == longint'(run)) $display("RATE writes %0.1f GB/s, reads %0.1f GB/s over %0d cycles, periods %0d and %0d ps, stations %0d, most reads open %0d", 256.0 * real'(n_w - w0) * 1000.0 / (real'(run - run / 5) * te), 256.0 * real'(n_d - d0) * 1000.0 / (real'(run - run / 5) * te), run - run / 5, te, tm, NST, most_owe);
        if (cyc_e > longint'(run) + 200 && want_a.size() == 0 && !e_hw_valid && !e_hr_valid && n_mw == n_w && n_dn == n_w || cyc_e > longint'(run) + 60000) begin
            if (want_a.size() != 0) $display("missing: %0d reads without an answer", want_a.size());
            if (n_mw != n_w) $display("missing: %0d of %0d writes have reached the memory", n_mw, n_w);
            if (m_bad != 0) $display("order: %0d writes come in another order or changed", m_bad);
            $display("END %0s seed %0d mode %0d: writes %0d, reads %0d, of them %0d right behind a write to the same word, %0d passed by a later write, wrong %0d, stored pulses %0d", bad == 0 && m_bad == 0 && want_a.size() == 0 && n_mw == n_w && n_dn == n_w ? "good" : "WRONG", seed, mode, n_w, n_r, hot, late, bad, n_dn);
            $finish;
        end
    end else begin e_hw_valid <= 1'b0; e_hr_valid <= 1'b0; end

    // ------------------------------------------------------------ memory side: every write once and in order
    longint n_mw = 0, m_bad = 0;
    int     last_serial = 0;
    always @(posedge clk_m) if (rst_m_n && m_hw_valid && m_hw_ready) begin
        n_mw <= n_mw + 1;
        if (int'(m_hw_data[63:32]) != last_serial + 1 || m_hw_data !== pat(int'(m_hw_addr), int'(m_hw_data[63:32]))) m_bad <= m_bad + 1;
        last_serial <= int'(m_hw_data[63:32]);
    end
    /* verilator lint_off SYNCASYNCNET */
    a_w: assert property (@(posedge clk_m) disable iff (!rst_m_n) m_hw_valid && !m_hw_ready |=> m_hw_valid && $stable({m_hw_addr, m_hw_data[63:0]}));
    a_r: assert property (@(posedge clk_m) disable iff (!rst_m_n) m_hr_valid && !m_hr_ready |=> m_hr_valid && $stable(m_hr_addr));
    /* verilator lint_on SYNCASYNCNET */
`ifdef MEM_REAL
    logic [31:0] n1, n2;
    hbm4_slice #(.A_W(M_LG)) u_mem (.clk(clk_m), .rst_n(rst_m_n), .cfg_rate(10'd256), .cfg_lat(10'd100), .w_valid(m_hw_valid), .w_ready(m_hw_ready), .w_addr(m_hw_addr[M_LG-1:0]), .w_data(m_hw_data),
        .r_valid(m_hr_valid), .r_ready(m_hr_ready), .r_addr(m_hr_addr[M_LG-1:0]), .d_valid(m_hd_valid), .d_data(m_hd_data), .n_w(n1), .n_r(n2));
`else
    logic [2047:0] mem [int];
    typedef struct {longint t; logic [2047:0] d;} back_t;
    back_t  bk [$];
    longint cyc_m = 0;
    int     off = 0, r_off = 0;
    always @(posedge clk_m) begin
        cyc_m <= cyc_m + 1;
        m_hd_valid <= 1'b0;
        if (rst_m_n) begin
            if (m_hw_valid && m_hw_ready) mem[int'(m_hw_addr)] = m_hw_data;
            if (m_hr_valid && m_hr_ready) begin
                automatic longint t = cyc_m + longint'(lat) + (mode == 1 ? longint'($urandom_range(200)) : 0);
                if (bk.size() != 0 && bk[$].t >= t) t = bk[$].t + 1;
                bk.push_back('{t, mem.exists(int'(m_hr_addr)) ? mem[int'(m_hr_addr)] : '0});
            end
            if (bk.size() != 0 && bk[0].t <= cyc_m) begin m_hd_valid <= 1'b1; m_hd_data <= bk[0].d; void'(bk.pop_front()); end
        end
        if (off > 0) off--; else if (stop > 0 && $urandom_range(999) < 5) off = $urandom_range(stop);
        m_hw_ready <= rst_m_n && off == 0 && $urandom_range(999) >= mw;
        if (r_off > 0) r_off--; else if (rstop > 0 && $urandom_range(999) < 3) r_off = $urandom_range(rstop);
        m_hr_ready <= rst_m_n && r_off == 0 && $urandom_range(999) >= mr;         // goes on with reads while writes stand: only the link can keep the order
    end
`endif
endmodule
`default_nettype wire
