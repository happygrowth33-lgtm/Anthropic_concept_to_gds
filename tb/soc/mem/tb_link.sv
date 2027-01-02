// tb_link: only the near link (mem_link_n, stations, mem_link_e) with its RAMs: run.py link. Both clocks free, any order of the resets; an end that can give
// a word in every cycle. The words of both directions and their number are compared, and the largest number of words before the packer is printed.
`default_nettype none
module tb_link import mem_pkg::*; #(parameter int MD = 256, parameter int REPS = 5);
    localparam int QW = MD / 4, SB = TAG_W + 5, NW = 1 + KQ_W + 1 + UP_W, EW = 3 + SB + 7 * MD / 8;
    int pn = 1000, pe = 1010, seed = 1, cycles = 20000, bad = 0;
    logic clk = 0, clk_e = 0, rst_n = 0, rst_e_ni = 0; wire e_rst_n;
    initial begin
        void'($value$plusargs("pn=%d", pn)); void'($value$plusargs("pe=%d", pe)); void'($value$plusargs("seed=%d", seed)); void'($value$plusargs("cycles=%d", cycles));
        void'($urandom(seed));
        fork forever #(pn/2) clk = ~clk; begin #($urandom_range(0, pe - 1)); forever #(pe/2) clk_e = ~clk_e; end join_none
        fork begin #($urandom_range(5000, 60000)); @(negedge clk); rst_n = 1; end begin #($urandom_range(5000, 60000)); rst_e_ni = 1; end join_none
    end
    soc_rst u_r (.clk(clk_e), .rst_ni(rst_e_ni), .rst_no(e_rst_n));
    logic up, up_valid = 0, up_ready, up_ok, kq_valid = 0, kq_ready, dn_valid, l_we; logic [UP_W-1:0] up_d; logic [20:0] kq_block; logic [4:0] kq_tag, dn_tag; logic [15:0] kq_mask;
    logic [8:0] l_waddr; logic [MD-1:0] l_wdata, rb_q;
    wire [REPS:0] u_clk, u_v, u_cr, d_clk, d_v, d_cr; wire [REPS:0][NW-1:0] u_d; wire [REPS:0][EW-1:0] d_d;
    for (genvar i = 0; i < REPS; i++) begin : g_rep
        link_rep #(.W(NW)) u_up (.rst_ni(rst_n), .ci_clk(u_clk[i]), .ci_v(u_v[i]), .ci_cr(u_cr[i]), .ci_d(u_d[i]), .co_clk(u_clk[i+1]), .co_v(u_v[i+1]), .co_cr(u_cr[i+1]), .co_d(u_d[i+1]));
        link_rep #(.W(EW)) u_dn (.rst_ni(rst_e_ni), .ci_clk(d_clk[i]), .ci_v(d_v[i]), .ci_cr(d_cr[i]), .ci_d(d_d[i]), .co_clk(d_clk[i+1]), .co_v(d_v[i+1]), .co_cr(d_cr[i+1]), .co_d(d_d[i+1]));
    end
    mem_link_n #(.MD(MD)) u_n (.*, .rb_we(l_we), .rb_waddr(l_waddr), .rb_wdata(l_wdata), .lo_clk(u_clk[0]), .lo_v(u_v[0]), .lo_cr(u_cr[0]), .lo_d(u_d[0]),
        .li_clk(d_clk[REPS]), .li_v(d_v[REPS]), .li_cr(d_cr[REPS]), .li_d(d_d[REPS]));
    logic e_up_valid, e_up_ok = 0, e_kq_valid, e_dn_valid = 0, e_dn_last; logic [20:0] e_kq_block; logic [4:0] e_kq_tag, e_dn_tag; logic [15:0] e_kq_mask; logic [3:0] e_dn_word, s_we; logic [MD-1:0] e_dn_d;
    logic [4:0] s_waddr; logic [QW+6:0] s_wdata; logic [3:0][QW+6:0] ws_q; logic df_we, df_re; logic [5:0] df_waddr, df_raddr; logic [MD+SB-1:0] df_wdata, df_rdata; logic [4:0] ws_a = 0;
    mem_link_e #(.MD(MD)) u_e (.clk(clk_e), .rst_n(e_rst_n), .up_valid(e_up_valid), .up_ok(e_up_ok), .kq_valid(e_kq_valid), .kq_block(e_kq_block), .kq_tag(e_kq_tag), .kq_mask(e_kq_mask),
        .dn_valid(e_dn_valid), .dn_tag(e_dn_tag), .dn_word(e_dn_word), .dn_last(e_dn_last), .dn_d(e_dn_d), .ws_we(s_we), .ws_waddr(s_waddr), .ws_wdata(s_wdata),
        .lo_clk(d_clk[0]), .lo_v(d_v[0]), .lo_cr(d_cr[0]), .lo_d(d_d[0]), .li_clk(u_clk[REPS]), .li_v(u_v[REPS]), .li_cr(u_cr[REPS]), .li_d(u_d[REPS]), .*);
    ram_1r1w #(.AW(6), .DW(MD+SB)) u_df (.clk(clk_e), .we(df_we), .waddr(df_waddr), .wdata(df_wdata), .re(df_re), .raddr(df_raddr), .rdata(df_rdata));
    logic [MD-1:0] rb [512]; always @(posedge d_clk[REPS]) if (l_we) rb[l_waddr] <= l_wdata;                    // both RAMs are looked at in the cycle of the message
    for (genvar b = 0; b < 4; b++) begin : g_s logic [QW+6:0] m [32]; always @(posedge u_clk[REPS]) if (s_we[b]) m[s_waddr] <= s_wdata; assign ws_q[b] = m[ws_a]; end
    function automatic logic [MD-1:0] val(input int a, input int b); for (int i = 0; i < MD / 32; i++) val[32*i +: 32] = 32'(a * 32'h9E3779B1 ^ (b + i) * 32'h85EBCA6B ^ (a >> 7)); endfunction
    // node: words in four beats, requests with a free tag
    int nw = 0, bt = 0, open_w = 0, stored = 0, asked = 0, answered = 0, wmode, rmode; logic [31:0] busy = 0; int gen [32]; logic [15:0] want [32];
    logic up_took = 0, kq_took = 0; always @(posedge clk) begin up_took = up_valid && up_ready; kq_took = kq_valid && kq_ready; end
    always @(negedge clk) if (rst_n) begin
        if (now % 500 == 0) begin wmode = $urandom_range(0, 3); rmode = $urandom_range(0, 3); end
        // what the edge before has taken
        if (up_took) begin bt++; if (bt == 4) begin bt = 0; nw++; end end
        if (kq_took) asked++;
        if (up_ok) begin open_w--; stored++; if (open_w < 0) begin bad++; $display("stored without a word"); end end
        if (dn_valid) begin
            if (!busy[dn_tag]) begin bad++; $display("tag %0d not open", dn_tag); end
            for (int w = 0; w < 16; w++) if (want[dn_tag][w] && rb[{dn_tag, 4'(w)}] !== val(gen[dn_tag], w)) begin bad++; if (bad < 5) $display("%0t tag %0d word %0d wrong", $time, dn_tag, w); end
            busy[dn_tag] = 0; answered++;
        end
        if (!(kq_valid && !kq_took)) begin
            int t; t = $urandom_range(0, 31); kq_valid = 0;
            if (!busy[t] && now < cycles && $urandom_range(0, 3) >= rmode) begin
                kq_valid = 1; kq_tag = 5'(t); busy[t] = 1; gen[t] = asked + 1; want[t] = rmode == 0 ? 16'hFFFF : 16'($urandom_range(1, 65535)); kq_mask = want[t]; kq_block = 21'(asked + 1);
            end
        end
        if (!(up_valid && !up_took)) begin
            up_valid = 0;
            if ((bt != 0 || (open_w < 32 && now < cycles)) && $urandom_range(0, 3) >= wmode) begin
                logic [MD-1:0] v; logic [27:0] a; v = val(nw, 77); a = 28'(nw * 28'h1234567);
                if (bt == 0) open_w++;
                up_valid = 1; up_d = {a[7*bt +: 7], 512'(v[QW*bt +: QW])};
            end
        end
    end
    int now = 0; always @(posedge clk) now++;
    int df_max = 0; always @(posedge clk_e) if (int'(u_e.df_n) > df_max) df_max = int'(u_e.df_n);
    // end: checks each word, reports it later; answers blocks one after another
    int ew = 0, owe = 0; logic [20:0] qb [$]; logic [4:0] qt [$]; logic [15:0] qm [$]; int w = 0, emode = 0, enow = 0, n_dn = 0;
    always @(negedge clk_e) if (e_rst_n) begin
        enow++; if (enow % 700 == 0) emode = $urandom_range(0, 3);
        if (e_up_valid) begin
            logic [MD-1:0] v; logic [27:0] a; v = val(ew, 77); a = 28'(ew * 28'h1234567); ws_a = 5'(ew); #1;
            for (int b = 0; b < 4; b++) if (ws_q[b] !== {a[7*b +: 7], v[QW*b +: QW]}) begin bad++; if (bad < 5) $display("%0t word %0d beat %0d wrong", $time, ew, b); end
            ew++; owe++;
        end
        e_up_ok = 0; if (owe > 0 && $urandom_range(0, 3) >= emode) begin e_up_ok = 1; owe--; end
        if (e_kq_valid) begin qb.push_back(e_kq_block); qt.push_back(e_kq_tag); qm.push_back(e_kq_mask); end
        e_dn_valid = 0;
        if (qb.size() > 0 && (emode < 2 || $urandom_range(0, 3) >= emode)) begin
            while (!qm[0][w]) w++;
            e_dn_valid = 1; e_dn_tag = qt[0]; e_dn_word = 4'(w); e_dn_d = val(int'(qb[0]), w); e_dn_last = (qm[0] >> (w + 1)) == 0; n_dn++; w++;
            if (e_dn_last) begin w = 0; void'(qb.pop_front()); void'(qt.pop_front()); void'(qm.pop_front()); end
        end
    end
    initial begin
        wait (now > 0); wait (now >= cycles); repeat (3000) @(posedge clk);
        if (nw != stored || asked != answered || nw != ew || busy != 0 || nw < cycles / 40 || asked < cycles / 80) begin bad++; $display("counts: %0d %0d %0d, %0d %0d, open %h", nw, ew, stored, asked, answered, busy); end
        $display("RESULT pn %0d pe %0d seed %0d: %0d words up, %0d blocks with %0d words down, faults %0d, at most %0d words before the packer", pn, pe, seed, nw, asked, n_dn, bad, df_max); $finish;
    end
endmodule
`default_nettype wire
