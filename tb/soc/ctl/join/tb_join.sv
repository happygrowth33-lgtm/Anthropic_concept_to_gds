// The tile of the controller joined with its neighbours: the port of the mesh (gray_port, both ends, a clock of its own at the far one) and one real flash
// channel with its DMA (chan_port inside the strip, as tb/soc/dma/dma_dut.sv puts it together) with the models of the flash and of the HBM port of the DMA's bench.
// Behind the mesh a model of the memory and of the nodes, at the other 31 channels a small model of the DMA.
// mode 0: PLAY of the table that table.py has written, with flash care; mode 1: LOAD of 256 pages into the flash and back again. run.py builds, starts and judges.
module tb_join;
    localparam int RC = 2;                             // the real channel
    localparam int BOX = 'h1FC00 / 4, NW = 32768;      // the box of the program (docs/design/ctl.md, chapter 4) and the RAM, in words
    localparam int L0 = 3 << 17, LN = 256;             // pages 0 and 1 of all planes of block 3
    localparam int W0 = 'h20000, V0 = 'h40000;         // words of the port: where LOAD begins, and where it puts what it has read back
    logic clk = 0, s_clk = 0, m_clk = 0, rst_n = 1;
    always #1 clk = !clk;                              // controller 500 MHz, strip 1 GHz, mesh 510 MHz: nothing to do with each other
    initial begin #0.7; forever #0.98 m_clk = !m_clk; end
    // The clock of the strip stands still from 60 ns on until the program has come to main(): the ROM checks the program and the program clears its variables,
    // 60,000 cycles in which nothing happens in the strip, but the simulation would spend most of its time there.
    logic s_run = 1; int unsigned pc_main = 0, pc_give = 0, pc_irq = 0;
    initial begin #0.3; forever begin #0.5; if (s_run || s_clk) s_clk = !s_clk; end end
    initial begin #60; if (pc_main != 0) s_run = 0; end

    string ram, tab;
    int unsigned mode = 0, cycles = 200000, slow = 20, steps = 1;
    logic uart_tx, si_valid, si_ready, so_valid, hang, sleeping;
    logic [633:0] si_d, so_d;
    logic [31:0] cp_valid, cp_ready, dn_valid, er_valid;
    logic [75:0] cp_d;
    logic [31:0][7:0] dn_tag; logic [31:0][3:0] dn_err, er_code; logic [31:0][21:0] er_page; logic [31:0][1:0] er_lane;
    logic [1:0] win_open, ch_v, ca_v;
    logic [1:0][15:0] win_close_in; logic [1:0][52:0] ch_o; logic [1:0][31:0] ca_i;
    logic [7:0] share, cfg_open, cfg_erases; logic [15:0] cfg_t_prog, cfg_t_erase, cfg_t_read; logic [24:0] cfg_lo, cfg_hi;
    ctl_tile #(.UART_DIV(16), .ROM_FILE("rom.hex")) dut (.clk, .rst_n, .s_clk, .s_rst_n(rst_n), .strap(16'h0001), .tck(1'b0), .tms(1'b1), .trst_n(1'b0), .tdi(1'b0),
        .tdo(), .tdo_oe(), .uart_rx(1'b1), .uart_tx, .irq_i('0), .st_resetsb_n(), .st_resetbd_n(), .st_refclk_en(), .st_strap(), .st_chipid(), .st_ready('1),
        .st_cattrip('0), .st_temp('0), .si_valid, .si_ready, .si_d, .so_valid, .so_d, .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page,
        .er_lane, .er_code, .win_open, .win_close_in, .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases, .ch_v, .ch_o, .ca_v,
        .ca_i, .link_irq('0), .hang, .sleeping);

    // ------------------------------------------------------------ the RAM of the program
    `define RAM(B, L) dut.u_mem.bank[B].lane[L].u_ram.mem[a[12:0]]
    function automatic void poke(input int a, input logic [31:0] v);
        case (a[14:13])
            2'd0: begin `RAM(0, 0) = v[7:0]; `RAM(0, 1) = v[15:8]; `RAM(0, 2) = v[23:16]; `RAM(0, 3) = v[31:24]; end
            2'd1: begin `RAM(1, 0) = v[7:0]; `RAM(1, 1) = v[15:8]; `RAM(1, 2) = v[23:16]; `RAM(1, 3) = v[31:24]; end
            2'd2: begin `RAM(2, 0) = v[7:0]; `RAM(2, 1) = v[15:8]; `RAM(2, 2) = v[23:16]; `RAM(2, 3) = v[31:24]; end
            2'd3: begin `RAM(3, 0) = v[7:0]; `RAM(3, 1) = v[15:8]; `RAM(3, 2) = v[23:16]; `RAM(3, 3) = v[31:24]; end
        endcase
    endfunction
    function automatic logic [31:0] box(input int n);  // the box lies in the last bank
        automatic int a = BOX + n;
        return {`RAM(3, 3), `RAM(3, 2), `RAM(3, 1), `RAM(3, 0)};
    endfunction

    // ------------------------------------------------------------ the link to the mesh
    logic a_rst_n, b_rst_n, ab_clk, ab_v, ab_cr, ba_clk, ba_v, ba_cr, mi_valid, mi_ready = 0, mo_valid = 0, mo_ready;
    logic [633:0] ab_d, ba_d, mi_d, mo_d; logic [7:0] stat_a, stat_b;
    soc_rst u_ra (.clk, .rst_ni(rst_n), .rst_no(a_rst_n));
    soc_rst u_rb (.clk(m_clk), .rst_ni(rst_n), .rst_no(b_rst_n));
    gray_port #(.W(634)) u_a (.clk, .rst_n(a_rst_n), .t_valid(si_valid), .t_ready(si_ready), .t_d(si_d), .a_valid(), .a_h(), .r_valid(so_valid), .r_pop(so_valid),
        .r_d(so_d), .lo_clk(ab_clk), .lo_v(ab_v), .lo_cr(ab_cr), .lo_d(ab_d), .li_clk(ba_clk), .li_v(ba_v), .li_cr(ba_cr), .li_d(ba_d), .stat(stat_a));
    gray_port #(.W(634)) u_b (.clk(m_clk), .rst_n(b_rst_n), .t_valid(mo_valid), .t_ready(mo_ready), .t_d(mo_d), .a_valid(), .a_h(), .r_valid(mi_valid),
        .r_pop(mi_valid && mi_ready), .r_d(mi_d), .lo_clk(ba_clk), .lo_v(ba_v), .lo_cr(ba_cr), .lo_d(ba_d), .li_clk(ab_clk), .li_v(ab_v), .li_cr(ab_cr), .li_d(ab_d),
        .stat(stat_b));

    // ------------------------------------------------------------ memory behind the mesh: units of 64 bytes at {half, port, word, quarter}, soc.md section 6
    logic [511:0] hbm [int unsigned];
    function automatic logic [3:0] portof(input logic [27:0] b);
        logic [3:0] p; p = 0;
        for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ b[4*i +: 4];
        return p;
    endfunction
    function automatic int unsigned unit(input logic half, input logic [3:0] port, input logic [24:0] word, input logic [1:0] quarter);
        logic [3:0] n0; n0 = portof({3'd0, word[24:4], 4'd0}) ^ port;
        return {half, word[24:4], n0, word[3:0], quarter};
    endfunction

    // ------------------------------------------------------------ memory and nodes: every packet back has a time
    typedef struct packed { logic [31:0] at; logic [633:0] d; } back_t;
    back_t back [$];
    int unsigned now = 0, n_rec = 0, n_req = 0, n_wr = 0, n_more = 0, bad = 0;
    int fd, exp_fd;
    logic [31:0] e_q, e_xm, e_ym, ad; logic [511:0] e_d, dd;
    logic [3:0] kind; logic [24:0] adr; logic [511:0] d; logic [63:0] ex; logic [9:0] xm; logic [16:0] ym;
    function automatic logic [57:0] head(input logic [24:0] a, input logic [3:0] k); return {k, a, 1'b0, 1'b0, 17'd1 << 6, 10'd1}; endfunction
    task automatic answer(input int unsigned wait_, input logic [24:0] a, input logic [3:0] k, input logic [511:0] v);
        automatic back_t b;
        b.at = now + wait_ + 32'($urandom_range(0, slow)); b.d = {head(a, k), 64'd0, v}; back.push_back(b);
    endtask
    always @(posedge m_clk) begin
        now <= now + 1; mi_ready <= $urandom_range(0, 9) != 0;
        if (mo_ready) mo_valid <= 1'b0;
        if (mi_valid && mi_ready) begin
            {kind, adr} = mi_d[633 -: 29]; ex = mi_d[575:512]; d = mi_d[511:0]; xm = mi_d[576 +: 10]; ym = mi_d[586 +: 17];
            case (kind)
                4'd0: begin                            // read request: one field per column of ports, 1 to 16 words
                    n_req++;
                    for (int c = 0; c < 8; c++) if (d[64*c + 63]) begin
                        if (!xm[c+1]) begin bad++; $display("read request: field %0d without its column", c); end
                        for (int w = 0; w <= int'(d[64*c + 25 +: 4]); w++) for (int k = 0; k < 4; k++) begin
                            automatic int unsigned u = unit(ym[7] || ym[12], {ym[0] || ym[12], 3'(c)}, d[64*c +: 25] + 25'(w), 2'(k));
                            answer(60, {8'd0, d[64*c + 29 +: 17]} + 25'(w * 4 + k), 4'd6, hbm.exists(u) ? hbm[u] : 512'd0);
                        end
                    end
                end
                4'd5: begin                            // 64 bytes to one port
                    automatic logic [3:0] p = {ym[0] || ym[12], 3'd0};
                    n_wr++;
                    for (int c = 0; c < 8; c++) if (xm[c+1]) p[2:0] = 3'(c);
                    hbm[unit(ym[7] || ym[12], p, adr, ex[1:0])] = d;
                    answer(60, {15'd0, 2'd0, 4'd0, ex[19:16]}, 4'd2, '0);
                end
                4'd3: begin                            // record: compared, its places go back, two counters answer
                    n_rec++;
                    if ($fscanf(exp_fd, "%h %h %h %h\n", e_q, e_xm, e_ym, e_d) != 4) begin n_more++; bad++; end
                    else if (e_q[2:0] != adr[2:0] || e_xm[9:0] != xm || e_ym[16:0] != ym || e_d != d) begin
                        bad++;
                        if (bad < 5) $display("record %0d wrong: queue %0d columns %h rows %h\n is     %h\n should %h", n_rec, adr[2:0], xm, ym, d, e_d);
                    end
                    for (int x = 0; x < 10; x++) for (int y = 0; y < 13; y++) if (xm[x] && ym[y]) begin
                        answer(40, {3'd0, adr[2:0], 4'(x), 5'(y), 2'd2, 8'd0}, 4'd2, '0);
                        if (d[64 + 6 +: 8] != 0 && d[480] && d[490 + 6]) answer(140, {11'd0, d[64 +: 6], d[64 + 6 +: 8]}, 4'd1, '0);
                    end
                end
                4'd1, 4'd2, 4'd4: ;                    // counters, places and registers of nodes: nothing to answer
                default: begin bad++; $display("packet of kind %0d", kind); end
            endcase
        end
        if (!mo_valid || mo_ready) for (int i = 0; i < back.size(); i++) if (back[i].at <= now) begin
            mo_valid <= 1'b1; mo_d <= back[i].d; back.delete(i); break;
        end
    end

    // ------------------------------------------------------------ the real channel: its strip, its flash and its HBM port
    logic r_ready, r_dv, r_ev, hwv, hwr, hrv, hrr, hdv, stv, lup, dump = 0;
    logic [7:0] r_dt, max_plane; logic [3:0] r_de, r_ec, arv, arr, rv, rr, awv, awr, wv, wr, bv, lostv; logic [21:0] r_ep; logic [1:0] r_el;
    logic [3:0][13:0] arid, rid; logic [3:0][35:0] ara; logic [3:0][7:0] arl; logic [3:0][8:0] aru, ru; logic [3:0][511:0] rd, wd; logic [3:0][66:0] aw; logic [3:0][25:0] bd;
    logic [24:0] hwa, hra; logic [2047:0] hwd, hdd, std; logic [9:0] viol; logic [31:0] n_sense, n_prog, n_erase, n_w, n_r; longint t_now = 0;
    logic [31:0] m_dn_valid = '0; logic [31:0][7:0] m_dn_tag; logic [31:0][3:0] m_dn_err;
    always_comb begin
        cp_ready = '1; {er_valid, er_page, er_lane, er_code} = '0; {dn_valid, dn_tag, dn_err} = {m_dn_valid, m_dn_tag, m_dn_err};
        cp_ready[RC] = r_ready; er_valid[RC] = r_ev; er_page[RC] = r_ep; er_lane[RC] = r_el; er_code[RC] = r_ec; dn_valid[RC] = r_dv; dn_tag[RC] = r_dt; dn_err[RC] = r_de;
    end
    always @(negedge s_clk) t_now <= t_now + 1;
    logic cu_busy = 0;                                 // words of the store on the wires up, the copies wait: one cycle in ten
    always @(posedge s_clk) cu_busy <= $urandom_range(9) == 0;
    dma_dut #(.PL_LG(7), .BLK_LG(10)) u_real (.clk(s_clk), .rst_n, .cm_v(1'b0), .cm_op('0), .cm_d('0), .ev(), .cp_valid(cp_valid[RC]), .cp_ready(r_ready), .cp_d,
        .win_open(win_open[RC / 16]), .win_close_in(win_close_in[RC / 16]), .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_erases, .cfg_lo, .cfg_hi,
        .cu_busy, .dn_valid(r_dv), .dn_tag(r_dt), .dn_err(r_de),
        .er_valid(r_ev), .er_page(r_ep), .er_lane(r_el), .er_code(r_ec), .cfg_ring(14'd4320), .cfg_grps({6'd16, 6'd20}),
        .cfg_pad({6'd48, 6'd32}), .cfg_units({7'd5, 7'd8}), .cfg_pages({16'd12, 16'd23}), .ar_valid(arv), .ar_ready(arr), .ar_id(arid), .ar_addr(ara), .ar_len(arl),
        .ar_user(aru), .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru), .aw_valid(awv), .aw_ready(awr), .aw, .w_valid(wv), .w_ready(wr), .w(wd),
        .b_valid(bv), .b(bd), .cfg_err('0), .link_up(lup), .hw_valid(hwv), .hw_ready(hwr), .hw_addr(hwa), .hw_data(hwd), .hr_valid(hrv), .hr_ready(hrr), .hr_addr(hra),
        .hd_valid(hdv), .hd_data(hdd), .st_v(stv), .st_d(std), .lost_v(lostv), .lost_d());
    dma_flash #(.PL_LG(7), .BLK_LG(10)) u_flash (.clk(s_clk), .rst_n, .t_now, .cfg_half(1'b0), .cfg_tr(32'd300), .cfg_lat(32'd40), .cfg_tprog(32'd2000),
        .cfg_terase(32'd5000), .cfg_rate(10'd192), .cfg_shuffle(1'b1), .cfg_retry_pm(10'd20), .cfg_cecc_pm('0), .cfg_stall_pm(10'd100), .cfg_wstall_pm(10'd100),
        .cfg_full_pm('0), .cfg_hot_ppm('0), .cfg_link_ppm('0), .cfg_stop('0), .cfg_keep(1'b1), .cfg_cap(25'h1000000), .cfg_max_units(8'd64),
        .cfg_max_prog(8'd64), .cfg_max_erase(8'd16),
        .dump, .ar_valid(arv), .ar_ready(arr), .ar_id(arid), .ar_addr(ara), .ar_len(arl), .ar_user(aru), .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru),
        .aw_valid(awv), .aw_ready(awr), .aw, .w_valid(wv), .w_ready(wr), .w(wd), .b_valid(bv), .b_d(bd), .viol, .n_sense, .n_prog, .n_erase, .max_plane);
    dma_hbm u_hbm (.clk(s_clk), .rst_n, .t_now, .cfg_rate(10'd205), .cfg_lat(16'd100), .cfg_stop_pm(10'd2), .cfg_wstop_pm(10'd2), .cfg_fair('0),
        .most(), .dump, .w_valid(hwv), .w_ready(hwr),
        .w_addr(hwa), .w_data(hwd), .r_valid(hrv), .r_ready(hrr), .r_addr(hra), .d_valid(hdv), .d_data(hdd), .n_w, .n_r);
    int unsigned n_late = 0;                           // cycles in which a page is being written although the window is shut
    always @(posedge s_clk) if (mode == 0 && u_flash.nprog != 0 && !win_open[RC / 16]) n_late++;

    // ------------------------------------------------------------ the other channels: a command takes 3,000 cycles, in a window 20,000 that count only while it is open
    typedef struct packed { logic [7:0] tag; logic win; } job_t;
    job_t jobs [32][$]; int left [32];
    always @(posedge s_clk) begin
        m_dn_valid <= '0;
        for (int c = 0; c < 32; c++) if (c != RC) begin
            if (cp_valid[c]) jobs[c].push_back('{tag: cp_d[75:68], win: cp_d[67]});
            if (jobs[c].size() != 0 && (!jobs[c][0].win || win_open[c / 16])) begin
                if (left[c] == 0) left[c] = jobs[c][0].win ? 20000 : 3000;
                else begin
                    left[c]--;
                    if (left[c] == 0) begin m_dn_valid[c] <= 1'b1; m_dn_tag[c] <= jobs[c][0].tag; m_dn_err[c] <= '0; void'(jobs[c].pop_front()); end
                end
            end
        end
    end

    // ------------------------------------------------------------ registers of the base dies: links ready; channels 2, 10, 18 and 26 wish to have block 3 written again, again and again
    logic [1:0][3:0] cw;
    always @(posedge s_clk) begin
        ca_v <= '0;
        for (int s = 0; s < 2; s++) begin
            if (ch_v[s]) cw[s] <= 4'd9; else if (cw[s] != 0) cw[s] <= cw[s] - 1'b1;
            if (cw[s] == 4'd1) begin
                ca_v[s] <= 1'b1;
                case ({ch_o[s][47:32], ch_o[s][51:49] == 3'd2})
                    {16'h8004, 1'b0}, {16'h8004, 1'b1}: ca_i[s] <= 32'h0001_0000;
                    {16'h4008, 1'b1}:                   ca_i[s] <= 32'h5001_8000;
                    {16'h4000, 1'b1}:                   ca_i[s] <= 32'h0001_0000;
                    default:                            ca_i[s] <= '0;
                endcase
            end
        end
    end

    // ------------------------------------------------------------ start, end, verdict
    logic [31:0] image [NW];
    int unsigned n = 0, wrong = 0, planes = 0, cyc = 0;
    int unsigned rec_was = 0, gap = 0, gaps = 0, gap_sum = 0, gap_max = 0, gap_over = 0;    // cycles from record to record inside a step; how many of them took more than 150
    int unsigned per = 1, n_out = 0, ways = 0, way_sum = 0, way_max = 0;    // records of a step; ways from the last record of a step to the first of the next one: they wait for the end of the step
    int j4 = 4, j16 = 16, j64 = 64, j128 = 128, jln = LN * 16;       // bounds from the command line: a loop with constant ones is written out by the simulator, 19 MB of code
    task automatic judge();
        if (mode == 1) for (int i = 0; i < jln; i++) begin           // what came back from the flash, in HBM
            automatic logic [2047:0] want;
            for (int q = 0; q < j4; q++) want[512*q +: 512] = dma_tb_pkg::fill(1, 32'(W0 + i) * 4 + 32'(q));
            n++; if (!u_hbm.mem.exists(V0 + i) || u_hbm.mem[V0 + i] !== want) wrong++;
        end else for (int i = 0; i < j16; i++) for (int p = 0; p < j128; p++) begin        // the pages of the block that was written again
            automatic int pg = L0 | i << 7 | p;
            n++;
            for (int t = 0; t < j64; t++) if (u_flash.get(u_flash.copy(pg), pg, t) !== dma_tb_pkg::fill(0, 32'(pg * 64 + t))) begin wrong++; break; end
            if (i == 0 && u_flash.nxt.exists(L0 >> 17 << 7 | p) && u_flash.nxt[L0 >> 17 << 7 | p] == 16) planes++;
        end
    endtask
    initial begin
        void'($value$plusargs("ram=%s", ram)); void'($value$plusargs("tab=%s", tab)); void'($value$plusargs("mode=%d", mode)); void'($value$plusargs("cycles=%d", cycles));
        void'($value$plusargs("steps=%d", steps)); void'($value$plusargs("per=%d", per)); void'($value$plusargs("slow=%d", slow));
        void'($value$plusargs("jln=%d", jln)); void'($value$plusargs("j4=%d", j4));
        void'($value$plusargs("j16=%d", j16)); void'($value$plusargs("j64=%d", j64)); void'($value$plusargs("j128=%d", j128));
        void'($value$plusargs("pcmain=%h", pc_main)); void'($value$plusargs("pcgive=%h", pc_give)); void'($value$plusargs("pcirq=%h", pc_irq));
        $readmemh(ram, image);
        for (int i = 0; i < BOX; i++) poke(i, image[i]);
        for (int i = BOX; i < NW; i++) poke(i, $urandom);
        poke(BOX + 2, 32'h4F545541);                   // AUTORUN: the command stands in the box before the program runs
        if (mode == 1) begin                           // LOAD of three copies: the real channel there and back again, and one of another channel
            poke(BOX + 3, 32'd2); poke(BOX + 4, 32'h80300000); poke(BOX + 5, 0); poke(BOX + 6, 3); poke(BOX + 7, 0);
            hbm['hC000] = {128'd0, 32'd100, 32'd0, 32'd0, 32'd5, 32'(LN), 32'(V0), 32'(L0 >> 2), 32'(RC), 32'(LN), 32'(W0), 32'(L0 >> 2), 32'h1000000 | 32'(RC)};
        end else begin
            poke(BOX + 3, 32'd1); poke(BOX + 4, 32'h80100000); poke(BOX + 5, 0); poke(BOX + 6, steps); poke(BOX + 7, 1);
        end
        fd = $fopen({tab, ".mem"}, "r");
        while ($fscanf(fd, "%h %h\n", ad, dd) == 2) hbm[ad] = dd;
        $fclose(fd); exp_fd = $fopen({tab, ".exp"}, "r");
        #0.1 rst_n = 0; #21.6 rst_n = 1;               // falls before the first edge of any clock: all registers begin with random values
        #20 dut.u_dma.cfg_t_prog = 16'd83; dut.u_dma.cfg_t_erase = 16'd79;       // this flash is faster than a real one: 2,000 and 5,000 cycles; units of the window
        for (int i = 0; i < int'(cycles); i++) begin @(posedge clk); if (i > 3000 && box(0) == 32'h31584F42 && box(9) == 1) break; end
        repeat (200) @(posedge clk);
        judge();
        $write("\nJOIN cycles=%0d records=%0d unexpected=%0d bad=%0d reads=%0d writes=%0d compared=%0d wrong=%0d ", cyc, n_rec, n_more, bad, n_req, n_wr, n, wrong);
        $write("sensed=%0d programs=%0d erases=%0d rules=%0d planes=%0d late=%0d ", n_sense, n_prog, n_erase, viol, planes, n_late);
        $write("done=%0d result=%0d good=%0d faults=%0d pages=%0d hang=%0d port=%0d ", box(9), box(10), box(13), box(31), box(24), hang, {stat_a, stat_b});
        $display("gaps=%0d gap_sum=%0d gap_max=%0d gap_over=%0d ways=%0d way_sum=%0d way_max=%0d", gaps, gap_sum, gap_max, gap_over, ways, way_sum, way_max);
        $finish;
    end

    // ------------------------------------------------------------ what the program says over the serial line
    logic [7:0] ch;
    initial forever begin
        @(negedge uart_tx); repeat (24) @(posedge clk);
        for (int i = 0; i < 8; i++) begin ch[i] = uart_tx; repeat (16) @(posedge clk); end
        $write("%c", ch);
    end

    // ------------------------------------------------------------ times: from the interrupt of a counter to its handler, from the first instruction of dma_give to the
    // command at the strip, from the answer of the DMA to the next command, from one record to the next
    int unsigned w0 = 0, g0 = 0, n_turn = 0, n_give = 0, d0 [32]; logic was = 0;
    wire [31:0] pc = dut.u_core.u_core.u_ibex_core.id_stage_i.pc_id_i; wire pc_v = dut.u_core.u_core.u_ibex_core.id_stage_i.instr_valid_i;
    always @(posedge clk) begin
        cyc <= cyc + 1; was <= dut.u_core.irq[8];
        if (si_valid && si_ready && si_d[633 -: 4] == 4'd3) begin
            gap = cyc - rec_was;
            if (n_out % per != 0) begin
                gaps++; gap_sum += gap;
                if (gap > gap_max) gap_max = gap;
                if (gap > 150) gap_over++;
            end else if (n_out != 0) begin
                ways++; way_sum += gap;
                if (gap > way_max) way_max = gap;
            end
            rec_was = cyc; n_out++;
        end
        if (!was && dut.u_core.irq[8]) w0 = cyc;
        if (pc_v && pc == pc_irq && w0 != 0) begin $display("[counter reached: %0d cycles until the first instruction of its handler]", cyc - w0); w0 = 0; end
        if (pc_v && pc == pc_give) g0 = cyc;
        if (pc_v && pc == pc_main && !s_run) begin s_run = 1; $display("[main() after %0d cycles]", cyc); end
    end
    initial for (int i = 0; i < 32; i++) d0[i] = 0;
    always @(posedge s_clk) begin
        if (cp_valid != 0 && g0 != 0) begin if (n_give++ < 6) $display("[copy command: %0d cycles from the first instruction of dma_give to the strip]", cyc - g0); g0 = 0; end
        for (int c = 0; c < 32; c++) begin
            if (dn_valid[c]) d0[c] = cyc;
            if (cp_valid[c] && d0[c] != 0) begin if (n_turn++ < 6) $display("[channel %0d: %0d cycles from the answer to the next command]", c, cyc - d0[c]); d0[c] = 0; end
        end
    end
endmodule
