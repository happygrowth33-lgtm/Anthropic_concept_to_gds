// vec_ctl: records, counters and registers of the vector tile, and everything it says about itself: "taken", ADD, errors, answers to register reads.
//
// Records wait in a queue of 16. The first one leaves it when both its conditions hold and its cluster is free: then the controller gets an ACK. When the cluster
// reports the end, the ADD goes out, to the own die, the other one or both. A record that cannot be done (wrong op, no such cluster) sets an error bit; its ACK
// and its ADD still go out, so nobody waits for ever.
`default_nettype none
module vec_ctl
    import soc_rec_pkg::*;
    import vec_pkg::*;
#(
    parameter int NCL       = 3,
    parameter int CTL_X     = 0,
    parameter int CTL_Y     = 6,
    parameter int TIME_RUN  = 1 << 24,          // reset values, cycles
    parameter int TIME_MOVE = 1 << 20
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire  [3:0]               x,
    input  wire  [4:0]               y,
    input  wire                      die,
    // second plane from the mesh
    input  wire                      so_valid,
    input  wire  [P2_W-1:0]          so_d,
    // packets out, over vec_gate; ACKs for it
    output logic                     c_valid,
    input  wire                      c_ready,
    output logic [P2_W-1:0]          c_d,
    output logic                     ak_valid,
    output logic [24:0]              ak_addr,
    // clusters
    output logic [NCL-1:0]           s_valid,
    output logic [511:0]             s_d,
    output logic [NCL-1:0]           s_kill,
    input  wire  [NCL-1:0]           s_end,
    input  wire  [NCL-1:0]           running,
    input  wire  [NCL-1:0][CE_N-1:0] err,
    input  wire  [NCL-1:0]           t_req,
    input  wire  [NCL-1:0][8:0]      t_addr,
    output logic [NCL-1:0]           t_done,
    output logic [NCL-1:0]           g_we,
    input  wire  [NCL-1:0]           g_wdone,
    output logic [NCL-1:0]           g_re,
    input  wire  [NCL-1:0]           g_rdone,
    output logic [14:0]              g_addr,
    output logic [31:0]              g_wdata,
    output logic [3:0]               g_be,
    input  wire  [NCL-1:0][31:0]     g_rdata,
    output logic [31:0]              cycles,
    output logic [31:0]              time_move,
    // what the other parts report: a packet nobody waits for, words loaded and stored, a store that waits
    input  wire                      e_packet,
    input  wire                      n_load,
    input  wire                      n_store,
    input  wire                      n_stall,
    // memories: queue, tables, frequencies
    output logic                     rq_we,
    output logic [3:0]               rq_wa,
    output logic [511:0]             rq_d,
    output logic                     rq_re,
    output logic [3:0]               rq_ra,
    input  wire  [511:0]             rq_q,
    output logic                     tb_we,
    output logic [3:0]               tb_be,
    output logic [8:0]               tb_wa,
    output logic [31:0]              tb_d,
    output logic                     tb_re,
    output logic [8:0]               tb_ra,
    input  wire  [31:0]              tb_q,
    output logic                     fr_we,
    output logic [17:0]              fr_be,
    output logic [4:0]               fr_wa,
    output logic [71:0]              fr_d
);
    localparam int ME = NCL;                            // slot of the records that are not done at all
    localparam int SW = $clog2(NCL + 1);
    // ------------------------------------------------------------ what has come
    logic                   in_v, k_add, k_ack, k_rec, k_reg;
    logic [P2_W-1:0]        in_d;
    logic [H2_W-1:0]        in_h;
    logic [24:0]            in_a;
    logic [3:0]             in_k;
    logic [1:0]             in_op;
    logic [19:0]            in_b;                       // byte address of a register
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) in_v <= 1'b0;
        else        in_v <= so_valid;
    always_ff @(posedge clk) if (so_valid) in_d <= so_d;
    assign in_h  = in_d[576 +: H2_W];
    assign in_a  = in_h[HDR_ADDR_LSB +: 25];
    assign in_k  = in_h[HDR_KIND_LSB +: 4];
    assign in_op = in_a[A_REG_OP_LSB +: 2];
    assign in_b  = {in_a[A_REG_OFFSET_LSB +: 18], 2'b00};
    assign k_add = in_v && in_k == 4'(KIND_ADD);
    assign k_ack = in_v && in_k == 4'(KIND_ACK);
    assign k_rec = in_v && in_k == 4'(KIND_REC);
    assign k_reg = in_v && in_k == 4'(KIND_REG) && !in_op[1];
    assign ak_valid = k_ack;
    assign ak_addr  = in_a;

    // ------------------------------------------------------------ registers: writes
    logic                   r_wr, r_rd, hit_cnt, hit_ctl, hit_perf, hit_time, hit_rout, hit_freq, hit_tab, hit_ram, hit;
    logic [31:0]            in_w;
    logic [3:0]             in_s;
    logic                   hold;
    logic [16:0]            err_add;                    // counter 0+6, x 8+4, y 12+5
    logic [31:0]            time_run;
    logic [ERR_N-1:0]       errors, new_err, clr_err;
    assign r_wr     = k_reg && in_op[0];
    assign r_rd     = k_reg && !in_op[0];
    assign in_w     = in_d[31:0];
    assign in_s     = in_d[512 + X_REG_STROBE_LSB +: 4];
    assign hit_cnt  = in_b[19:8] == 12'h000;
    assign hit_ctl  = in_b[19:4] == 16'h0010;
    assign hit_perf = in_b[19:4] inside {16'h0011, 16'h0012, 16'h0013};
    assign hit_time = in_b[19:3] == 17'(REG_TIME_RUN >> 3);
    assign hit_rout = in_b[19:7] == 13'(REG_ROUTER >> 7);       // counters of the routers: they are part of the node, here they read 0
    assign hit_freq = in_b[19:9] == 11'(REG_NODE >> 9);
    assign hit_tab  = in_b[19:10] inside {10'd1, 10'd2};
    assign hit_ram  = in_b[19:17] >= 3'd2 && in_b[19:17] < 3'(2 + NCL);
    assign hit      = hit_cnt || hit_ctl || hit_perf || hit_time || hit_rout || hit_freq || hit_tab || hit_ram;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            hold      <= 1'b0;
            err_add   <= '0;
            time_run  <= 32'(TIME_RUN);
            time_move <= 32'(TIME_MOVE);
        end else if (r_wr) begin
            if (in_b == 20'(REG_HOLD))      hold      <= in_w[0];
            if (in_b == 20'(REG_ERR_ADD))   err_add   <= in_w[16:0];
            if (in_b == 20'(REG_TIME_RUN))  time_run  <= in_w;
            if (in_b == 20'(REG_TIME_MOVE)) time_move <= in_w;
        end
    assign tb_we = r_wr && hit_tab;
    assign tb_be = in_s;
    assign tb_wa = {in_b[11], in_b[9:2]};
    assign tb_d  = in_w;
    assign fr_we = r_wr && hit_freq;
    assign fr_wa = in_b[8:4];
    assign fr_d  = {2{in_w[3:0], in_w}};
    assign fr_be = 18'(in_b[2] ? 9'h100 : 9'h0FF) << (in_b[3] ? 9 : 0);

    // Writes into the RAM of a cluster wait here until its write port is free.
    logic [7:0][52:0]       wf;
    logic [2:0]             wf_w, wf_r;
    logic [3:0]             wf_n;
    logic                   wf_put, wf_get;
    logic [1:0]             g_unit;
    assign wf_put = r_wr && hit_ram && !wf_n[3];
    assign wf_get = (g_we & g_wdone) != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {wf_w, wf_r, wf_n} <= '0;
        else begin
            wf_w <= wf_w + 3'(wf_put);
            wf_r <= wf_r + 3'(wf_get);
            wf_n <= wf_n + 4'(wf_put) - 4'(wf_get);
        end
    always_ff @(posedge clk) if (wf_put) wf[wf_w] <= {2'(in_b[19:17] - 3'd2), in_b[16:2], in_s, in_w};

    // ------------------------------------------------------------ registers: reads, one at a time
    logic                   rd_v, rd_have, rd_ram, rd_tab, rd_go, tb_mine, bad_reg;
    logic [19:0]            rd_b;
    logic [4:0]             rd_tag;
    logic [9:0]             rd_who;                     // {far, y, x} of the asker
    logic [31:0]            rd_q, rd_reg, perf_q;
    logic [15:0]            rd_c;
    logic [63:1][15:0]      cnt;                        // counter 0 is always 0
    assign bad_reg = k_reg && (!hit || (r_rd && rd_v) || (r_wr && hit_ram && wf_n[3]));
    assign rd_ram  = rd_b[19:18] != '0;
    assign rd_tab  = rd_b[19:10] inside {10'd1, 10'd2};
    assign {g_unit, g_addr, g_be, g_wdata} = wf_n != '0 ? wf[wf_r] : {2'(rd_b[19:17] - 3'd2), rd_b[16:2], 36'd0};
    always_comb for (int c = 0; c < NCL; c++) begin
        g_we[c] = wf_n != '0 && g_unit == 2'(c);
        g_re[c] = wf_n == '0 && rd_v && !rd_have && rd_ram && g_unit == 2'(c);
    end
    assign rd_c = rd_b[7:2] == '0 ? '0 : cnt[rd_b[7:2]];
    always_comb begin
        rd_reg = '0;
        if (rd_b[19:8] == '0)                 rd_reg = 32'(rd_c);
        else if (rd_b == 20'(REG_ID))         rd_reg = {2'd0, 2'(NCL), 2'd0, die, y, x, 8'd1, 8'd2};
        else if (rd_b == 20'(REG_ERRORS))     rd_reg = 32'(errors);
        else if (rd_b == 20'(REG_HOLD))       rd_reg = 32'(hold);
        else if (rd_b == 20'(REG_ERR_ADD))    rd_reg = 32'(err_add);
        else if (rd_b == 20'(REG_TIME_RUN))   rd_reg = time_run;
        else if (rd_b == 20'(REG_TIME_MOVE))  rd_reg = time_move;
        else if (rd_b[19:7] == 13'h2)         rd_reg = perf_q;
    end
    assign rd_go = c_ready && rd_have && c_valid && rd_out;
    logic rd_out, rd_go_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd_v    <= 1'b0;
            rd_have <= 1'b0;
            rd_go_q <= 1'b0;
        end else begin
            rd_go_q <= r_rd && !rd_v;                   // one cycle to look the register up
            if (rd_go)                                 {rd_v, rd_have} <= '0;
            else if (r_rd && !rd_v)                    rd_v <= hit;
            if (rd_v && !rd_have && !rd_ram && !rd_tab && !rd_go_q) rd_have <= 1'b1;
            if (rd_v && ((g_re & g_rdone) != '0 || tb_mine))        rd_have <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (r_rd && !rd_v) begin
            rd_b   <= in_b;
            rd_tag <= in_a[A_REG_TAG_LSB +: 5];
            rd_who <= {in_d[512 + X_REG_FAR_LSB], in_d[512 + X_REG_Y_LSB +: 5], in_d[512 + X_REG_X_LSB +: 4]};
        end
        if (!rd_have) begin
            rd_q <= rd_reg;
            if (tb_mine) rd_q <= tb_q;
            for (int c = 0; c < NCL; c++) if (g_re[c] && g_rdone[c]) rd_q <= g_rdata[c];
        end
    end

    // ------------------------------------------------------------ request tables: the registers first, then the clusters, the lowest first
    logic                   tb_reg;
    logic [NCL-1:0]         t_got;
    logic [NCL-1:0]         t_wait;
    always_comb begin
        tb_reg = rd_v && !rd_have && rd_tab && !tb_mine;
        tb_re  = tb_reg;
        tb_ra  = {rd_b[11], rd_b[9:2]};
        t_got  = '0;
        for (int c = NCL-1; c >= 0; c--) if (!tb_reg && (t_req[c] || t_wait[c])) begin
            tb_re    = 1'b1;
            tb_ra    = t_addr[c];
            t_got    = '0;
            t_got[c] = 1'b1;
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tb_mine <= 1'b0;
            t_done  <= '0;
            t_wait  <= '0;
        end else begin
            tb_mine <= tb_reg;
            t_done  <= t_got;
            t_wait  <= (t_wait | t_req) & ~t_got;       // also for a program that has been stopped: its cluster waits for t_done
        end

    // ------------------------------------------------------------ counters
    logic [5:0]             add_c;
    assign add_c = in_a[A_ADD_COUNTER_LSB +: 6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cnt <= '0;
        else for (int i = 1; i < 64; i++)
            if (r_wr && hit_cnt && in_b[7:2] == 6'(i)) cnt[i] <= in_w[15:0];
            else if (k_add && add_c == 6'(i))          cnt[i] <= cnt[i] + 16'(in_a[A_ADD_VALUE_LSB +: 8]);

    // ------------------------------------------------------------ queue: memory for 16 records and the first one in registers
    logic [3:0]             wp, rp;
    logic [4:0]             n_all, n_mem;               // records that have not left; those of them still in the memory
    logic                   ld, h_v, go, h_bad, ok1, ok2;
    logic [1:0]             h_age;                      // the comparison is right two cycles after a new first record
    logic [511:0]           h;
    logic [5:0]             w1, w2;
    logic [15:0]            c1, c2, d1, d2;
    logic [NCL:0]           busy;
    logic [NCL:0][42:0]     ad;                         // {ym, xm, far, val, cnt} of the ADD of the running records
    logic [NCL:0][1:0]      ad_v;                       // {other die, own die} still to be sent
    assign rq_we = k_rec && !n_all[4];
    assign rq_wa = wp;
    assign rq_d  = in_d[511:0];
    assign rq_re = n_mem != '0 && !h_v && !ld;
    assign rq_ra = rp;
    assign w1    = h[R_VEC_RUN_WAIT_CNT_LSB +: 6];
    assign w2    = h[R_VEC_RUN_WAIT2_CNT_LSB +: 6];
    assign d1    = c1 - h[R_VEC_RUN_WAIT_VAL_LSB +: 16];
    assign d2    = c2 - h[R_VEC_RUN_WAIT2_VAL_LSB +: 16];
    assign h_bad = h[R_VEC_RUN_OP_LSB +: 2] == 2'd3 || 3'(h[R_VEC_RUN_UNIT_LSB +: 2]) >= 3'(NCL);
    logic [SW-1:0]          slot;
    assign slot  = h_bad ? SW'(ME) : h[R_VEC_RUN_UNIT_LSB +: SW];
    assign go    = h_v && h_age[1] && ok1 && ok2 && !hold && !busy[slot];
    assign s_d   = h;
    always_comb for (int c = 0; c < NCL; c++) s_valid[c] = go && slot == SW'(c);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {wp, rp, n_all, n_mem} <= '0;
            {ld, h_v, h_age}       <= '0;
        end else begin
            wp    <= wp + 4'(rq_we);
            rp    <= rp + 4'(rq_re);
            n_all <= n_all + 5'(rq_we) - 5'(go);
            n_mem <= n_mem + 5'(rq_we) - 5'(rq_re);
            ld    <= rq_re;
            if (ld)      h_v <= 1'b1;
            else if (go) h_v <= 1'b0;
            h_age <= ld || go ? '0 : {h_age[0], h_v};
        end
    always_ff @(posedge clk) begin
        if (ld) h <= rq_q;
        c1  <= w1 == '0 ? '0 : cnt[w1];
        c2  <= w2 == '0 ? '0 : cnt[w2];
        ok1 <= !d1[15];
        ok2 <= !d2[15];
    end

    // ------------------------------------------------------------ packets out: "taken", ADDs, ADDs of errors, answers
    logic [4:0]             tk_n, ea_n;
    logic                   tk_out, ad_out, ea_out;
    logic [SW-1:0]          ad_s;                       // whose ADD
    logic                   ad_f, ad_any;
    always_comb begin
        ad_any = 1'b0;
        ad_s   = '0;
        for (int c = NCL; c >= 0; c--) if (ad_v[c] != '0) {ad_any, ad_s} = {1'b1, SW'(c)};
        ad_f   = !ad_v[ad_s][0];
        tk_out = tk_n != '0;
        ad_out = !tk_out && ad_any;
        ea_out = !tk_out && !ad_any && ea_n != '0;
        rd_out = !tk_out && !ad_any && ea_n == '0 && rd_have;
        c_valid = tk_out || ad_any || ea_n != '0 || rd_have;
        c_d     = '0;
        unique case (1'b1)
            tk_out:  c_d[576 +: H2_W] = header(10'd1 << CTL_X, 17'd1 << CTL_Y, 1'b0, {3'd0, 3'd0, x, y, 2'd2, 8'd0}, KIND_ACK);
            ad_out:  c_d[576 +: H2_W] = header(ad[ad_s][16 +: 10], ad[ad_s][26 +: 17], ad_f, {11'd0, ad[ad_s][0 +: 6], ad[ad_s][6 +: 8]}, KIND_ADD);
            ea_out:  c_d[576 +: H2_W] = header(10'd1 << err_add[11:8], 17'd1 << err_add[16:12], 1'b0, {11'd0, err_add[5:0], 8'd1}, KIND_ADD);
            default: begin
                c_d[576 +: H2_W] = header(10'd1 << rd_who[3:0], 17'd1 << rd_who[8:4], rd_who[9], {rd_tag, 2'd2, rd_b[19:2]}, KIND_REG);
                c_d[31:0]        = rd_q;
            end
        endcase
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tk_n <= '0;
            busy <= '0;
            ad_v <= '0;
        end else begin
            tk_n <= tk_n + 5'(go) - 5'(tk_out && c_ready);
            for (int c = 0; c <= NCL; c++) begin
                automatic logic over = (go && h_bad && c == ME) || (c < NCL && s_end[c < NCL ? c : 0]);
                automatic logic [1:0] far = c == ME && go ? h[R_VEC_RUN_ADD_FAR_LSB +: 2] : ad[c][14 +: 2];
                automatic logic [7:0] val = c == ME && go ? h[R_VEC_RUN_ADD_VAL_LSB +: 8] : ad[c][6 +: 8];
                automatic logic [1:0] left = ad_v[c] & ~(ad_out && c_ready && ad_s == SW'(c) ? {ad_f, !ad_f} : 2'b00);
                if (over) ad_v[c] <= val == '0 ? 2'b00 : {far != 2'd0, far != 2'd1};
                else      ad_v[c] <= left;
                if (go && slot == SW'(c) && !(h_bad && h[R_VEC_RUN_ADD_VAL_LSB +: 8] == '0)) busy[c] <= 1'b1;
                else if ((over && val == '0) || (ad_v[c] != '0 && left == '0))              busy[c] <= 1'b0;
            end
        end
    always_ff @(posedge clk) if (go) ad[slot] <= {h[R_VEC_RUN_ADD_YM_LSB +: 17], h[R_VEC_RUN_ADD_XM_LSB +: 10], h[R_VEC_RUN_ADD_FAR_LSB +: 2], h[R_VEC_RUN_ADD_VAL_LSB +: 8], h[R_VEC_RUN_ADD_CNT_LSB +: 6]};

    // ------------------------------------------------------------ errors
    always_comb begin
        new_err             = '0;
        new_err[ERR_OP]     = go && h_bad;
        new_err[ERR_QUEUE]  = k_rec && n_all[4];
        new_err[ERR_PACKET] = e_packet || (in_v && !(k_add || k_ack || k_rec || k_reg));
        new_err[ERR_REG]    = bad_reg;
        new_err[ERR_BAD]    = in_v && in_h[HDR_BAD_LSB];
        for (int c = 0; c < NCL; c++) begin
            new_err[ERR_MOVE +: 7]  = new_err[ERR_MOVE +: 7] | err[c][6:0];
            new_err[ERR_FAIL]       = new_err[ERR_FAIL] | err[c][7];
            new_err[ERR_SUM]        = new_err[ERR_SUM] | err[c][8];
            new_err[ERR_UNIT + c]   = err[c] != '0;
        end
        clr_err = r_wr && in_b == 20'(REG_ERRORS) ? in_w[ERR_N-1:0] : '0;
    end
    logic [ERR_N-1:0] rise;
    logic [4:0]       rise_n;
    assign rise = new_err & ~errors & ~(ERR_N'(7) << ERR_UNIT);         // the bits that name the cluster do not count
    always_comb begin
        rise_n = '0;
        for (int i = 0; i < ERR_N; i++) rise_n += 5'(rise[i]);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            errors <= '0;
            ea_n   <= '0;
        end else begin
            errors <= (errors & ~clr_err) | new_err;
            ea_n   <= err_add[5:0] == '0 ? '0 : ea_n + rise_n - 5'(ea_out && c_ready);
        end

    // ------------------------------------------------------------ speed, time limit of the programs
    logic [NCL-1:0][31:0]   len;                        // cycles of the running program
    logic [NCL-1:0]         run_q;
    logic [13:0][31:0]      perf;                       // 0x110 on: busy, records, loaded, stored, waits, programs (3), longest (3)
    logic [3:0]             perf_w;
    assign perf_w = 4'(in_b[5:2] - 4'd4);
    assign perf_q = rd_b[6:2] >= 5'd4 && rd_b[6:2] < 5'd18 ? perf[4'(rd_b[5:2] - 4'd4)] : '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            perf   <= '0;
            cycles <= '0;
            len    <= '0;
            run_q  <= '0;
            s_kill <= '0;
        end else begin
            cycles  <= cycles + 1'b1;
            run_q   <= running;
            perf[0] <= perf[0] + 32'(busy != '0);
            perf[1] <= perf[1] + 32'($countones(s_end)) + 32'(go && h_bad);
            perf[2] <= perf[2] + 32'(n_load);
            perf[3] <= perf[3] + 32'(n_store);
            perf[4] <= perf[4] + 32'(n_stall);
            for (int c = 0; c < NCL; c++) begin
                len[c]    <= running[c] ? len[c] + 1'b1 : '0;
                s_kill[c] <= running[c] && !s_kill[c] && time_run != '0 && len[c] >= time_run;
                perf[5+c] <= perf[5+c] + 32'(running[c]);
                if (run_q[c] && !running[c] && len[c] > perf[8+c]) perf[8+c] <= len[c];
            end
            if (r_wr && hit_perf && perf_w < 4'd14) perf[perf_w] <= in_w;
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_go: assert property (@(posedge clk) disable iff (!rst_n) go |-> !busy[slot]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
