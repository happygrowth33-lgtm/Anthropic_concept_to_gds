// tb_hbm: controller with RAMs, PHY and N_PC device models; traffic generators and data check.
//
// Every write carries its address and a serial number, so the check knows which write a read has
// seen. Port R must return the last write accepted before the read (or in the same cycle), port K
// that one or a later one. Cells that were never written must show their initial contents, which
// proves the address map (written here a second time, with plain divisions).
//
// Traffic (mode):
//   0  streams     W and R run through regions of their own, port K reads random or successive blocks
//   1  ring        R follows W in one circular buffer, `behind` words behind (set with `place`)
//   2  collisions  short random runs of W and R and random blocks in one small region
//   3  pages       W as in 0; R reads short random runs in a region of its own, as a DMA does that copies pages
// Words of a request of port K (k_kind):
//   0 all 16   1 k_mask   2 one   3 two of one parity   4 two of both parities   5 a pair of one column
//   6 1 to 16 at random   7 an entry of V4.1-Flash: scales in word 0 or 1, codes in word 2 to 15
//   8 the same with the scales in the word of the same parity   9 any of these, drawn for each request
// With k_list requests come from +klist=<file> in their order, one line {mask, block} per request.
// The reference knows only the request: the words that are due are the bits of its mask, lowest first.
//
// With TWIN defined the controller of before (old_ctrl.py) runs beside it on the same requests, with a PHY
// and models of its own, and every output has to be the same in every cycle: from a reset to the first
// request that does not want all 16 words.
`default_nettype none
module tb_hbm
    import hbm_pkg::*, hbm4_pkg::*, hbm4_cfg_pkg::*;
#(
    parameter int N_PC   = 8,
    parameter int RATE   = 9375,
    parameter int PRESET = 0,
    parameter int WB_LG  = 7,
    parameter int A_W    = 25,
    localparam int DW    = 256 * N_PC
) (
    input  wire                 clk,
    input  wire                 rst_n,

    // ports driven by the test itself
    input  wire                 ext,
    input  wire                 x_hw_valid, x_hr_valid, x_kr_valid,
    input  wire [A_W-1:0]       x_hw_addr, x_hr_addr,
    input  wire [DW-1:0]        x_hw_data,
    input  wire [A_W-5:0]       x_kr_addr,
    input  wire [4:0]           x_kr_tag,
    input  wire [15:0]          x_kr_mask,
    output logic                hw_ready, hr_ready, kr_ready, hd_valid, kd_valid, kd_last,
    output logic [DW-1:0]       hd_data, kd_data,
    output logic [4:0]          kd_tag,
    output logic [3:0]          kd_word,

    // generators
    input  wire [2:0]           on,                 // {K, R, W}
    input  wire [1:0]           mode,
    input  wire                 k_seq,
    input  wire [3:0]           k_kind,             // words of a request, see above
    input  wire [15:0]          k_mask,
    input  wire                 k_low,              // always the lowest free tag, so it is used again at once
    input  wire                 k_swift,            // a request that waits for a tag takes it in the cycle of its last word
    input  wire                 k_list,             // requests from the file
    input  wire [31:0]          w_base, r_base, size, behind,    // words
    input  wire [31:0]          k_base, k_size,     // blocks
    input  wire [10:0]          w_rate, r_rate, k_rate,         // words per 1024 cycles; 1024: as fast as possible
    input  wire [31:0]          r_max, k_max,       // words, blocks on their way
    input  wire [7:0]           pause,              // chance of a pause per cycle, 1/256
    input  wire                 prof_on,            // rates from +profile=<file>, one line per 1000 cycles
    input  wire [31:0]          prof_at, prof_n,    // first line and number of lines

    // settings; all ones keeps the value that belongs to pin rate and preset
    input  wire [15:0]          o_k_share, o_w_hi, o_w_len, o_r_len, o_r_burst, o_ref_max, o_t_refi, o_idle, o_w_ilv,
    input  wire                 place,              // put the write stream `behind` words ahead of the read stream
    input  wire                 trace_on,
    input  wire                 clear,              // restart the maxima

    output logic [63:0]         n_w, n_r, n_d, n_kq, n_kd, n_kf,    // words written, read, returned; requests of port K, words returned, requests answered
    output logic [63:0]         n_bad,              // wrong data, order or tags
    output logic [63:0]         r_lat, k_lat,       // sums of cycles from request to (last) word
    output logic [31:0]         r_lat_max, k_lat_max,
    output logic [31:0]         r_wait_max, r_all_max,          // port R: longest time that a read stands at the port; from its first cycle there to its data
    output logic [63:0][31:0]   r_hist,             // reads of port R by that time, 64 cycles per place, the last one for all above
    output logic [63:0]         n_ahead,            // requests of port K taken while a write to their block waited at the port
    output logic [31:0]         k_at,               // next request of the list
    output logic [31:0]         k_left_n,           // requests of the list that are not asked yet
    output logic [63:0]         n_diff, n_cmp,      // cycles in which old and new controller differ, and cycles compared (TWIN)
    output logic [31:0]         w_late, r_late, w_late_max, r_late_max,     // words behind the wanted rate
    output logic                idle,               // nothing on its way
    output hbm_stat_t           stat,
    output stat_t               dev,                // device model of pseudo-channel 0
    output logic [31:0]         n_viol, first_rules, n_pin
);
    // ------------------------------------------------------------------ design and models
    hbm_cfg_t                       cfg;
    logic                           hw_valid, hr_valid, kr_valid;
    logic [A_W-1:0]                 hw_addr, hr_addr;
    logic [DW-1:0]                  hw_data;
    logic [A_W-5:0]                 kr_addr;
    logic [4:0]                     kr_tag;
    logic [15:0]                    kr_mask;
    logic                           g_hw_valid, g_hr_valid, g_kr_valid;
    logic [A_W-1:0]                 g_hw_addr, g_hr_addr;
    logic [DW-1:0]                  g_hw_data;
    logic [A_W-5:0]                 g_kr_addr;
    logic [4:0]                     g_kr_tag;
    logic [15:0]                    g_kr_mask;
    logic                           s_v, s_go;          // a request without a tag, and the tag that comes free for it in this cycle
    assign s_go = s_v && kd_valid && kd_last;
    assign {hw_valid, hr_valid, kr_valid} = ext ? {x_hw_valid, x_hr_valid, x_kr_valid} : {g_hw_valid, g_hr_valid, g_kr_valid || s_go};
    assign {hw_addr, hw_data} = ext ? {x_hw_addr, x_hw_data} : {g_hw_addr, g_hw_data};
    assign hr_addr            = ext ? x_hr_addr : g_hr_addr;
    assign {kr_addr, kr_mask} = ext ? {x_kr_addr, x_kr_mask} : {g_kr_addr, g_kr_mask};
    assign kr_tag             = ext ? x_kr_tag : s_go ? kd_tag : g_kr_tag;
    hbm_cfg_t                       cfg_run;            // settings for the rate and preset of this run
    initial cfg_run = hbm4_ctl(run_rate(RATE), run_preset(PRESET));
    always_comb begin
        cfg = cfg_run;
        if (o_k_share != '1) cfg.k_share = 8'(o_k_share);
        if (o_w_hi    != '1) cfg.w_hi    = 8'(o_w_hi);
        if (o_w_len   != '1) cfg.w_len   = 8'(o_w_len);
        if (o_r_len   != '1) cfg.r_len   = 8'(o_r_len);
        if (o_r_burst != '1) cfg.r_burst = 5'(o_r_burst);
        if (o_ref_max != '1) cfg.ref_max = 6'(o_ref_max);
        if (o_t_refi  != '1) cfg.t_refi  = 9'(o_t_refi);
        if (o_idle    != '1) cfg.idle    = 8'(o_idle);
        if (o_w_ilv   != '1) cfg.w_ilv   = 1'(o_w_ilv);
    end

    localparam int PH = 4;
    logic [2:0]                     ph_nck, n_ck;
    logic                           ph_col_v, ph_col_wr, ph_col_ap, ph_row_v, ph_row_lane, ph_wd_v, ph_rd_v;
    logic [1:0]                     ph_col_p, ph_col_m;
    logic [PB_W-1:0]                ph_col_pb, ph_row_pb;
    logic [COL_W-1:0]               ph_col_col;
    row_op_e                        ph_row_op;
    logic [ROW_W-1:0]               ph_row_row;
    logic [2*DW-1:0]                ph_wd, ph_rd;
    row_cmd_t [N_PC-1:0][PH-1:0]    row;
    col_cmd_t [N_PC-1:0][PH-1:0]    col;
    logic [N_PC-1:0][PH-1:0]        wd_valid, rd_valid;
    logic [N_PC-1:0][PH-1:0][255:0] wd_data, rd_data;
    logic [N_PC-1:0][31:0]          viol, rules;
    stat_t [N_PC-1:0]               devs;

    // The registers hold anything until the first reset (+verilator+rand+reset): the rules inside the RTL count from there on.
    initial if (rst_n) $assertoff;
    always @(negedge rst_n) $asserton;
    hbm_ctrl_ram #(.N_PC(N_PC), .A_W(A_W), .N_SID(HBM4_SID), .WB_LG(WB_LG)) u_dut (.*);
    hbm4_phy #(.N_PC(N_PC), .RATE(RATE), .PRESET(PRESET), .PH(PH)) u_phy (.*, .n_err(n_pin));
    for (genvar i = 0; i < N_PC; i++) begin : g_pc
        hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(PH), .ID(i)) u_pc (
            .clk, .rst_n, .n_ck, .row(row[i]), .col(col[i]), .wd_valid(wd_valid[i]), .wd_data(wd_data[i]), .rd_valid(rd_valid[i]), .rd_data(rd_data[i]),
            .n_viol(viol[i]), .first_rules(rules[i]), .first_ck(), .stat(devs[i]), .trace_on);
    end
    assign dev         = devs[0];
    assign first_rules = rules[0];
    always_comb begin
        n_viol = '0;
        for (int i = 0; i < N_PC; i++) n_viol += viol[i];
    end

    // ------------------------------------------------------------------ data
    function automatic logic [DW-1:0] pat(input int a, input int v);
        logic [31:0] x;
        x = a * 32'h9E3779B1 ^ v * 32'h85EBCA6B;
        x = (x ^ (x >> 16)) * 32'h45D9F3B;
        for (int i = 0; i < 8 * N_PC; i++) pat[32*i +: 32] = i == 0 ? a : i == 1 ? v : (x ^ (x >> 11)) + i * 32'h6C078965;
    endfunction
    function automatic logic [DW-1:0] blank(input int a);
        for (int i = 0; i < N_PC; i++) blank[256*i +: 256] = init_cell(i, word_key(a, HBM4_SID));
    endfunction

    int     ver [int];                              // serial number of the last accepted write per address
    int     wseq;
    longint now;
    typedef struct { int a; int v; longint t; longint o; } rx_t;    // word, version, cycle taken, first cycle at the port
    rx_t    rx [$];
    bit     k_busy [32];
    int     k_a [32], k_v [32][16];
    logic [15:0] k_left [32];                       // words that are still due
    longint k_t [32];
    int     k_out;
    bit     k_mid;                                  // inside an answer, of tag k_cur
    int     k_cur;
    int     r_off;                                  // cycles that the read at port R has been there

    // ------------------------------------------------------------------ generators
    typedef struct { int a; int left; int stop; int tok; int want; } gen_t;
    gen_t   gw, gr, gk;
    int     wp, rp;                                 // words of the ring written and read so far
    logic [21:0] prof [4096], line;                 // {W, R} words per 1024 cycles
    int     prof_t;
    string  pfile;
    initial if ($value$plusargs("profile=%s", pfile)) $readmemh(pfile, prof);

    function automatic bit rnd(input int n);        // true once in n
        return $urandom_range(n - 1) == 0;
    endfunction

    // words that may be asked for; a full rate does not collect a backlog
    function automatic void demand(ref gen_t g, input int rate);
        g.tok = g.tok + rate;
        if (g.tok >= 1024) begin
            g.tok = g.tok - 1024;
            if (rate < 1024 || g.want < 2) g.want = g.want + 1;
        end
        if (g.stop != 0) g.stop = g.stop - 1;
        else if (pause != 0 && $urandom_range(255) < int'(pause)) g.stop = $urandom_range(rnd(8) ? 200 : 12);
    endfunction

    function automatic int free_tag();
        int t;
        t = k_low ? 0 : $urandom_range(31);
        while (k_busy[t]) t = (t + 1) % 32;
        return t;
    endfunction

    // next address of a short random run
    function automatic int run(ref gen_t g, input int base, input int other);
        if (g.left == 0 || g.a + 1 >= base + int'(size)) begin
            g.a    = rnd(3) && other >= base && other < base + int'(size) ? other : base + $urandom_range(int'(size) - 1);
            g.left = rnd(3) ? 1 : rnd(4) ? $urandom_range(200, 65) : $urandom_range(20, 1);
        end else g.a = g.a + 1;
        g.left = g.left - 1;
        return g.a;
    endfunction

    function automatic void bad(input string what, input int a);
        if (n_bad < 5) $fdisplay(32'h8000_0002, "tb_hbm: %s, word %0d, cycle %0d", what, a, now);
        n_bad = n_bad + 1;
    endfunction

    // the words that a request asks for
    function automatic logic [15:0] draw(input logic [3:0] kind);
        int a, b;
        logic [3:0] k;
        k = kind == 4'd9 ? 4'($urandom_range(8)) : kind;
        a = $urandom_range(15);
        case (k)
            4'd0:    return '1;
            4'd1:    return k_mask;
            4'd2:    return 16'd1 << a;
            4'd3: begin
                b = $urandom_range(7, 1);
                return 16'd1 << a | 16'd1 << (a + 2 * b) % 16;
            end
            4'd4: begin
                b = $urandom_range(7);
                return 16'd1 << a | 16'd1 << (2 * b + 1 - a % 2);
            end
            4'd5:    return 16'd3 << (a / 2 * 2);
            4'd6: begin                             // the number of words equally likely, so whole and nearly whole blocks come, too
                logic [15:0] m;
                m = '0;
                b = $urandom_range(16, 1);
                while ($countones(m) < b) m[$urandom_range(15)] = 1'b1;
                return m;
            end
            4'd7: begin
                b = $urandom_range(13);
                return 16'd1 << b / 8 | 16'd4 << b;
            end
            default: begin
                b = $urandom_range(13);
                return 16'd1 << b % 2 | 16'd4 << b;
            end
        endcase
    endfunction

    int             kl_a [$];                       // the list: blocks and words
    logic [15:0]    kl_m [$];
    string          lfile;
    initial if ($value$plusargs("klist=%s", lfile)) begin
        int fd, a, m;
        fd = $fopen(lfile, "r");
        if (fd == 0) $fatal(1, "no list %s", lfile);
        while ($fscanf(fd, "%h %h", m, a) == 2) begin
            kl_a.push_back(a);
            kl_m.push_back(16'(m));
        end
        $fclose(fd);
    end

    assign idle = rx.size() == 0 && k_out == 0 && !hw_valid && !hr_valid && !kr_valid && !s_v;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ver.delete(); rx.delete();
            wseq = 0; now = 0; k_out = 0; wp = 0; rp = 0; prof_t = 0;
            gw = '{0, 0, 0, 0, 0}; gr = '{0, 0, 0, 0, 0}; gk = '{0, 0, 0, 0, 0};
            for (int i = 0; i < 32; i++) begin k_busy[i] = 1'b0; k_left[i] = '0; end
            k_mid = 1'b0; k_cur = 0; r_off = 0; k_at = 0; k_left_n = kl_a.size();
            {n_w, n_r, n_d, n_kq, n_kd, n_kf, n_bad, r_lat, k_lat, n_ahead} = '0;
            {r_lat_max, k_lat_max, w_late, r_late, w_late_max, r_late_max, r_wait_max, r_all_max} = '0;
            r_hist = '0;
            {g_hw_valid, g_hr_valid, g_kr_valid, s_v} <= '0;
        end else begin
            now = now + 1;
            if (clear) begin
                {r_lat_max, k_lat_max, w_late_max, r_late_max, r_wait_max, r_all_max} = '0;
                r_hist = '0;
            end
            // ---- what was accepted; writes count first
            if (hw_valid && hw_ready) begin
                n_w = n_w + 1;
                if (!ext) ver[int'(hw_addr)] = int'(hw_data[63:32]);
            end
            if (hr_valid && hr_ready) begin
                rx_t x;
                n_r = n_r + 1;
                x.a = int'(hr_addr);
                x.v = ver.exists(x.a) != 0 ? ver[x.a] : 0;
                x.t = now;
                x.o = now - longint'(r_off);
                rx.push_back(x);
                if (32'(r_off) > r_wait_max) r_wait_max = 32'(r_off);
            end
            r_off = hr_valid && !hr_ready ? r_off + 1 : 0;
            // ---- what came back
            if (hd_valid) begin
                n_d = n_d + 1;
                if (rx.size() == 0) bad("data without a request", 0);
                else begin
                    rx_t x;
                    int  l;
                    x = rx.pop_front();
                    if (!ext && hd_data != (x.v == 0 ? blank(x.a) : pat(x.a, x.v))) bad("port R: wrong data", x.a);
                    l     = int'(now - x.t);
                    r_lat = r_lat + 64'(l);
                    if (32'(l) > r_lat_max) r_lat_max = 32'(l);
                    l     = int'(now - x.o);
                    if (32'(l) > r_all_max) r_all_max = 32'(l);
                    l     = l / 64 > 63 ? 63 : l / 64;
                    r_hist[l] = r_hist[l] + 1;
                end
            end
            if (kd_valid) begin
                int t, a, v, w;
                t    = int'(kd_tag);
                n_kd = n_kd + 1;
                if (!k_busy[t]) bad("port K: unknown tag", t);
                else begin
                    w = 0;
                    while (!k_left[t][w]) w = w + 1;            // the word that is due next, from the request alone
                    a = k_a[t] + w;
                    if (int'(kd_word) != w) bad("port K: place of the word", a);
                    if (k_mid && t != k_cur) bad("port K: two requests mixed", a);
                    if (!ext) begin
                        v = int'(kd_data[63:32]);
                        if (k_v[t][w] == 0 && kd_data == blank(a)) v = 0;
                        else if (kd_data != pat(a, v) || v < k_v[t][w] || ver.exists(a) == 0 || v > ver[a]) bad("port K: wrong data", a);
                    end
                    k_left[t][w] = 1'b0;
                    if (kd_last != (k_left[t] == '0)) bad("port K: end of request", a);
                    k_mid = k_left[t] != '0;
                    k_cur = t;
                    if (k_left[t] == '0) begin
                        int l;
                        k_busy[t] = 1'b0;
                        k_out     = k_out - 1;
                        n_kf      = n_kf + 1;
                        l         = int'(now - k_t[t]);
                        k_lat     = k_lat + 64'(l);
                        if (32'(l) > k_lat_max) k_lat_max = 32'(l);
                    end
                end
            end
            // ---- a tag is free again in the cycle of its last word
            if (kr_valid && kr_ready) begin
                int t;
                t = int'(kr_tag);
                n_kq = n_kq + 1;
                if (k_busy[t]) bad("tag used twice", t);
                k_busy[t] = 1'b1;
                if (kr_mask == '0) bad("request without a word", t);
                k_a[t]    = int'({kr_addr, 4'd0});
                k_left[t] = kr_mask;
                k_t[t]    = now;
                k_out     = k_out + 1;
                for (int i = 0; i < 16; i++) k_v[t][i] = ver.exists(k_a[t] + i) != 0 ? ver[k_a[t] + i] : 0;
                if (hw_valid && !hw_ready && !ext && int'(hw_addr) / 16 == int'(kr_addr))       // a write that is offered counts, although it still waits at the port
                begin
                    k_v[t][hw_addr[3:0]] = int'(hw_data[63:32]);
                    n_ahead = n_ahead + 1;
                end
            end
            // ---- new requests
            if (place) begin wp = int'(behind); rp = 0; end
            if (prof_on) prof_t = prof_t + 1; else prof_t = 0;
            line = prof_t / 1000 < int'(prof_n) ? prof[12'(int'(prof_at) + prof_t / 1000)] : '0;
            demand(gw, prof_on ? int'(line[21:11]) : on[0] ? int'(w_rate) : 0);
            demand(gr, prof_on ? int'(line[10:0])  : on[1] ? int'(r_rate) : 0);
            demand(gk, on[2] ? int'(k_rate) : 0);
            if (!on[0] && !prof_on) gw.want = 0;
            if (!on[1] && !prof_on) gr.want = 0;
            if (!on[2])             gk.want = 0;
            if (!g_hw_valid || hw_ready) begin
                g_hw_valid <= 1'b0;
                if (gw.want != 0 && gw.stop == 0 && !ext && (mode != 2'd1 || wp - rp < int'(size) - 1024)) begin
                    int a;
                    a          = mode == 2'd2 ? run(gw, int'(w_base), gr.a) : int'(w_base) + wp % int'(size);
                    wp         = wp + 1;
                    wseq       = wseq + 1;
                    gw.want    = gw.want - 1;
                    g_hw_valid <= 1'b1;
                    g_hw_addr  <= A_W'(a);
                    g_hw_data  <= pat(a, wseq);
                end
            end
            if (!g_hr_valid || hr_ready) begin
                g_hr_valid <= 1'b0;
                if (gr.want != 0 && gr.stop == 0 && !ext && rx.size() < int'(r_max) && (mode != 2'd1 || rp < wp - 1)) begin
                    int a;
                    a          = mode == 2'd2 ? run(gr, int'(w_base), gw.a) : mode == 2'd3 ? run(gr, int'(r_base), -1) : mode == 2'd1 ? int'(w_base) + rp % int'(size) : int'(r_base) + rp % int'(size);
                    rp         = rp + 1;
                    gr.want    = gr.want - 1;
                    g_hr_valid <= 1'b1;
                    g_hr_addr  <= A_W'(a);
                end
            end
            if (s_go && !g_kr_valid && kr_ready) s_v <= 1'b0;     // taken with the tag that came free
            else if (!g_kr_valid || kr_ready) begin
                g_kr_valid <= 1'b0;
                if (s_v && k_out < int'(k_max)) begin
                    g_kr_valid <= 1'b1;
                    g_kr_tag   <= 5'(free_tag());
                    s_v        <= 1'b0;
                end else if (!s_v && gk.want >= (k_rate < 1024 && k_kind == 0 ? 16 : 1) && gk.stop == 0 && !ext && (k_out < int'(k_max) || k_swift) && (!k_list || int'(k_at) < kl_a.size())) begin
                    int t;
                    logic [15:0] m;
                    t = k_out < int'(k_max) ? free_tag() : 0;
                    if (k_list) begin
                        gk.a = kl_a[k_at];
                        m    = kl_m[k_at];
                        k_at = k_at + 1;
                    end else begin
                        gk.a = k_seq ? (gk.a + 1) % int'(k_size) : $urandom_range(int'(k_size) - 1);
                        m    = draw(k_kind);
                    end
                    gk.want    = gk.want - (k_rate < 1024 ? $countones(m) : 1);
                    g_kr_valid <= k_out < int'(k_max);
                    s_v        <= k_out >= int'(k_max);         // waits for the tag of the next answer that ends
                    g_kr_addr  <= (A_W-4)'(k_list ? gk.a : int'(k_base) + gk.a);
                    g_kr_tag   <= 5'(t);
                    g_kr_mask  <= m;
                end
            end
            k_left_n = kl_a.size() - int'(k_at);
            w_late = 32'(gw.want);
            r_late = 32'(gr.want);
            if (w_late > w_late_max) w_late_max = w_late;
            if (r_late > r_late_max) r_late_max = r_late;
        end

    // ------------------------------------------------------------------ the controller of before, on the same requests
`ifdef TWIN
    logic                           o_hw_ready, o_hr_ready, o_kr_ready, o_hd_valid, o_kd_valid, o_kd_last;
    logic                           o_col_v, o_col_wr, o_col_ap, o_row_v, o_row_lane, o_wd_v, o_rd_v;
    logic [DW-1:0]                  o_hd_data, o_kd_data;
    logic [4:0]                     o_kd_tag;
    logic [3:0]                     o_kd_word;
    logic [2:0]                     o_nck, o_n_ck;
    logic [1:0]                     o_col_p, o_col_m;
    logic [PB_W-1:0]                o_col_pb, o_row_pb;
    logic [COL_W-1:0]               o_col_col;
    logic [ROW_W-1:0]               o_row_row;
    logic [2*DW-1:0]                o_wd, o_rd;
    old_hbm_pkg::row_op_e           o_op;
    old_hbm_pkg::hbm_stat_t         o_stat;
    row_cmd_t [N_PC-1:0][PH-1:0]    o_row;
    col_cmd_t [N_PC-1:0][PH-1:0]    o_col;
    logic [N_PC-1:0][PH-1:0]        o_wd_valid, o_rd_valid;
    logic [N_PC-1:0][PH-1:0][255:0] o_wd_data, o_rd_data;
    logic [31:0]                    o_pin;
    logic                           t_off, t_go;        // a request for single words has been seen; both controllers work on the same
    assign t_go = !t_off && !(kr_valid && kr_mask != '1);
    logic                           odd;                // test of this comparison (+twin_odd): with one read more per phase the old one has to differ
    hbm_cfg_t                       cfg_old;
    initial odd = $test$plusargs("twin_odd") != 0;
    always_comb begin
        cfg_old       = cfg;
        cfg_old.r_len = cfg.r_len + 8'(odd);
    end
    old_hbm_ctrl_ram #(.N_PC(N_PC), .A_W(A_W), .N_SID(HBM4_SID), .WB_LG(WB_LG)) u_old (
        .clk, .rst_n, .cfg(old_cfg::to_old(cfg_old)), .hw_valid(hw_valid && t_go), .hw_ready(o_hw_ready), .hw_addr, .hw_data,
        .hr_valid(hr_valid && t_go), .hr_ready(o_hr_ready), .hr_addr, .hd_valid(o_hd_valid), .hd_data(o_hd_data), .kr_valid(kr_valid && t_go), .kr_ready(o_kr_ready), .kr_addr, .kr_tag, .kd_valid(o_kd_valid), .kd_last(o_kd_last),
        .kd_tag(o_kd_tag), .kd_data(o_kd_data), .ph_nck(o_nck), .ph_col_v(o_col_v), .ph_col_p(o_col_p), .ph_col_wr(o_col_wr), .ph_col_ap(o_col_ap),
        .ph_col_pb(o_col_pb), .ph_col_col(o_col_col), .ph_col_m(o_col_m), .ph_row_v(o_row_v), .ph_row_op(o_op), .ph_row_lane(o_row_lane),
        .ph_row_pb(o_row_pb), .ph_row_row(o_row_row), .ph_wd_v(o_wd_v), .ph_wd(o_wd), .ph_rd_v(o_rd_v), .ph_rd(o_rd), .stat(o_stat));
    hbm4_phy #(.N_PC(N_PC), .RATE(RATE), .PRESET(PRESET), .PH(PH)) u_old_phy (
        .clk, .rst_n, .ph_nck(o_nck), .ph_col_v(o_col_v), .ph_col_p(o_col_p), .ph_col_wr(o_col_wr), .ph_col_ap(o_col_ap), .ph_col_pb(o_col_pb),
        .ph_col_col(o_col_col), .ph_col_m(o_col_m), .ph_row_v(o_row_v), .ph_row_op(row_op_e'(o_op)), .ph_row_lane(o_row_lane), .ph_row_pb(o_row_pb),
        .ph_row_row(o_row_row), .ph_wd_v(o_wd_v), .ph_wd(o_wd), .ph_rd_v(o_rd_v), .ph_rd(o_rd), .n_ck(o_n_ck), .row(o_row), .col(o_col),
        .wd_valid(o_wd_valid), .wd_data(o_wd_data), .rd_valid(o_rd_valid), .rd_data(o_rd_data), .n_err(o_pin));
    for (genvar i = 0; i < N_PC; i++) begin : g_old
        hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(PH), .ID(i), .LOG(1'b0)) u_pc (
            .clk, .rst_n, .n_ck(o_n_ck), .row(o_row[i]), .col(o_col[i]), .wd_valid(o_wd_valid[i]), .wd_data(o_wd_data[i]), .rd_valid(o_rd_valid[i]),
            .rd_data(o_rd_data[i]), .n_viol(), .first_rules(), .first_ck(), .stat(), .trace_on(1'b0));
    end
    logic [9:0] same;                               // one bit per group of outputs
    always_comb begin
        same[0] = {hw_ready, hr_ready, kr_ready} == {o_hw_ready, o_hr_ready, o_kr_ready};
        same[1] = {hd_valid, kd_valid} == {o_hd_valid, o_kd_valid};
        same[2] = !hd_valid || hd_data == o_hd_data;
        same[3] = !kd_valid || {kd_last, kd_tag, kd_data} == {o_kd_last, o_kd_tag, o_kd_data};
        same[4] = !kd_valid || kd_word == o_kd_word;
        same[5] = {ph_col_v, ph_row_v, ph_wd_v} == {o_col_v, o_row_v, o_wd_v};
        same[6] = !ph_col_v || {ph_col_p, ph_col_wr, ph_col_ap, ph_col_pb, ph_col_col, ph_col_m} == {o_col_p, o_col_wr, o_col_ap, o_col_pb, o_col_col, o_col_m};
        same[7] = !ph_row_v || ({2'(ph_row_op), ph_row_lane, ph_row_pb} == {2'(o_op), o_row_lane, o_row_pb} && (ph_row_op != ROW_ACT || ph_row_row == o_row_row));
        same[8] = !ph_wd_v || ph_wd == o_wd;
        same[9] = stat == old_cfg::to_new(o_stat);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {n_diff, n_cmp} = '0;
            o_kd_word <= '0;
            t_off     <= 1'b0;
        end else begin
            if (o_kd_valid) o_kd_word <= o_kd_word + 1'b1;
            if (!t_go) t_off <= 1'b1;
            else       n_cmp = n_cmp + 1;
            if (t_go && same != '1) begin
                if (n_diff < 5) $fdisplay(32'h8000_0002, "tb_hbm: old and new differ in cycle %0d, groups %b (ready, valid, hd, kd, word, commands, col, row, wd, stat from the right)", now, ~same);
                n_diff = n_diff + 1;
            end
        end
`else
    assign {n_diff, n_cmp} = '0;
`endif
endmodule
`default_nettype wire
