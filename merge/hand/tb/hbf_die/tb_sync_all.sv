// Test of hbf_sync_all, for the sources and for the finished netlist (+define+GATES: module hbf_sync_all_gl).
// Clock ratios from 1 to 12 that never stand still to each other; requests, answers and numbers against what was sent, levels within
// their delay, resets that begin at any moment and end in step with the clock.
`timescale 1ps/1ps
`default_nettype none
module tb_sync_all;
    localparam int QW = 45, AW = 32;
    int half_c = 500, half_r = 2503;
    logic clk = 0, refclk = 0, por_n = 0;
    always #(half_c) clk = !clk;
    always #(half_r) refclk = !refclk;
    logic part_n = 1, on = 1, rst_ref_n, rst_sb_n, rst_part_n, s_valid = 0, s_done, d_valid, d_ack = 0;
    logic [10:0] lc = 0, lc_ref, lr = 0, lr_clk;
    logic [7:0] nr = 0, nr_clk;
    logic [QW-1:0] s_q = 0, d_q;
    logic [AW-1:0] s_a, d_a = 0;
`ifdef GATES
    hbf_sync_all_gl u (.*);
`else
    hbf_sync_all u (.*);
`endif
    int n_rq = 0, n_ans = 0, n_num = 0, n_lvl = 0, n_rst = 0, bad = 0;
    task automatic fault(string s); bad++; if (bad < 10) $display("%0t FAULT %s", $time, s); endtask

    int quiet = 0;                              // cycles of both clocks since the last reset ended
    always @(negedge refclk) quiet = rst_ref_n && rst_sb_n && rst_part_n ? quiet + 1 : 0;
    always @(negedge rst_part_n) quiet = 0;
    logic up = 0;                               // the resets of the channel have ended since the power came
    always @(negedge clk or negedge por_n) up = por_n && (up || rst_sb_n);
    int refs = 0;                               // cycles of refclk since then
    always @(negedge refclk) refs = rst_ref_n ? refs + 1 : 0;

    // requests: the k-th one arrives as the k-th one, once, with all its bits; so does its answer
    logic [QW-1:0] q_sent; logic [AW-1:0] a_sent; logic open = 0;
    initial forever begin
        @(negedge clk);
        if (up && rst_sb_n && $urandom_range(3) == 0) begin
            q_sent = QW'({$urandom(), $urandom()}); s_q = q_sent; s_valid = 1; open = 1;
            fork begin fork
                begin @(posedge clk iff s_done); if (s_a !== a_sent) fault("answer"); n_ans++; end
                begin @(negedge rst_sb_n); end
            join_any disable fork; end join
            @(negedge clk); s_valid = 0; open = 0; s_q = QW'({$urandom(), $urandom()});
        end
    end
    initial forever begin
        @(negedge refclk);
        if (rst_ref_n && d_valid) begin
            if (!open || d_q !== q_sent) fault("request");
            repeat ($urandom_range(3)) @(negedge refclk);
            if (d_valid) begin
                a_sent = $urandom(); d_a = a_sent; d_ack = 1; n_rq++;
                @(negedge refclk); d_ack = 0; d_a = $urandom();
                if (d_valid) fault("request seen twice");
            end
        end
    end
    // a number: whatever is read was really there not long ago; one that stands still arrives
    logic [7:0] past [$];
    initial forever begin
        @(negedge refclk); nr = 8'($urandom()); past.push_back(nr); if (past.size() > 40) void'(past.pop_front());
        if ($urandom_range(9) == 0) begin
            repeat (14) @(negedge refclk);
            repeat (6) @(negedge clk);
            if (quiet > 16) begin n_num++; if (nr_clk !== nr) fault("number does not arrive"); end
        end
    end
    always @(negedge clk) if (up && rst_sb_n && nr_clk != 0 && !(nr_clk inside {past})) fault("number that never was");
    // levels: there after three edges of the reader (one more for the register in front), and shut by `on`
    initial forever begin
        @(negedge clk); lc = 11'($urandom());
        repeat (2) @(negedge clk); repeat (4) @(negedge refclk);
        if (quiet > 8 && lc_ref !== lc) fault("level to refclk");
        n_lvl++;
    end
    initial forever begin
        @(negedge refclk); lr = 11'($urandom()); on = $urandom_range(3) != 0;
        repeat (2) @(negedge refclk); repeat (4) @(negedge clk);
        if (quiet > 8 && lr_clk !== (on ? lr : 11'd0)) fault("level to clk");
    end
    // resets
    initial forever begin
        repeat ($urandom_range(400, 100)) @(negedge refclk);
        part_n = 0; repeat (3) @(negedge refclk); repeat (4) @(negedge clk);
        if (rst_part_n !== 0 || lr_clk !== 0) fault("reset of the part");
        if (up && !(rst_ref_n && rst_sb_n)) fault("reset of the part resets the others");
        repeat (2) @(negedge refclk); part_n = 1; repeat (3) @(negedge refclk); repeat (4) @(negedge clk);
        if (!rst_part_n && rst_ref_n) begin
            if (refs > 3) fault("end of the reset of the part");      // else it has not had the time yet
        end
    end
    realtime at_r = 0, at_c = 0;
    always @(posedge refclk) at_r = $realtime;
    always @(posedge clk) at_c = $realtime;
    always @(posedge rst_ref_n) if (por_n && $realtime - at_r > 1) fault("reset ends beside the clock");
    always @(posedge rst_sb_n or posedge rst_part_n) if (rst_ref_n && $realtime - at_c > 1) fault("reset ends beside clk");
    initial begin
        int rounds = 60;
        for (int i = 0; i < rounds; i++) begin
            #($urandom_range(9000, 3000)) por_n = 1;
            #(400_000 + $urandom_range(5000));
            por_n = 0; #1 if (rst_ref_n !== 0 || rst_sb_n !== 0 || rst_part_n !== 0 || lc_ref !== 0 || lr_clk !== 0) fault("reset does not begin at once");
            n_rst++;
            half_r = $urandom_range(6000, 501); half_c = $urandom_range(520, 480);
        end
        $display("%0d requests, %0d answers, %0d numbers, %0d levels, %0d resets, %0d faults", n_rq, n_ans, n_num, n_lvl, n_rst, bad);
        if (bad != 0 || n_ans < 300) $fatal(1, "failed");
        $finish;
    end
endmodule
`default_nettype wire
