// tb_dma_lost: what a lost link does to the copies from HBM to flash. Real: chan_dma_wr (the DMA in work) and the four npu_host_wr of the compute die's end of the
// link, which are in the reset of the link. Models: HBM (words come after a while, not every cycle), and behind npu_host_wr a flash that takes the beats of a port in the
// order of its addresses, as AXI says, and answers a page some time after its last beat. A lost link: the wires stand still (nothing is taken), then the link's
// circuits are in reset for a while, and everything that was behind them is forgotten: pages under way get no answer.
// With `define LOST the DMA has the input `lost` (level, HOPS cycles late) and has to tell every page without an answer with status 14.
// +stall=: cycles between the loss of the wires and the reset of the own end (-1: 200 to 2200); +rst=: length of that reset (-1: 16 to 2016).
// Beat b of page n is {n, b}, so a page that is written with the beats of another one is seen.
`default_nettype none
`timescale 1ns/1ps
module tb_dma_lost2;
    localparam int HOPS = 14;                               // registers of the strip between DMA and link end, each way
    localparam int A_W = 25, BLK_LG = 10, BANK_LG = 5, PL_LG = 7, P_W = 1 + 8 + (22 - BANK_LG) + A_W;
    int   loss, hbm_pm, total;
    logic clk = 0, rst_n = 0, up = 0, link_rst_n = 0;     // up: the wires carry something
    always #0.5 clk = !clk;
    logic [1:0] ru_v, ad_v, dec, bad; logic [1:0][21:0] ru_page; logic [1:0][1:0] ru_lane; logic [1:0][A_W-1:0] ru_gb;
    logic up_v; logic [2:0] up_k; logic [127:0] up_d; logic [3:0] fr_w, fr_a; logic an_v; logic [1:0] an_lane; logic [4:0] an_bank; logic [3:0] an_code;
    logic er_v; logic [21:0] er_page; logic [1:0] er_lane; logic [3:0] er_code; logic [3:0] rq_v, rq_r, here; logic [3:0][A_W-1:0] rq_a; logic soon; logic [3:0][2:0] wa;
    logic bf_v, bf_hold; logic [6:0] bf_a; logic [511:0] bf_d; logic p_we, p_re; logic [PL_LG-1:0] p_wa, p_ra; logic [P_W-1:0] p_wd, p_rd, pm [1 << PL_LG];
    int   next = 0;                                         // next page of the copy
    assign ru_v = {1'b0, next < total}; assign ru_page = {22'd0, 22'(next >> 2)}; assign ru_lane = {2'd0, 2'(next)};
    assign ru_gb = {A_W'(0), A_W'((next >> 2) << 6)};       // chan_dma_wr adds {lane, 4'd0}: word 16 n of 256 bytes
    logic [3:0] fr_wd, fr_ad; logic an_vd; logic [1:0] an_laned; logic [4:0] an_bankd; logic [3:0] an_coded;
    logic upv; logic [2:0] upk; logic [127:0] upd;          // at the end of the link
    logic [130+1-1:0] uq [HOPS]; logic [18:0] dq [HOPS+1]; logic [HOPS:0] lq;
    always @(posedge clk) begin
        uq[0] <= {up_v, up_k, up_d[126:0]}; dq[0] <= {fr_w, fr_a, an_v, an_lane, an_bank, an_code[2:0]}; lq <= {lq[HOPS-1:0], !link_rst_n && rst_n};
        for (int i = 1; i < HOPS; i++) begin uq[i] <= uq[i-1]; dq[i] <= dq[i-1]; end
        if (!rst_n) begin for (int i = 0; i < HOPS; i++) begin uq[i] <= '0; dq[i] <= '0; end lq <= '0; end
    end
    logic [127:0] updq [HOPS];
    always @(posedge clk) begin updq[0] <= up_d; for (int i = 1; i < HOPS; i++) updq[i] <= updq[i-1]; end
    assign {upv, upk} = uq[HOPS-1][130:127]; assign upd = updq[HOPS-1];
    assign {fr_wd, fr_ad, an_vd, an_laned, an_bankd, an_coded} = {dq[HOPS-1][18:3], 1'b0, dq[HOPS-1][2:0]};
    int n_told = 0, n_other = 0;
    always @(posedge clk) if (rst_n && er_v) begin if (er_code == 4'd14) n_told++; else n_other++; end
    chan_dma_wr dut (.clk,
`ifdef LOST
        .lost(lq[HOPS-1]),
`endif
         .rst_n, .share(8'd128), .cfg_open(8'd128), .cfg_erases(8'd16), .win_ok(1'b0), .win_ok0(1'b0), .ru_v, .ru_page, .ru_lane, .ru_gb, .ad_v, .dec, .bad,
        .up_v, .up_r(1'b1), .up_k, .up_d, .fr_w(fr_wd), .fr_a(fr_ad), .an_v(an_vd), .an_lane(an_laned), .an_bank(an_bankd), .an_code(an_coded), .er_v, .er_r(1'b1), .er_page, .er_lane, .er_code, .rq_v, .rq_r, .rq_a, .soon,
        .here, .wa, .bf_v, .bf_r(1'b1), .bf_a, .bf_hold, .bf_d, .p_we, .p_wa, .p_wd, .p_re, .p_ra, .p_rd);
    always @(posedge clk) begin
        if (p_we) pm[p_wa] <= p_wd;
        if (p_re) p_rd <= pm[p_ra];
        if (rst_n && ad_v[0]) next <= next + 1;
    end
    // HBM: one word per lane at a time, after 100 to 200 cycles; the buffer keeps the address of the word
    logic [A_W-1:0] buff [4][8]; logic [A_W-1:0] q [4][$]; int wait_ [4];
    always @(posedge clk) begin
        rq_r <= '1; here <= '0;
        for (int p = 0; p < 4; p++) begin
            if (!rst_n) begin wait_[p] = 100; end
            else begin
                if (rq_v[p] && rq_r[p]) q[p].push_back(rq_a[p]);
                if (wait_[p] > 0) wait_[p]--;
                else if (q[p].size() != 0 && !here[p] && int'($urandom_range(999)) < hbm_pm) begin
                    buff[p][wa[p]] <= q[p].pop_front(); here[p] <= 1'b1;
                end
            end
        end
        if (bf_v) bf_d <= {16{7'd0, buff[bf_a[6:5]][bf_a[4:2]]}} ^ 512'(bf_a[1:0]) << 508;       // {word, quarter}
    end
    // the end of the link and the flash
    logic [3:0] awv, awr, wv, wr; logic [3:0][66:0] aw; logic [3:0][511:0] wd;
    typedef struct {int page; int beats; int wrong; int due;} pg_t;
    pg_t open_ [4][$]; pg_t done [$]; int now = 0, n_ans = 0, n_wrong_pages = 0, n_lost_pages = 0, stray = 0, last_ans = 0;
    int  n_lane [4];
    for (genvar p = 0; p < 4; p++) begin : port
        npu_host_wr u (.clk, .rst_n(link_rst_n), .v(upv && (upk == 3'd1 ? upd[68:67] == 2'(p) : upk == {1'b1, 2'(p)})), .a(upk == 3'd1), .d(upd), .free_a(fr_a[p]), .free_w(fr_w[p]),
            .aw_valid(awv[p]), .aw_ready(awr[p]), .aw(aw[p]), .w_valid(wv[p]), .w_ready(wr[p]), .w(wd[p]));
    end
    logic [511:0] early [4][$];                             // beats that have come n_before an address
    task automatic beat(input int p, input logic [511:0] d);
        for (int i = 0; i < open_[p].size(); i++) if (open_[p][i].beats < 64) begin
            automatic int w = 16 * open_[p][i].page + open_[p][i].beats / 4;
            if (d[31:0] != 32'(w) || d[509:508] != 2'(open_[p][i].beats)) open_[p][i].wrong++;
            open_[p][i].beats++;
            if (open_[p][i].beats == 64) open_[p][i].due = now + 2000 + int'($urandom_range(500));
            return;
        end
        early[p].push_back(d);
    endtask
    logic [2:0] gap;
    always @(posedge clk) begin
        now++;
        an_v <= 1'b0; an_code <= '0; gap <= gap - 3'(gap != '0);
        for (int p = 0; p < 4; p++) begin
            awr[p] <= up && $urandom_range(3) != 0; wr[p] <= up && $urandom_range(3) != 0;
            if (link_rst_n && awv[p] && awr[p]) begin
                automatic pg_t x; x.page = int'(aw[p][52:29]); x.beats = 0; x.wrong = 0; x.due = 0;
                open_[p].push_back(x);
                while (early[p].size() != 0 && open_[p][$].beats < 64) beat(p, early[p].pop_front());
            end
            if (link_rst_n && wv[p] && wr[p]) beat(p, wd[p]);
        end
        if (up && gap == '0) for (int p = 0; p < 4; p++) if (open_[p].size() != 0 && open_[p][0].beats == 64 && open_[p][0].due <= now) begin
            automatic pg_t x = open_[p].pop_front();
            an_v <= 1'b1; an_lane <= 2'(x.page); an_bank <= 5'(x.page >> 2); gap <= 3'd4;
            n_ans++; n_lane[p]++; last_ans = now;
            if (x.wrong != 0) begin n_wrong_pages++; if (n_wrong_pages <= 2) $display("  page %0d answered as good at %0d ns, %0d of 64 beats wrong", x.page, now, x.wrong); end
            break;
        end
    end
    int seed, n_before, at, stall, rstl;
    logic [3:0][1:0] ta, tw;
    initial begin
        void'($value$plusargs("seed=%d", seed));
        if (!$value$plusargs("loss=%d", loss)) loss = 1;
        if (!$value$plusargs("hbm=%d", hbm_pm)) hbm_pm = 300;
        if (!$value$plusargs("pages=%d", total)) total = 1000;
        if (!$value$plusargs("stall=%d", stall)) stall = -1;
        if (!$value$plusargs("rst=%d", rstl)) rstl = -1;
        #10 link_rst_n = 1; rst_n = 1; #10 up = 1;
        repeat (20000 + int'($urandom_range(5000))) @(posedge clk);
        n_before = n_ans; at = now;
        if (loss != 0) begin
            if (stall != 0) begin up = 0; repeat (stall > 0 ? stall : 200 + int'($urandom_range(2000))) @(posedge clk); end          // until the program has reset the own end
            #0.1 link_rst_n = 0; up = 0;
            for (int p = 0; p < 4; p++) begin n_lost_pages += open_[p].size(); open_[p].delete(); early[p].delete(); end
            repeat (rstl > 0 ? rstl : 16 + int'($urandom_range(2000))) @(posedge clk);                   // link training included
            #0.1 link_rst_n = 1; #20 up = 1;
        end
        for (int i = 0; i < 400 && n_ans + n_told < total; i++) repeat (1000) @(posedge clk);
        $display("seed %0d, loss %0d, stall %0d, reset %0d, HBM %0d: %0d pages told with status 14, %0d with others; %0d pages answered before %0d ns, %0d after it, the last one %0d ns after it; %0d pages without an answer; %0d of %0d pages started; places at the end: addresses %0d %0d %0d %0d, beats %0d %0d %0d %0d; n_open %0d; pages answered as good with beats of another page: %0d: %s",
            seed, loss, stall, rstl, hbm_pm, n_told, n_other, n_before, at, n_ans - n_before, last_ans - at, n_lost_pages, next, total, dut.t_a[0], dut.t_a[1], dut.t_a[2], dut.t_a[3], dut.t_w[0], dut.t_w[1], dut.t_w[2], dut.t_w[3], dut.n_open, n_wrong_pages,
            n_ans + n_told == total && n_wrong_pages == 0 && n_told >= n_lost_pages ? "PASS" : n_wrong_pages != 0 ? "WRONG CONTENTS" : "STANDS STILL");
        $finish;
    end
endmodule
`default_nettype wire
