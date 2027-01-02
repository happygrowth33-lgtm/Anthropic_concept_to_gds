// hbf_ram_bw for block RAM (FPGA = 1) beside the one of today (FPGA = 0): the same traffic, the same words, in every cycle.
// Few addresses, so that a word is read or changed again right after a change, one and two cycles later. Never read and written in
// one cycle: hbf_rd_core has an assertion for that, and the RAM of today then answers with garbage on purpose.
`default_nettype none
module tb_ram_bw;
    localparam int AW = 9, DW = 32;
    logic clk = 1'b0;
    always #1 clk = ~clk;
    logic          we = 1'b0, re = 1'b0, seen = 1'b0;
    logic [AW-1:0] wa, ra;
    logic [DW-1:0] wm, wd, q0, q1;
    int            n_read = 0, n_bad = 0, n_next = 0, n_twice = 0;
    logic [AW-1:0] last;
    logic          last_v = 1'b0;
    hbf_ram_bw #(.AW(AW), .DW(DW))           u_now  (.clk, .we, .waddr(wa), .wmask(wm), .wdata(wd), .re, .raddr(ra), .rdata(q0));
    hbf_ram_bw #(.AW(AW), .DW(DW), .FPGA(1)) u_fpga (.clk, .we, .waddr(wa), .wmask(wm), .wdata(wd), .re, .raddr(ra), .rdata(q1));
    initial begin
        for (int i = 0; i < (1 << AW); i++) begin                       // as hbf_rd_port does after a reset
            @(negedge clk) {we, wa, wm, wd} = {1'b1, AW'(i), {DW{1'b1}}, $urandom};
        end
        for (int i = 0; i < 400000; i++) begin
            @(negedge clk);
            if (seen && q0 !== q1) begin
                n_bad++;
                if (n_bad < 5) $display("cycle %0d: %h, today %h", i, q1, q0);
            end
            last_v = we; last = wa;
            we = $urandom_range(3) != 0;
            re = $urandom_range(3) != 0;
            wa = i[16] ? AW'($urandom) : AW'($urandom_range(3));
            ra = i[16] ? AW'($urandom) : AW'($urandom_range(3));
            wd = $urandom;
            wm = $urandom_range(9) == 0 ? '1 : $urandom_range(4) == 0 ? $urandom : 32'd1 << $urandom_range(31);
            if (we && re && wa == ra) re = 1'b0;
            if (re) {seen, n_read} = {1'b1, n_read + 1};
            n_next  += int'(re && last_v && last == ra);
            n_twice += int'(we && last_v && last == wa);
        end
        $display("%0d reads, %0d of them in the cycle after a change of the word, %0d changes right after another; %0d wrong", n_read, n_next, n_twice, n_bad);
        if (n_bad == 0 && n_next > 1000 && n_twice > 1000) $display("RAM PASS");
        $finish;
    end
endmodule
`default_nettype wire
