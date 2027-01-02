// tb_reply: chan_port alone, and the flash end of the strip played by hand. For every order of a copy the pages that were lost are told in one row
// with the reply behind the last of them, without a gap: npu_wr_back.sv allows that, but in the bench of the whole channel it hardly ever happens,
// because there a lost page is told long before the last word of its order. Every one of them must still be counted for its command.
// +seed=, +n= commands, +fault= as in mutate.py. Prints "ok ..." or what is wrong.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_reply;
    logic clk = 1'b0, rst_n = 1'b0;
    always #1 clk = !clk;
    logic          cp_valid = 1'b0, cp_ready, dn_valid, er_valid, fw_valid = 1'b0, fw_ready, cu_ready = 1'b1, hw_valid, hw_ready = 1'b1, hr_valid;
    logic [75:0]   cp_d = '0;
    logic [7:0]    dn_tag, cs = '0;
    logic [3:0]    dn_err, er_code;
    logic [21:0]   er_page;
    logic [1:0]    er_lane;
    logic [2:0]    cu_k;
    logic [127:0]  cu_d;
    logic [24:0]   hw_addr, hr_addr;
    logic [2047:0] hw_data;
    logic          s_hw_ready, s_hr_ready, s_hd_valid;
    logic [2047:0] s_hd_data;
    chan_port #(.BLK_LG(3), .BANK_LG(3)) u_dut (.clk, .rst_n, .lost(1'b0), .cfg_t_prog(16'd10), .cfg_t_erase(16'd10), .cfg_t_read('0), .cfg_open(8'd64), .cfg_erases(8'd16), .cfg_lo('0), .cfg_hi('1),
        .cp_valid, .cp_ready, .cp_d, .win_open(1'b0), .win_close_in('0), .share(8'd255), .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code,
        .s_hw_valid(1'b0), .s_hw_ready, .s_hw_addr('0), .s_hw_data({64{32'(words)}}), .s_hr_valid(1'b0), .s_hr_ready, .s_hr_addr('0), .s_hd_valid, .s_hd_data,
        .fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs, .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready(1'b1), .hr_addr, .hd_valid(1'b0), .hd_data('0));
`ifdef FAULTS
    initial if (!$value$plusargs("fault=%d", dma_fault::f)) dma_fault::f = 0;
`endif

    typedef struct {int page, n, asked; int lost [$];} order_t;         // page of lane 0 in the flash, pages, those that are lost
    order_t     todo [$], wait_ [$];                                    // orders whose words must still come; whose question must still be answered
    int         first [256], count [256], want [256], got [256];        // by tag
    int         n, seed, n_cmd = 0, n_done = 0, bad = 0, words = 0, questions = 0, told = 0, still = 0;
    logic [3:0] msg [$];                                                // words of 4 bits that go down
    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("n=%d", n)) n = 200;
        void'($urandom(seed));
        repeat (10) @(posedge clk);
        @(negedge clk) rst_n = 1'b1;
    end
    function automatic int tag_of(input int page);                      // the command that wants this page, or -1
        for (int t = 0; t < 256; t++) if (count[t] != 0 && page >= first[t] && page < first[t] + count[t]) return t;
        return -1;
    endfunction
    always @(posedge clk) if (rst_n) begin
        still++;
        if (cp_valid && cp_ready) still = 0;
        if (cu_ready && cu_k == 3'd2) begin                             // an order: {groups - 1, page of a lane}
            automatic order_t o;
            o.page = int'(cu_d[21:0]) * 4; o.n = (int'(cu_d[24:22]) + 1) * 4; o.asked = 0;
            for (int i = 0; i < o.n; i++) if ($urandom_range(o.n - 1) < 2) begin              // also one that only the group has, not the command: it does not count
                o.lost.push_back(o.page + i);
                if (tag_of(o.page + i) >= 0) want[tag_of(o.page + i)]++;
            end
            o.lost.shuffle();
            words += o.n * 16;                                          // a word is a beat of all four lanes
            wait_.push_back(o);
            still = 0;
        end
        if (cu_ready && cu_k == 3'd3) begin                             // the question: the pages that were lost, and right behind them the reply
            automatic order_t o = wait_.pop_front();
            foreach (o.lost[i]) begin
                automatic logic [31:0] m = {2'b11, 2'(o.lost[i]), 2'b00, 4'h7, 22'(o.lost[i] >> 2)};
                for (int k = 7; k >= 0; k--) msg.push_back(m[4*k +: 4]);
                told++;
            end
            msg.push_back(4'b0001);
            questions++;
            still = 0;
        end
        if (fw_valid && fw_ready) words--;
        if (er_valid) begin
            automatic int t = tag_of(int'({er_page, er_lane}));
            if (t < 0 || er_code != 4'h7) begin bad++; $display("%0t: page %0d with status %0d is told, nobody asked for it", $time, {er_page, er_lane}, er_code); end else got[t]++;
        end
        if (dn_valid) begin
            if (got[dn_tag] != want[dn_tag] || dn_err != 4'(want[dn_tag] != 0)) begin
                bad++;
                if (bad < 5) $display("%0t: command %0d is answered with %0d and %0d lost pages, %0d were lost", $time, dn_tag, dn_err, got[dn_tag], want[dn_tag]);
            end
            count[dn_tag] = 0; n_done++;
            still = 0;
        end
        if (n_done == n || still > 20_000) begin
            if (still > 20_000) begin bad++; $display("%0t: stuck, %0d of %0d commands are answered", $time, n_done, n); end
            $display("%0s %0d commands, %0d orders, %0d lost pages told right before a reply", bad == 0 ? "ok" : "WRONG", n_done, questions, told);
            $finish;
        end
    end
    always @(negedge clk) if (rst_n) begin
        if (!cp_valid || cp_go) begin
            cp_valid = n_cmd < n && $urandom_range(3) == 0 && count[n_cmd % 256] == 0;
            if (cp_valid) begin                                         // pages that no other command under way wants
                automatic int t = n_cmd % 256;
                first[t] = n_cmd * 64 + $urandom_range(3); count[t] = $urandom_range(40, 1); want[t] = 0; got[t] = 0;
                cp_d = {8'(t), 3'b000, 22'(first[t] >> 2), 2'(first[t]), 25'(n_cmd * 1024), 16'(count[t])};
                n_cmd++;
            end
        end
        fw_valid = words > 0 && $urandom_range(7) != 0;
        cu_ready = $urandom_range(7) != 0;
        hw_ready = $urandom_range(7) != 0;
        cs = '0;
        if (msg.size() != 0) cs[7:4] = msg.pop_front();
    end
    logic cp_go = 1'b0;
    always @(posedge clk) cp_go <= cp_valid && cp_ready;
endmodule
`default_nettype wire
