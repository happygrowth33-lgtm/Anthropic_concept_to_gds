// hbf_rd_lane alone against a die that refuses pages. Prints when every page is given up.
//   +mode=0  every read is answered with 0x2 for ever (flash stopped, EN = 0)
//   +mode=1  the same until +back=<ns>; then the lane gets a new command, and the die delivers every page
//            but the first one, which is refused for another +late=<ns> (a page that is being written)
`timescale 1ns/1ps
`default_nettype none
module tb_lane;
    parameter int BANK_LG = 4, SLOT_LG = 6, LATER_LG = 9, ROUNDS_LG = 4;
    logic clk = 1'b0, rst_n = 1'b0;
    always #0.5 clk = ~clk;
    int mode = 0, back = 200000, late = 2000, pages = 12;
    longint now;
    logic cmd_valid, cmd_ready, ar_valid, ar_ready, r_valid, r_ready, buf_we, buf_re, w_valid, ev_fatal, ev_refresh;
    logic [21:0] cmd_page, ev_page;
    logic [15:0] cmd_groups;
    logic [13:0] ar_id, r_id;
    logic [35:0] ar_addr;
    logic [7:0]  ar_len;
    logic [8:0]  ar_user, r_user;
    logic [511:0] r_data, buf_wdata, buf_rdata, w_data;
    logic [SLOT_LG+5:0] buf_waddr, buf_raddr;
    logic [3:0] ev_code;
    hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .LATER_LG(LATER_LG), .ROUNDS_LG(ROUNDS_LG)) dut (.clk, .rst_n, .lane_id(2'd0), .cfg_burst(1'b1),
        .cmd_valid, .cmd_ready, .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .buf_we, .buf_waddr, .buf_wdata, .buf_re, .buf_raddr, .buf_rdata, .w_valid, .w_ready(1'b1), .w_data, .ev_fatal, .ev_refresh, .ev_code, .ev_page);
    ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (.clk, .we(buf_we), .waddr(buf_waddr), .wdata(buf_wdata), .re(buf_re), .raddr(buf_raddr), .rdata(buf_rdata));

    initial begin
        void'($value$plusargs("mode=%d", mode));
        void'($value$plusargs("back=%d", back));
        void'($value$plusargs("late=%d", late));
        void'($value$plusargs("pages=%d", pages));
        cmd_valid = 0; cmd_page = 0; cmd_groups = 16'(pages);
        repeat (4) @(posedge clk);
        rst_n <= 1'b1;
        @(posedge clk);
        cmd_valid <= 1'b1;
        do @(posedge clk); while (!cmd_ready);
        cmd_valid <= 1'b0;
        if (mode == 1) begin
            while (now < longint'(back)) @(posedge clk);
            $display("%0d ns: the flash delivers again, new command; page 1000 is refused for %0d ns more", now, late);
            cmd_page <= 22'd1000; cmd_valid <= 1'b1;
            do @(posedge clk); while (!cmd_ready);
            cmd_valid <= 1'b0;
        end
    end

    // ---------------------------------------------------------------- the die: 500 ns, then 64 beats
    typedef struct { longint t; logic [13:0] id; logic [21:0] page; } req_t;
    req_t        rq [$];
    longint      asked [int];
    int          bt, asks;
    logic        ok;
    assign ar_ready = 1'b1;
    always_ff @(posedge clk)
        if (!rst_n) begin now <= 0; r_valid <= 1'b0; bt <= 0; asks <= 0; end
        else begin
            now <= now + 1;
            if (ar_valid) begin
                rq.push_back('{now + 500, ar_id, ar_addr[35:14]});
                asks <= asks + 1;
                if (asked.exists(int'(ar_addr[35:14])) == 0) asked[int'(ar_addr[35:14])] = now;
            end
            r_valid <= 1'b0;
            if (rq.size() != 0 && rq[0].t <= now) begin
                ok = mode == 1 && now >= longint'(back) && !(rq[0].page == 22'd1000 && now < asked[1000] + longint'(late));
                r_valid <= 1'b1;
                r_id    <= rq[0].id;
                r_user  <= {3'd0, ok ? 4'h0 : 4'h2, 2'b00};
                r_data  <= 512'(rq[0].page);
                bt      <= (bt + 1) % 64;
                if (bt == 63) void'(rq.pop_front());
            end
        end

    // ---------------------------------------------------------------- what comes out
    longint beats, last;
    int     lost;
    always_ff @(posedge clk)
        if (!rst_n) begin beats <= 0; last <= 0; lost <= 0; end
        else begin
            if (w_valid) begin beats <= beats + 1; last <= now; end
            if (ev_fatal) begin
                lost <= lost + 1;
                $display("%0d ns: page %0d is given up, status 0x%0h", now, ev_page, ev_code);
            end
            if (now > 2000000 || (beats == longint'(64 * pages * (mode + 1)) && now > last + 100)) begin
                $display("RESULT mode %0d: %0d of %0d beats, %0d pages lost, last beat at %0d ns, %0d questions", mode, beats, 64 * pages * (mode + 1), lost, last, asks);
                $finish;
            end
        end
endmodule
`default_nettype wire
