// tb_lost: hbf_rd_lane_ctl with the proposed input `lost`, against a link that is lost at random moments, also while pages are read a second time.
//
// The link end is modelled as npu_host behaves: in its reset (lost = 1) it says "ready" and forgets the address; answers under way vanish at once.
// Every page needs `need` further reads with other levels (0 to MAXN, the lane allows 7) and is refused `late` times first ("later"). So no page may ever be given up.
// Checked: every page comes once, in order, all 64 beats of the last request; no event "lost"; no page is asked for twice at the same time; nothing stands still.
`timescale 1ns/1ps
`default_nettype none
module tb_lost;
    localparam int BANK_LG = 5, SLOT_LG = 6, LATER_LG = 6, ROUNDS_LG = 10, NSLOT = 1 << SLOT_LG;
    int mix = 4, maxn = 3, gap = 3000, cmds = 400, lossy = 1, later_pm = 50, need_pm = 200;
    logic clk = 0, rst_n = 0, lost = 0;
    always #0.5 clk = ~clk;
    logic cmd_valid = 0, cmd_ready, ar_valid, ar_ready, r_valid, r_v = 0, buf_we, buf_re, w_pop = 0, ev_fatal, ev_refresh;
    logic [21:0] cmd_page = 0, ev_page; logic [15:0] cmd_groups = 1; logic [13:0] ar_id, r_id = 0; logic [35:0] ar_addr; logic [7:0] ar_len;
    logic [8:0] ar_user, r_user = 0; logic [SLOT_LG+5:0] buf_waddr, buf_raddr; logic [3:0] ev_code;
    logic [63:0] r_data = 0, d1, d2, mem [NSLOT * 64];
    logic stall = 0;
    assign ar_ready = lost || !stall;
    assign r_valid  = r_v && !lost;
    hbf_rd_lane_ctl #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(8), .LATER_LG(LATER_LG), .ROUNDS_LG(ROUNDS_LG), .DEPTH(64)) dut (
        .clk, .rst_n, .lane_id(2'd1), .cfg_burst(1'b1), .lost, .cmd_valid, .cmd_ready, .cmd_page, .cmd_groups, .cmd_grp_pages(7'd1), .cmd_replay(8'd1),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_id, .r_user, .buf_we, .buf_waddr, .buf_re, .buf_raddr, .w_pop,
        .ev_fatal, .ev_refresh, .ev_code, .ev_page);

    typedef struct {int page, slot, stage, at, beat, bad; bit later;} job_t;
    job_t      q [$];                               // under way
    int        want [$];                            // pages in the order of the commands
    int        need [int], late [int];              // of a page, for the rest of the run
    int        n_ar = 0, n_words = 0, n_fatal = 0, n_loss = 0, n_hit = 0, n_retry = 0, n_later = 0, fifo = 0, beat = 0, quiet = 0, now = 0, serial = 0, left = 0, next = 0, n_cmd = 0, bad = 0, sum = 0;
    int        hit_retry = 0;                       // losses that hit a page during its second or later read
    bit        out [NSLOT];                         // an address of this place is under way
    function automatic int rnd(int a, int b); return $urandom_range(b, a); endfunction
    task automatic fail(string s); $display("%0t FAIL: %s", $time, s); bad++; if (bad > 5) begin $display("RESULT %0d wrong, %0d pages given up, %0d losses: FAIL", bad, n_fatal, n_loss); $finish; end endtask

    always_ff @(posedge clk) begin
        d1 <= r_data; d2 <= d1;
        if (buf_we) mem[buf_waddr] <= d2;
    end
    always @(posedge clk) if (rst_n) begin
        now++;
        // ---------------- losses
        if (lossy != 0) begin
            if (left == 0) begin
                if (now >= next) begin
                    lost <= 1; left = rnd(16, 200); n_loss++;
                    if (q.size() != 0) n_hit++;
                    foreach (q[i]) if (q[i].stage != 0) begin hit_retry++; break; end
                    q.delete(); foreach (out[i]) out[i] = 0;
                end
            end else begin
                left--;
                if (left == 0) begin lost <= 0; next = now + rnd(1, 2 * gap); end
            end
        end
        // ---------------- addresses: what is taken in the reset is forgotten; the one of the edge at which the reset begins still finds the link alive, and is lost with it
        if (ar_valid && ar_ready) begin
            automatic int s = int'(ar_id[6 +: SLOT_LG]), p = int'(ar_addr[35:14]);
            n_ar++;
            if (ar_id[13:12] != 2'd1 || ar_addr[13:12] != 2'd1 || ar_addr[11:0] != 0 || ar_len != 63) fail("address");
            if (!lost && left == 0) begin
                automatic job_t j;
                if (out[s]) fail($sformatf("place %0d is asked for twice at the same time", s));
                out[s] = 1;
                if (!need.exists(p)) begin need[p] = rnd(0, 999) < need_pm ? rnd(1, maxn) : 0; late[p] = rnd(0, 999) < later_pm ? rnd(1, 3) : 0; end
                j = '{page: p, slot: s, stage: int'(ar_user[8:6]), at: now + rnd(100, 600), beat: 0, bad: 0, later: 0};
                if (late[p] > 0) begin j.later = 1; late[p]--; n_later++; end
                if (j.stage != 0) n_retry++;
                q.push_back(j);
            end
        end
        stall <= rnd(0, 9) < 2;
        // ---------------- answers: a beat of any page whose time has come
        r_v <= 0;
        if (!lost && left == 0 && rnd(0, 9) < 9) begin
            automatic int k = -1;
            for (int t = 0; t < 4 && k < 0 && q.size() != 0; t++) begin automatic int i = rnd(0, q.size() < mix ? q.size() - 1 : mix - 1); if (q[i].at <= now) k = i; end     // beats of up to `mix` pages alternate
            if (k >= 0) begin
                automatic int st = q[k].later ? 10 : q[k].stage < need[q[k].page] && (q[k].beat == 63 || q[k].beat % 7 == 3) ? 6 : 0;
                r_v    <= 1;
                r_id   <= {2'd1, 6'(q[k].slot), 6'd0};
                r_user <= {st == 6 ? 3'(q[k].stage + 1) : 3'd0, 4'(st), 2'b00};
                r_data <= {32'(q[k].later || q[k].stage < need[q[k].page] ? 1 : 0), 24'(q[k].page), 8'(q[k].beat)};
                if (q[k].beat == 63) begin out[q[k].slot] = 0; q.delete(k); end else q[k].beat++;
            end
        end
        // ---------------- words that leave
        if (buf_re) begin
            automatic logic [63:0] d = buf_we && buf_waddr == buf_raddr ? d2 : mem[buf_raddr];
            if (want.size() == 0) fail("a word nobody asked for");
            else if (d !== {32'd0, 24'(want[0]), 8'(beat)}) fail($sformatf("page %0d beat %0d: %h", want[0], beat, d));
            n_words++; fifo++; quiet = 0;
            if (beat == 63) begin beat = 0; void'(want.pop_front()); end else beat++;
        end else if (want.size() != 0) quiet++;
        w_pop <= 0;
        if (fifo > 0 && rnd(0, 9) < 8) begin w_pop <= 1; fifo--; end
        if (ev_fatal) begin n_fatal++; if (n_fatal <= 3) $display("%0t page %0d given up, code %0d; it needs %0d more reads, the lane allows 7", $time, ev_page, ev_code, need[int'(ev_page)]); end
        if (quiet > 200_000) begin fail($sformatf("stands still, %0d pages wanted", want.size())); $display("RESULT stands still after %0d words, %0d losses", n_words, n_loss); $fatal(1); end
        // ---------------- commands
        if (cmd_valid && cmd_ready) begin
            for (int g = 0; g < int'(cmd_groups); g++) want.push_back(int'(cmd_page) + g);
            cmd_valid <= 0; n_cmd++;
        end else if (!cmd_valid && n_cmd < cmds && rnd(0, 99) < 5) begin
            cmd_valid <= 1; cmd_page <= 22'(serial); cmd_groups <= 16'(rnd(1, 40)); serial += 40;
        end
        if (n_cmd == cmds && !cmd_valid && want.size() == 0) begin
            $display("RESULT %0d commands, %0d words right, %0d losses (%0d with pages under way, %0d of them during a repeated read), %0d addresses, %0d repeated reads, %0d refused, %0d pages given up: %s",
                     n_cmd, n_words, n_loss, n_hit, hit_retry, n_ar, n_retry, n_later, n_fatal, bad == 0 && n_fatal == 0 ? "PASS" : "FAIL");
            $finish;
        end
    end
    initial begin
        void'($value$plusargs("mix=%d", mix)); void'($value$plusargs("maxn=%d", maxn)); void'($value$plusargs("gap=%d", gap)); void'($value$plusargs("cmds=%d", cmds)); void'($value$plusargs("lossy=%d", lossy));
        void'($value$plusargs("later_pm=%d", later_pm)); void'($value$plusargs("need_pm=%d", need_pm));
        next = 500;
        repeat (4) @(posedge clk);
        rst_n <= 1;
    end
endmodule
`default_nettype wire
