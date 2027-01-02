// tb_stack: a whole expert engine as it stands on the die (eng_stack: adapter, dispatcher, strips, copies, store of the down results) between the model of the network (net_model.sv), a ring
// link to a memory for every channel and a flash with reads and writes for every channel (models of tb/soc/dma). Files as in tb_eng.sv; test_eng.py and real_eng.py write and judge them.
//   prog.txt   commands of the program beside those of the adapter: <cycle> <channel> <cp_d, hex>
//   lost.lst   pages of the flash that cannot be read: <channel> <page and lane>
// A copy is checked in the cycle in which its answer comes: every word of it has to stand in its memory by then (decision D5), not somewhere on the way.
`timescale 1ps/1ps
`default_nettype none
module tb_stack import eng_pkg::*; #(
    parameter int NCH = 2, parameter int ROWS = 4,
    parameter int LOW = 2, HALF = 0, VT = 1, DIE = 0, PORT_LG = 1, COL_LG = 1, YA0 = 0, YA1 = 31, YB0 = 31, YB1 = 31, CTL_X = 0, CTL_Y = 3, VEC_Y = 3,
    parameter int BANK_LG = 5, SLOT_LG = 6, XA_W = 9, PART_LG = 5, HA_W = 13, FIFO_LG = 7, BUF_LG = 5, BLK_LG = 3, MEM_LG = 20, NST = 21,
    parameter int HI_LG = 15                    // words of HBM that a test may fill before it starts: ring and resident experts
);
    localparam int PL_LG = BANK_LG + 2;
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction
    logic clk = 1'b0, clk_m = 1'b0, rst_n = 1'b1, rst_m_n = 1'b1;
    initial begin
        fork
            forever #500 clk = !clk;
            begin #(arg("pm", 130)); forever #(arg("tm", 1000) / 2) clk_m = !clk_m; end
        join
    end
    initial begin #100 rst_n = 1'b0; #20000 @(negedge clk) rst_n = 1'b1; end
    initial begin #100 rst_m_n = 1'b0; #(20000 + 1000 * arg("rm", 15)) @(negedge clk_m) rst_m_n = 1'b1; end
    longint now = 0, now_m = 0;
    always @(posedge clk) now <= now + 1;
    always @(posedge clk_m) now_m <= now_m + 1;
    string dir;
    logic [3:0] my_x;
    logic [4:0] my_y;
    logic       my_die, my_half;
    logic [NCH-1:0] links_up;
    int         limit, up_at, up_ch, max;
    initial begin
        if (!$value$plusargs("work=%s", dir)) dir = ".";
        void'($urandom(arg("seed", 1)));
        my_x = 4'(arg("ex", 0)); my_y = 5'(arg("ey", 1)); my_die = arg("die", 0) != 0; my_half = arg("half", 0) != 0;
        limit = arg("limit", 60000); up_at = arg("up_at", 0); up_ch = arg("up_ch", -1); max = arg("max", 100_000_000);
    end
    always_comb for (int i = 0; i < NCH; i++) links_up[i] = now >= longint'(up_at) || up_ch >= 0 && i != up_ch;

    // ------------------------------------------------------------ network
    logic          si_valid, si_ready, so_valid, so_ready, done;
    logic [633:0]  si_d, so_d;
    longint        n_hwq, n_in, n_wait;
    net_model u_net (.clk, .rst_n, .now, .my_die, .si_valid, .si_ready, .si_d, .so_valid, .so_ready, .so_d, .done, .n_hwq, .n_in, .n_wait);

    // ------------------------------------------------------------ engine
    logic [NCH-1:0]              cp_valid, cp_ready, dn_valid, er_valid, hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, hw_done, ev_lost, ev_fill;
    logic [75:0]                 cp_d;
    logic [NCH-1:0][7:0]         dn_tag;
    logic [NCH-1:0][3:0]         dn_err, er_code, ar_valid, ar_ready, r_valid, r_ready, aw_valid, aw_ready, w_valid, w_ready, b_valid;
    logic [NCH-1:0][21:0]        er_page;
    logic [NCH-1:0][1:0]         er_lane, ev_tile;
    logic                        win_open;
    logic [15:0]                 win_close_in, cfg_t_prog, cfg_t_erase, cfg_t_read;
    logic [7:0]                  share, cfg_open, cfg_erases;
    logic [24:0]                 cfg_lo, cfg_hi;
    logic [NCH-1:0][24:0]        hw_addr, hr_addr;
    logic [NCH-1:0][2047:0]      hw_data, hd_data;
    logic [NCH-1:0][3:0][13:0]   ar_id, r_id;
    logic [NCH-1:0][3:0][35:0]   ar_addr;
    logic [NCH-1:0][3:0][7:0]    ar_len;
    logic [NCH-1:0][3:0][8:0]    ar_user, r_user;
    logic [NCH-1:0][3:0][511:0]  r_data, w;
    logic [NCH-1:0][3:0][66:0]   aw;
    logic [NCH-1:0][3:0][25:0]   b;
    initial begin
        win_open = 1'(arg("win", 1)); win_close_in = 16'(arg("win_close", 65535)); share = 8'(arg("share", 16));
        cfg_t_prog = 16'(arg("t_prog", 100)); cfg_t_erase = 16'(arg("t_erase", 100)); cfg_t_read = 16'(arg("t_read", 10));
        cfg_open = 8'(arg("open", 64)); cfg_erases = 8'(arg("erases", 16)); cfg_lo = 25'(arg("lo", 1 << 17)); cfg_hi = 25'(arg("hi", 1 << 18));
    end
    eng_stack #(.NCH(NCH), .ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG), .BLK_LG(BLK_LG),
        .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y({5'(YB1), 5'(YB0), 5'(YA1), 5'(YA0)}), .CTL_X(CTL_X), .CTL_Y(CTL_Y), .VEC_Y(VEC_Y), .LOW(LOW), .HALF(HALF), .VT(VT), .DIE(DIE)) u_st (.*);

    // commands of the program, one after the other
    typedef struct {longint t; int ch; logic [75:0] d;} cmd_t;
    cmd_t prog [$];
    initial begin
        automatic int     f, c;
        automatic longint t;
        automatic logic [75:0] d;
        #10 f = $fopen({dir, "/prog.txt"}, "r");
        if (f != 0) begin while ($fscanf(f, "%d %d %h", t, c, d) == 3) prog.push_back('{t, c, d}); $fclose(f); end
    end
    int  n_prog = 0, n_answer = 0;
    always @(posedge clk) if (!rst_n) cp_valid <= '0;
    else begin
        if ((cp_valid & cp_ready) != '0) cp_valid <= '0;
        if (cp_valid == '0 && prog.size() != 0 && prog[0].t <= now) begin
            cp_valid <= NCH'(1) << prog[0].ch;
            cp_d     <= prog[0].d;
            n_prog   <= n_prog + 1;
            void'(prog.pop_front());
        end
        n_answer <= n_answer + $countones(dn_valid);
    end

    // ------------------------------------------------------------ what happens inside, for the judge
    int fe;
    bit brief;
    logic [1:0][7:0] part;
    initial begin
        brief = arg("brief", 0) != 0;
        part  = {8'(arg("part1", 0)), 8'(arg("part0", 0))};
        #30000 if (part != '0) force u_st.u_disp.cfg_lines = part;      // speed runs with four channels of sixteen: only their words travel along the chain, as in tb/engine/tb_engine.sv
    end
    initial #10 fe = $fopen({dir, "/eng.txt"}, "w");
    final $fclose(fe);
    always @(posedge clk) if (rst_n) begin
        if (u_st.ly_valid && u_st.ly_ready) $fdisplay(fe, "L %0d %0d %0d %h", now, u_st.ly_page, u_st.ly_res, {u_st.cfg_nf, u_st.cfg_nr, u_st.cfg_first, u_st.cfg_ktop, u_st.cfg_s32, u_st.cfg_grps, u_st.cfg_units, u_st.cfg_pad, u_st.cfg_pages,
            u_st.cfg_exp_i, u_st.cfg_exp_o, u_st.cfg_exp_d, 21'(u_st.cfg_ring), u_st.cfg_rwords, u_st.cfg_rdown, u_st.cfg_qmask, u_st.cfg_smask, u_st.cfg_lead, u_st.cfg_qa, u_st.cfg_sa});
        if (u_st.x_valid && !brief) $fdisplay(fe, "X %0d %0d %h", now, u_st.x_word, u_st.x_data);
        if (u_st.c_valid && u_st.c_ready) $fdisplay(fe, "C %0d %0d %0d %0d %0d %0d", now, u_st.c_token, u_st.c_slot, u_st.c_expert, u_st.c_gate, u_st.c_last);
        if (u_st.layer_done) $fdisplay(fe, "D %0d %0d", now, n_hbf);
        for (int i = 0; i < NCH; i++) if (u_st.e_cp_valid[i] && u_st.e_cp_ready[i]) $fdisplay(fe, "P %0d %0d %h", now, i, u_st.e_cp_d);
        for (int i = 0; i < NCH; i++) if (u_st.e_dn_valid[i]) $fdisplay(fe, "N %0d %0d %0d %0d", now, i, dn_tag[i], dn_err[i]);
        for (int i = 0; i < NCH; i++) for (int k = 0; k < 4; k++) if (u_st.ev_valid[i][k]) $fdisplay(fe, "E %0d %0d %0d %0d", now, i, k, u_st.ev_d[i][k]);
        for (int i = 0; i < NCH; i++) if (u_st.e_er_valid[i]) $fdisplay(fe, "E %0d %0d %0d %0d", now, i, er_lane[i], {1'b1, er_code[i], er_page[i]});
        for (int i = 0; i < NCH; i++) if (cp_valid[i] && cp_ready[i]) $fdisplay(fe, "p %0d %0d %h", now, i, cp_d);
        for (int i = 0; i < NCH; i++) if (dn_valid[i]) $fdisplay(fe, "n %0d %0d %0d %0d", now, i, dn_tag[i], dn_err[i]);
    end

    // ------------------------------------------------------------ memories
    logic [511:0]  img [1 << MEM_LG];
    int            n_img, n_pin, wrong = 0, n_copy = 0, n_words = 0;
    logic          load = 1'b0, dump = 1'b0;
    longint        n_hbf = 0, n_fill = 0, t_hbf0 = 0, t_hbf1 = 0;
    initial begin
        n_img = arg("n_img", 0); n_pin = arg("n_pin", 0);
        #10 if (n_img != 0) $readmemh({dir, "/flash.hex"}, img);
        #10 load = 1'b1;
    end
    always @(posedge clk) if (rst_n) begin
        automatic int k = 0;
        for (int i = 0; i < NCH; i++) k += $countones(r_valid[i] & r_ready[i]);
        n_hbf <= n_hbf + longint'(k);
        if (k != 0) begin t_hbf1 <= now; if (n_hbf == 0) t_hbf0 <= now; end
        n_fill <= n_fill + longint'($countones(ev_fill));
    end
    for (genvar i = 0; i < NCH; i++) begin : ch
        logic            m_hw_valid, m_hw_ready, m_hr_valid, m_hr_ready, m_hd_valid;
        logic [24:0]     m_hw_addr, m_hr_addr;
        logic [2047:0]   m_hw_data, m_hd_data;
        ring_link #(.NST(NST)) u_ring (.clk_e(clk), .rst_e_n(rst_n), .e_hw_valid(hw_valid[i]), .e_hw_ready(hw_ready[i]), .e_hw_addr(hw_addr[i]), .e_hw_data(hw_data[i]), .e_hr_valid(hr_valid[i]), .e_hr_ready(hr_ready[i]),
            .e_hr_addr(hr_addr[i]), .e_hd_valid(hd_valid[i]), .e_hd_data(hd_data[i]), .e_hw_done(hw_done[i]), .up_e(), .clk_m, .rst_m_n, .m_hw_valid, .m_hw_ready, .m_hw_addr, .m_hw_data, .m_hr_valid, .m_hr_ready, .m_hr_addr,
            .m_hd_valid, .m_hd_data, .up_m());
`ifdef MEM_REAL
        hbm4_slice #(.A_W(18)) u_hbm (.clk(clk_m), .rst_n(rst_m_n), .cfg_rate(10'd256), .cfg_lat(10'd100), .w_valid(m_hw_valid), .w_ready(m_hw_ready), .w_addr(m_hw_addr[17:0]), .w_data(m_hw_data),
            .r_valid(m_hr_valid), .r_ready(m_hr_ready), .r_addr(m_hr_addr[17:0]), .d_valid(m_hd_valid), .d_data(m_hd_data), .n_w(), .n_r());
`else
        dma_hbm u_hbm (.clk(clk_m), .rst_n(rst_m_n), .t_now(now_m), .cfg_rate(10'(h_rate)), .cfg_lat(16'(h_lat)), .cfg_stop_pm(10'(h_stop)), .cfg_wstop_pm(10'(h_wstop)), .cfg_fair(16'(h_fair)), .dump(1'b0),
            .w_valid(m_hw_valid), .w_ready(m_hw_ready), .w_addr(m_hw_addr), .w_data(m_hw_data), .r_valid(m_hr_valid), .r_ready(m_hr_ready), .r_addr(m_hr_addr), .d_valid(m_hd_valid), .d_data(m_hd_data), .n_w(), .n_r(), .most());
        initial begin                           // ring and resident experts
            automatic logic [2047:0] pin [1 << HI_LG];
            @(posedge load);
            if (n_pin != 0) begin
                $readmemh($sformatf("%s/hbm%0d.hex", dir, i), pin);
                for (int a = 1 << HA_W; a < (1 << HA_W) + n_pin; a++) u_hbm.mem[a] = pin[a];
            end
        end
`endif
        logic [9:0]      viol;
        dma_flash #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_flash (.clk, .rst_n, .t_now(now), .cfg_half(1'b0), .cfg_tr(f_tr), .cfg_lat(32'd100), .cfg_tprog(f_tprog), .cfg_terase(f_terase), .cfg_rate(10'(f_rate)), .cfg_shuffle(1'b1),
            .cfg_retry_pm(10'(f_retry)), .cfg_cecc_pm(10'(f_cecc)), .cfg_stall_pm(10'(f_stall)), .cfg_wstall_pm(10'(f_stall)), .cfg_full_pm(10'd0), .cfg_hot_ppm(20'd0), .cfg_link_ppm(20'(f_link)), .cfg_stop(16'd0), .cfg_keep(1'b0),
            .cfg_cap(25'h1000000), .cfg_max_units(8'd64), .cfg_max_prog(8'd64), .cfg_max_erase(8'd16), .dump(1'b0),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ar_addr[i]), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(r_valid[i]), .r_ready(r_ready[i]), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]),
            .aw_valid(aw_valid[i]), .aw_ready(aw_ready[i]), .aw(aw[i]), .w_valid(w_valid[i]), .w_ready(w_ready[i]), .w(w[i]), .b_valid(b_valid[i]), .b_d(b[i]), .viol, .n_sense(), .n_prog(), .n_erase(), .max_plane());
        initial begin                           // weights: word n of the image is beat n % 64 of page n / 64 (pages count lane first)
            automatic int f, c, p;
            @(posedge load);
            for (int n = 0; n < n_img; n++) u_flash.mem[longint'(u_flash.blk(n >> 6)) << (BLK_LG + 6) | longint'(u_flash.idx(n >> 6) * 64 + n % 64)] = img[i * ((1 << MEM_LG) / NCH) + n];
            f = $fopen({dir, "/lost.lst"}, "r");
            if (f != 0) begin while ($fscanf(f, "%d %d", c, p) == 2) if (c == i) u_flash.lost[p] = 1; $fclose(f); end
        end
        // copies under way, by tag; at the answer all their words have to be there
        logic [75:0] open [256];
        logic [255:0] is_open = '0;
        task automatic judge(input logic [7:0] tag, input logic [3:0] err);
            automatic logic [75:0] c = open[tag];
            automatic int page = int'(c[64:43]) << 2 | int'(c[42:41]), word = int'(c[40:16]), count = int'(c[15:0]), bad = 0, lost = 0;
            if (!is_open[tag]) begin wrong++; $display("WRONG %0d: channel %0d answers tag %h that is not open", now, i, tag); return; end
            is_open[tag] = 1'b0;
            if (err > 4'd1 || c[66]) begin $display("COPY %0d channel %0d tag %h refused or a list, answer %0d", now, i, tag, err); return; end
            n_copy++;
`ifndef MEM_REAL
            for (int k = 0; k < count; k++) begin
                if (!c[65] && u_flash.lost.exists(page + k)) begin lost++; continue; end
                for (int t = 0; t < 64; t++) begin
                    automatic logic [2047:0] x = !c[65] ? u_hbm.get(word + 16*k + t/4) : '0;
                    automatic logic [511:0]  want = !c[65] ? dma_tb_pkg::fill(0, 32'((page + k) * 64 + t)) : dma_tb_pkg::fill(1, 32'((word + 16*k + t/4) * 4 + t%4));
                    automatic logic [511:0]  got  = !c[65] ? x[512*(t%4) +: 512] : u_flash.copy(page + k) < 0 ? 'x : u_flash.get(u_flash.copy(page + k), page + k, t);
                    n_words++;
                    if (got !== want) bad++;
                end
            end
`endif
            if (bad != 0) begin wrong++; $display("WRONG %0d: channel %0d, copy with tag %h (%s, page %0d, word %h, %0d pages): %0d pieces of 64 bytes are not there when the answer comes", now, i, tag, c[65] ? "to flash" : "from flash", page, word, count, bad); end
            if ((err != 0) != (lost != 0)) begin wrong++; $display("WRONG %0d: channel %0d, copy with tag %h: answer %0d, %0d pages were lost", now, i, tag, err, lost); end
        endtask
        always @(posedge clk) if (rst_n) begin
            if (u_st.e_dn_valid[i] || dn_valid[i]) judge(dn_tag[i], dn_err[i]);
            if (u_st.e_cp_valid[i] && u_st.e_cp_ready[i]) begin open[u_st.e_cp_d[75:68]] = u_st.e_cp_d; is_open[u_st.e_cp_d[75:68]] = 1'b1; end
            if (cp_valid[i] && cp_ready[i]) begin open[cp_d[75:68]] = cp_d; is_open[cp_d[75:68]] = 1'b1; end
            if (viol != '0) begin $display("WRONG %0d: channel %0d breaks a rule of the flash: %b", now, i, viol); wrong++; $finish; end
        end
    end
    int f_tr, f_tprog, f_terase, f_rate, f_retry, f_cecc, f_stall, f_link, h_rate, h_lat, h_stop, h_wstop, h_fair;
    initial begin
        f_tr = arg("tr", 1000); f_tprog = arg("tprog", 4000); f_terase = arg("terase", 4000); f_rate = arg("rate", 192); f_retry = arg("retry", 0); f_cecc = arg("cecc", 0); f_stall = arg("stall", 0); f_link = arg("link", 0);
        h_rate = arg("hrate", 205); h_lat = arg("hlat", 100); h_stop = arg("hstop", 0); h_wstop = arg("hwstop", 0); h_fair = arg("hfair", 256);
    end

    // ------------------------------------------------------------ end
    longint seen = 0, moved = 0;
    always @(negedge clk) if (rst_n) begin
        automatic longint s = n_hwq + n_in + n_hbf + longint'(n_answer);
        if (s != seen) begin seen = s; moved = now; end
        if (done && prog.size() == 0 && n_answer == n_prog && cp_valid == '0) begin
            $display("RATE flash beats %0d from cycle %0d to %0d, %0.1f GB/s for each channel, words filled up %0d, copies %0d with %0d pieces", n_hbf, t_hbf0, t_hbf1, 64.0 * real'(n_hbf) / real'(NCH) / real'(t_hbf1 - t_hbf0 + 1), n_fill, n_copy, n_words);
            if (wrong == 0) $display("END cycles %0d pieces %0d packets_in %0d waited %0d", now, n_hwq, n_in, n_wait);
            else $display("END WRONG %0d", wrong);
            $finish;
        end else if (now - moved > longint'(limit) || now > longint'(max)) begin
            $display("STUCK at %0d", now);
            u_net.show();
            $finish;
        end
    end
endmodule
`default_nettype wire
