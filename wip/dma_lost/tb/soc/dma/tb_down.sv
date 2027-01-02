// tb_down: copies from HBM to flash while the link between the dies is lost now and then.
// Real: chan_port, npu_wr_back (the way back down the strip) and the four npu_host_wr of the compute die's end of the link, which are in the reset of the link; WAY registers in
// each direction between them, as in the strip. Models: HBM, and a flash that takes the beats of a port in the order of its addresses, as AXI says, and answers a page some time
// after its last beat. A loss: the wires stand still, then the end of the link is in reset. As in the base die (hbf_base_die_ch.sv, flush) a page that is not complete is thrown away
// then, a complete one is written, and nobody gets an answer.
// Expected, from the commands and from what the flash has said:
//   - every command that is under way, waits or comes while the link is lost ends then, and none of its pages starts any more. A page of it that has started or was refused before, for want
//     of room (4) or for heat (9), and has not ended is told once with status 14. An answer that was given before the loss counts
//   - if pages of it had not started, the command tells 14 once more for itself: a run with one of these pages, a list with a page of its own range or the number in its own page field
//   - a command is answered when its last page has ended, with 1 if something was told, else with 0; nothing is told if nothing was under way
//   - commands that come after the loss are carried out, every page with its own 64 beats; copies from flash go to nobody here, they come only while the link is lost
//   - nothing goes up while the link is in reset, from the second cycle on
// +seed=, +n= commands, +phase=: 0 a loss at any moment; else at the moment when a page is there: 1 its words come from HBM, 2 its address has just left, 3 its first beat leaves,
// 4 in the middle, 5 its last beat leaves, 6 it waits for its answer, 7 its answer is on its way down, 8 nothing is under way. +loss=0: none. +reset= length of the link's reset in place of 64 to 2,500 cycles. +fault= as in down.py. Prints "ok ..." or what is wrong.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
/* verilator lint_off MULTIDRIVENPROC */
module tb_down #(parameter int BANK_LG = 3, BLK_LG = 3, WAY = 14);
    localparam int A_W = 25, PL_LG = BANK_LG + 2;
    logic clk = 1'b0, rst_n = 1'b0, link_rst_n = 1'b0, up = 1'b0;       // up: the wires between the dies carry something
    always #1 clk = !clk;
    logic          cp_valid = 1'b0, cp_ready, dn_valid, er_valid, cu_ready = 1'b1, hr_valid, hr_ready = 1'b1, hd_valid = 1'b0, lost, win_open = 1'b1;
    logic [75:0]   cp_d = '0;
    logic [7:0]    dn_tag, cs, cs_f;
    logic [3:0]    dn_err, er_code;
    logic [21:0]   er_page;
    logic [1:0]    er_lane;
    logic [2:0]    cu_k;
    logic [127:0]  cu_d;
    logic [A_W-1:0] hr_addr;
    logic [2047:0] hd_data = '0;
    chan_port #(.BLK_LG(BLK_LG), .BANK_LG(BANK_LG)) u_dut (.clk, .rst_n, .lost, .cfg_t_prog(16'd10), .cfg_t_erase(16'd10), .cfg_t_read('0), .cfg_open(8'd64), .cfg_erases(8'd16), .cfg_lo('0), .cfg_hi('1),
        .cp_valid, .cp_ready, .cp_d, .win_open, .win_close_in(16'd1000), .share(8'd255), .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code,
        .s_hw_valid(1'b0), .s_hw_ready(), .s_hw_addr('0), .s_hw_data('0), .s_hr_valid(1'b0), .s_hr_ready(), .s_hr_addr('0), .s_hd_valid(), .s_hd_data(),
        .fw_valid(1'b0), .fw_ready(), .cu_k, .cu_d, .cu_ready, .cs, .hw_valid(), .hw_ready(1'b1), .hw_addr(), .hw_data(), .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data);
`ifdef FAULTS
    initial if (!$value$plusargs("fault=%d", dma_fault::f)) dma_fault::f = 0;
`endif
    // ------------------------------------------------------------ the strip: registers up and down
    logic [WAY-1:0][2:0]   k_q = '0;
    logic [WAY-1:0][127:0] d_q = '0;
    logic [WAY-1:0][7:0]   c_q = '0;
    logic [WAY-1:0]        l_q = '0;
    logic                  now_ = 1'b0;                     // phases: the DMA hears of the loss in the same cycle, so it comes exactly where the test wants it
    always @(posedge clk) begin
        k_q <= {k_q[WAY-2:0], cu_ready ? cu_k : 3'd0}; d_q <= {d_q[WAY-2:0], cu_d};
        c_q <= {c_q[WAY-2:0], cs_f};                   l_q <= {l_q[WAY-2:0], !link_rst_n && rst_n};
    end
    assign cs   = c_q[WAY-1];
    assign lost = l_q[WAY-1] || (now_ && (!link_rst_n || l_q != '0));
    // ------------------------------------------------------------ the end of the link
    logic [3:0]        aw_valid, aw_ready = '0, w_valid, w_ready = '0, fr_a, fr_w, b_v = '0;
    logic [3:0][66:0]  aw;
    logic [3:0][511:0] w;
    logic [3:0][25:0]  b = '0;
    for (genvar p = 0; p < 4; p++) begin : port
        npu_host_wr u_hw (.clk, .rst_n(link_rst_n), .v(k_q[WAY-1] == 3'd1 ? d_q[WAY-1][68:67] == 2'(p) : k_q[WAY-1] == {1'b1, 2'(p)}), .a(k_q[WAY-1] == 3'd1), .d(d_q[WAY-1]),
            .free_a(fr_a[p]), .free_w(fr_w[p]), .aw_valid(aw_valid[p]), .aw_ready(aw_ready[p]), .aw(aw[p]), .w_valid(w_valid[p]), .w_ready(w_ready[p]), .w(w[p]));
    end
    npu_wr_back u_back (.clk, .rst_n, .ask(1'b0), .b_v, .b, .fr({fr_w[3], fr_a[3], fr_w[2], fr_a[2], fr_w[1], fr_a[1], fr_w[0], fr_a[0]}), .ev_v('0), .ev('0), .cs(cs_f));

    // ------------------------------------------------------------ what is known of the pages
    typedef enum int {FREE, WANTED, BEGUN, REFUSED, GOOD, FAILED, GONE, TOLD} state_t;        // REFUSED: it will be sent again; GONE: it must be told with 14
    typedef struct {state_t st; int cmd, word, code; bit sent;} page_t;
    page_t   pg [int];                                      // by channel page
    int      left [256], told [256];                        // of a command, by tag: pages that have not ended, that were told
    bit      live [256], run [256];
    int      full [256], want [256], self_ [256];           // number of the command; -1, or after a loss: pages that will never start; 14 told for the command itself
    int      n, seed, phase, losses_on, n_cmd = 0, n_done = 0, bad = 0, still = 0, idle = 0, n_loss = 0, n_good = 0, n_told = 0, n_err = 0, n_again = 0, n_quiet = 0, n_twice = 0, n_cut = 0, n_self = 0, n_read = 0;
    int      seen [8];                                      // losses that have met a page in this phase
    longint  t = 0;
    task automatic wrong(input string s);
        bad++;
        if (bad < 6) $display("%0d: %s", t, s);
    endtask

    // ------------------------------------------------------------ HBM: words in the order of the requests. Quarter q of word a is {16{4 a + q}}, lists stand apart
    logic [2047:0] list [int];
    int            hq [$]; longint hw [$]; longint h_stop = 0;
    always @(posedge clk) begin
        hr_ready <= $urandom_range(7) != 0;
        hd_valid <= 1'b0;
        if (hr_valid && hr_ready) begin hq.push_back(int'(hr_addr)); hw.push_back(t + longint'($urandom_range(300, 60))); end
        if (hq.size() != 0 && hw[0] <= t && h_stop <= t && $urandom_range(3) != 0) begin
            automatic int a = hq.pop_front();
            void'(hw.pop_front());
            hd_valid <= 1'b1;
            if (list.exists(a)) hd_data <= list[a];
            else for (int q = 0; q < 4; q++) hd_data[512*q +: 512] <= {16{32'(4*a + q)}};
        end
    end

    // ------------------------------------------------------------ flash behind the link
    typedef struct {int page, beats; longint due;} fl_t;
    fl_t          fl [4][$];
    logic [511:0] early [4][$];                             // beats in front of their address
    task automatic beat(input int p, input logic [511:0] d);
        for (int i = 0; i < fl[p].size(); i++) if (fl[p][i].beats < 64) begin
            if (d != {16{32'(4 * pg[fl[p][i].page].word + fl[p][i].beats)}}) wrong($sformatf("page %0d gets %h as beat %0d", fl[p][i].page, d[31:0], fl[p][i].beats));
            fl[p][i].beats++;
            if (fl[p][i].beats == 64) fl[p][i].due = t + ($urandom_range(3) == 0 ? longint'($urandom_range(20)) : longint'($urandom_range(3000, 200)));
            return;
        end
        early[p].push_back(d);
    endtask
    always @(posedge clk) begin
        t++;
        b_v <= '0;
        for (int p = 0; p < 4; p++) begin
            aw_ready[p] <= up && $urandom_range(3) != 0; w_ready[p] <= up && $urandom_range(5) != 0;
            if (link_rst_n && aw_valid[p] && aw_ready[p]) begin
                automatic fl_t x = '{page: int'(aw[p][52:29]), beats: 0, due: 0};
                if (aw[p][66:53] != 14'(x.page >> 2) % (14'd1 << BANK_LG) || aw[p][28:0] != {12'd0, 8'd63, 9'd0} || x.page % 4 != p) wrong($sformatf("bad address %h at port %0d", aw[p], p));
                fl[p].push_back(x);
                while (early[p].size() != 0 && fl[p][$].beats < 64) beat(p, early[p].pop_front());
            end
            if (link_rst_n && w_valid[p] && w_ready[p]) beat(p, w[p]);
            // answers of a port come in any order, one for a port in a cycle
            if (up && link_rst_n) for (int i = 0; i < fl[p].size(); i++) if (fl[p][i].beats == 64 && fl[p][i].due <= t) begin
                automatic int x = fl[p][i].page, c = $urandom_range(99) < 80 ? 0 : $urandom_range(3) != 0 ? ($urandom_range(1) == 1 ? 4 : 9) : 7;
                b_v[p] <= 1'b1;
                b[p]   <= {14'(x >> 2) % (14'd1 << BANK_LG), c != 0 ? 3'd2 : 3'd0, 3'd0, 4'(c), 2'd0};
                if (pg[x].st != BEGUN) wrong($sformatf("page %0d is written, its state is %s", x, pg[x].st.name()));
                pg[x].st   = c == 0 ? GOOD : c == 7 ? FAILED : REFUSED;
                pg[x].code = c;
                pg[x].sent = 1'b0;
                if (c == 0) begin n_good++; left[pg[x].cmd]--; end
                if (pg[x].st == REFUSED) n_again++;
                still = 0;
                fl[p].delete(i);
                break;
            end
        end
    end

    // ------------------------------------------------------------ what the DMA does: pages that start, words that leave, pages that are told, answers
    task automatic cut(input int c);                        // what has not started will never start, what has not ended will be told
        want[c] = 0; n_cut++;
        foreach (pg[x]) if (pg[x].cmd == c) begin
            if (pg[x].st == WANTED) begin want[c]++; left[c]--; end
            if (pg[x].st == BEGUN || pg[x].st == REFUSED) pg[x].st = GONE;
        end
    endtask
    logic        lost_q = 1'b0, begun;
    logic [23:0] begun_p;
    int          ends [$];
    int          words [4], at [4], front [4];              // of the page of a lane whose address has left: words of 128 bits that have left, below 0 if some of the page before it still come; the page, -1: none; the one before it
    assign begun   = u_dut.u_dma.u_wr.start;
    assign begun_p = {u_dut.u_dma.u_wr.c.row, u_dut.u_dma.u_wr.c_pl};
    always @(posedge clk) if (rst_n) begin
        automatic bit any = 0;
        still++;
        if (begun) begin
            automatic int x = int'(begun_p);
            if (!pg.exists(x) || pg[x].st != WANTED && pg[x].st != REFUSED && !(lost && pg[x].st == GONE && !pg[x].sent)) wrong($sformatf("page %0d starts, nobody wants it now", x));
            else if (want[pg[x].cmd] >= 0 && !(lost && lost_q)) wrong($sformatf("page %0d starts, its command has been cut", x));
            else begin                                      // it may start in the cycle in which the DMA hears of the loss, or in the next one
                if (lost && lost_q && pg[x].st == WANTED) begin want[pg[x].cmd]--; left[pg[x].cmd]++; end
                pg[x].st = lost && lost_q ? GONE : BEGUN;
            end
        end
        if (cu_ready && (cu_k == 3'd1 || cu_k[2])) begin
            automatic int p = cu_k == 3'd1 ? int'(cu_d[68:67]) : int'(cu_k[1:0]);
            if (lost && lost_q) wrong("a word goes up while the link is in reset");
            if (cu_k == 3'd1) begin
                automatic int x = int'(cu_d[52:29]);
                if (!lost && (!pg.exists(x) || pg[x].st != BEGUN || pg[x].sent)) wrong($sformatf("the address of page %0d leaves twice, or the page has not started", x));
                if (at[p] >= 0 && words[p] != 256 && words[p] != 252) wrong($sformatf("an address leaves behind %0d words of the page before it", words[p]));    // it may pass the last beat
                pg[x].sent = 1'b1; words[p] = at[p] < 0 ? 0 : words[p] - 256; front[p] = at[p]; at[p] = x;
            end else begin
                if (at[p] < 0 || words[p] == 256) wrong("a beat without an address"); else words[p]++;
            end
        end
        if (lost && !lost_q) begin                          // the DMA hears of it
            automatic bit [7:0] now = '0;
            foreach (pg[x]) if (pg[x].st == BEGUN) begin
                automatic int p = x % 4, k = at[p] == x ? words[p] : front[p] == x && words[p] < 0 ? 256 + words[p] : 256;
                now[!pg[x].sent ? 1 : k <= 0 ? 2 : k <= 4 ? 3 : k < 252 ? 4 : k < 256 ? 5 : 6] = 1'b1;
                any = 1;
            end else if (pg[x].st == GOOD && pg[x].code == 0 && u_back.a_v != '0) now[7] = 1'b1;
            foreach (seen[i]) seen[i] += int'(now[i]);
            foreach (live[c]) if (live[c] && want[c] < 0) begin cut(c); any = 1; end
            n_quiet += int'(!any);
            foreach (at[p]) at[p] = -1;
        end
        if (cp_valid && cp_ready) begin                     // the DMA takes a command
            automatic int c = int'(cp_d[75:68]);
            live[c] = 1;
            if (lost) cut(c);
        end
        lost_q <= lost;
        if (er_valid) begin
            automatic int x = int'({er_page, er_lane});
            still = 0;
            if (pg.exists(x) && (pg[x].st == GONE && er_code == 4'd14 || pg[x].st == FAILED && er_code == 4'(pg[x].code))) begin
                if (er_code == 4'd14) n_told++; else n_err++;
                pg[x].st = TOLD; told[pg[x].cmd]++; left[pg[x].cmd]--;
            end else begin                                  // the command for itself
                automatic int c = (x >> 7) % 256;
                if (er_code != 4'd14 || !live[c] || full[c] != x >> 7 || want[c] < int'(run[c]) || self_[c] != 0 || run[c] && (!pg.exists(x) || pg[x].st != WANTED))
                    wrong($sformatf("page %0d is told with status %0d, its state is %s", x, er_code, pg.exists(x) ? pg[x].st.name() : "unknown"));
                self_[c]++; n_self++;
            end
        end
        if (dn_valid) begin
            still = 0;
            if (!live[dn_tag] || left[dn_tag] != 0 || dn_err != 4'(told[dn_tag] + self_[dn_tag] != 0) || self_[dn_tag] != int'(want[dn_tag] > 0) && (run[dn_tag] || want[dn_tag] != 0))      // a list may not know yet that nothing more comes
                wrong($sformatf("command %0d is answered with %0d, %0d of its pages have not ended, %0d were told, %0d can never start, told for itself %0d", dn_tag, dn_err, left[dn_tag], told[dn_tag], want[dn_tag], self_[dn_tag]));
            ends.delete();
            foreach (pg[x]) if (pg[x].cmd == int'(dn_tag)) ends.push_back(x);
            foreach (ends[i]) pg.delete(ends[i]);
            live[dn_tag] = 0; n_done++;
        end
        if (still == 60_000) begin
            wrong($sformatf("stuck, %0d of %0d commands are answered; places %0d %0d %0d %0d, pages without an answer %0d", n_done, n, u_dut.u_dma.u_wr.t_w[0], u_dut.u_dma.u_wr.t_w[1],
                u_dut.u_dma.u_wr.t_w[2], u_dut.u_dma.u_wr.t_w[3], u_dut.u_dma.u_wr.n_open));
            finish_();
        end
        idle = n_done == n_cmd && !cp_valid ? idle + 1 : 0;
        if (n_done == n && idle > 3000) finish_();
    end
    task automatic finish_();
        for (int p = 0; p < 4; p++) if (bad == 0 && (fl[p].size() != 0 || early[p].size() != 0)) wrong("something is left in the flash");
        $display("%0s seed %0d phase %0d: %0d of %0d commands, %0d cycles, %0d pages written, %0d told as lost, %0d as failed, %0d times sent again; %0d commands cut, %0d of them before all had started, %0d came from flash; %0d losses, %0d of them right behind another, %0d with nothing under way, by phase %0d %0d %0d %0d %0d %0d %0d",
            bad == 0 ? "ok" : "WRONG", seed, phase, n_done, n, t, n_good, n_told, n_err, n_again, n_cut, n_self, n_read, n_loss, n_twice, n_quiet, seen[1], seen[2], seen[3], seen[4], seen[5], seen[6], seen[7]);
        $finish;
    endtask

    // ------------------------------------------------------------ commands: a run or a list, in the window or not; ten in a row, then all have to end before the next ones come
    logic cp_go = 1'b0;
    always @(posedge clk) cp_go <= cp_valid && cp_ready;
    always @(negedge clk) if (rst_n) begin
        cu_ready = $urandom_range(9) < 8 && !(t % 2048 < 400);              // now and then the results of the tiles have the wires for a while
        if ($urandom_range(4000) == 0) win_open = !win_open;
        if (!cp_valid || cp_go) begin
            cp_valid = n_cmd < n && $urandom_range(50) == 0 && !live[n_cmd % 256] && (n_cmd % 10 != 0 || n_done == n_cmd && idle > 2500 + (n_cmd % 20) * 200);
            if (cp_valid) begin
                automatic int c = n_cmd % 256, at_ = 128 * n_cmd + $urandom_range(7), word = 4096 * (n_cmd + 1), many = $urandom_range(40, 1), i = 0;
                automatic bit ls = $urandom_range(2) == 0;
                automatic bit rd = lost && l_q[WAY-2 -: 3] == '1 && cp_ready && $urandom_range(3) == 0;       // while the link is lost: from flash, too
                left[c] = 0; told[c] = 0; full[c] = n_cmd; want[c] = -1; self_[c] = 0; run[c] = !ls;
                n_read += int'(rd);
                if (!ls) begin
                    for (int k = 0; k < many; k++) begin pg[at_ + k] = '{st: WANTED, cmd: c, word: word + 16 * k, code: 0, sent: 0}; left[c]++; end
                    cp_d = {8'(c), 1'($urandom_range(1)), 1'b0, !rd, 22'(at_ >> 2), 2'(at_), 25'(word), 16'(many)};
                end else begin                                              // items of up to 8 pages with gaps between them
                    automatic logic [2047:0] l = '1;
                    many = $urandom_range(8, 1);
                    for (i = 0; i < many; i++) begin
                        automatic int k = $urandom_range(8, 1);
                        for (int j = 0; j < k; j++) begin pg[at_ + j] = '{st: WANTED, cmd: c, word: word + 16 * (j + 8 * i), code: 0, sent: 0}; left[c]++; end
                        l[64*i +: 64] = {7'd0, 25'(word + 128 * i), 1'b0, 7'(k - 1), 2'(at_), 22'(at_ >> 2)};
                        at_ += k + $urandom_range(3);
                    end
                    list[word + 2048] = l;
                    at_ = 128 * n_cmd + 127;                                // the page field of a list means nothing; it comes back if the list never begins
                    cp_d = {8'(c), 1'($urandom_range(1)), 1'b1, !rd, 22'(at_ >> 2), 2'(at_), 25'(word + 2048), 16'($urandom_range(1) == 1 ? many : 32)};
                end
                n_cmd++;
            end
        end
    end

    // ------------------------------------------------------------ losses
    int gap, lane_, short_;
    bit hit;
    task automatic loss(input bit at_once);
        if (!at_once) begin up = 1'b0; repeat ($urandom_range(1) == 1 ? $urandom_range(20) : $urandom_range(1500)) @(posedge clk); end
        #0.1;
        now_ = at_once; up = 1'b0; link_rst_n = 1'b0; n_loss++;
        if ($urandom_range(3) == 0) h_stop = t + 4000;                      // HBM keeps the words of a page that is gone for longer than all the rest takes
        for (int p = 0; p < 4; p++) begin fl[p].delete(); early[p].delete(); end
        repeat (short_ != 0 ? short_ : $urandom_range(3) == 0 ? $urandom_range(2500, 64) : $urandom_range(200, 64)) @(posedge clk);
        #0.1 link_rst_n = 1'b1;
        repeat ($urandom_range(2) == 0 ? 1 : $urandom_range(1500)) @(posedge clk);          // the training of the link: words wait at its end
        #0.1 up = 1'b1;
        repeat (WAY + 2) @(posedge clk);
        now_ = 1'b0;
    endtask
    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("n=%d", n)) n = 60;
        if (!$value$plusargs("phase=%d", phase)) phase = 0;
        if (!$value$plusargs("loss=%d", losses_on)) losses_on = 1;
        if (!$value$plusargs("reset=%d", short_)) short_ = 0;
        void'($urandom(seed));
        foreach (at[p]) at[p] = -1;
        repeat (2 * WAY + 4) @(posedge clk);         // longer than the way: its registers are in this reset too
        #0.1 rst_n = 1'b1; link_rst_n = 1'b1;
        repeat (40) @(posedge clk);
        up = 1'b1;
        while (losses_on != 0) begin
            repeat ($urandom_range(12_000, 1500)) @(posedge clk);
            if (phase != 0) begin                                           // wait for a page that is there
                hit = 1'b0;
                lane_ = $urandom_range(3);
                gap = $urandom_range(252, 5);
                for (int i = 0; i < 20_000 && !hit; i++) begin
                    @(negedge clk);
                    unique case (phase)
                        1: hit = u_dut.u_dma.u_wr.f_on[lane_] || u_dut.u_dma.u_wr.miss[lane_];
                        2: hit = at[lane_] >= 0 && words[lane_] <= 0;
                        3: hit = at[lane_] >= 0 && words[lane_] == 1 + gap % 3;
                        4: hit = at[lane_] >= 0 && words[lane_] == gap;
                        5: hit = at[lane_] >= 0 && words[lane_] == 252 + gap % 4;
                        6: hit = fl[lane_].size() != 0 && fl[lane_][0].beats == 64;
                        7: hit = u_back.a_v[lane_] || u_back.cnt != '0;
                        default: hit = idle > 100;
                    endcase
                end
                if (hit) begin @(posedge clk); loss(1'b1); end
            end else loss(1'b0);
            if ($urandom_range(2) == 0) begin                               // a second one close behind it
                gap = 1 << $urandom_range(11);
                repeat ($urandom_range(2 * gap, 1)) @(posedge clk);
                n_twice++;
                loss(1'b0);
            end
        end
    end
endmodule
`default_nettype wire
