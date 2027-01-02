// Bench of the shell: xs_copy_top against a model of the board's memory that stalls at random on all five channels, answers with errors or
// not at all on demand, checks the AXI rules in every cycle, and keeps its own idea of what the memory must hold.
//
// The physical memory of the model is a handful of chunks at addresses that the test chooses (`sl_base`); an access to any other address is
// a violation. `tab` is the test's copy of the chunk table. The expected contents (`gold`) are made from `tab`, source, destination and length
// by a byte loop that shares no line with the circuit, and after every run the WHOLE memory is compared, so a stray write cannot hide.
module tb_shell #(
    parameter int CHUNK_LG = 13,
    parameter int SLOTS    = 16,
    parameter int PA_W     = 40
) (input logic clk);
    localparam int CB = 1 << (CHUNK_LG - 4);                    // beats per chunk
    localparam int NB = SLOTS * CB;
    localparam int QN = 64;
    localparam logic [127:0] POISON = 128'hBADBADBADBADBADBADBADBADBADBADBA;       // what comes with an error answer

    // ------------------------------------------------------------ set by the test
    logic        rst_n = 1;
    int unsigned seed = 1;                                      // of the stalls
    int          p_ar = 0, p_r = 0, p_aw = 0, p_w = 0, p_b = 0; // 0 .. 255: how often a channel stalls
    int          lat = 0;                                       // cycles from a request to its first answer, at least
    bit          aw_waits = 0;                                  // takes an address only after the last data of its burst was offered
    int          err_r = -1, err_b = -1, hold_r = -1, hold_b = -1, last_r = -1, extra_b = -1;   // number of the beat or burst that goes wrong; -1 none
    bit          let_go = 0;                                    // gives the answers that were held back
    logic [PA_W-CHUNK_LG-1:0] sl_base [SLOTS];
    int          tab [256];                                     // slot of an entry, -1 none
    // register access
    bit          rq = 0, rq_wr = 0, rq_sel = 0;                 // a change of `rq` starts one
    logic [15:0] rq_a = 0;
    logic [31:0] rq_d = 0;
    logic [3:0]  rq_s = 15;
    int          p_reg = 0;
    // ------------------------------------------------------------ read by the test
    bit          ack = 0;                                       // follows `rq`
    logic [31:0] ack_d = 0;
    int          viol = 0, viol_first = 0;
    int          c_ar = 0, c_r = 0, c_aw = 0, c_w = 0, c_b = 0, wbytes = 0;
    int          to4k = 0, high = 0;                            // bursts that end at a border of 4 KiB; bursts above 2 GiB
    wire         busy  = dut.u_copy.busy;
    wire         quiet = dut.quiet;
    int          c_busy = 0;                                    // cycles with a run under way
    always_ff @(posedge clk) c_busy <= c_busy + int'(busy);

    logic [127:0] mem [NB], gold [NB];

    task automatic bad(input int code);
        if (viol == 0) viol_first = code;
        viol++;
    endtask
    int unsigned rs = 1;
    function automatic bit dice(input int p);                   // 1 with probability p / 256
        rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5;
        return int'(rs[15:8]) < p;
    endfunction

    // ------------------------------------------------------------ the circuit
    logic        s_awvalid = 0, s_wvalid = 0, s_arvalid = 0, s_bready = 0, s_rready = 0;
    logic        awr [2], wr [2], arr [2], bv [2], rv [2];
    logic [31:0] rd [2];
    logic [1:0]  br [2], rr [2];
    logic                arvalid, arready = 0, rvalid = 0, rready, rlast = 0, awvalid, awready = 0, wvalid, wready = 0, wlast, bvalid = 0, bready;
    logic [PA_W-1:0]     araddr, awaddr;
    logic [7:0]          arlen, awlen;
    logic [2:0]          arsize, awsize, arprot, awprot;
    logic [1:0]          arburst, awburst, rresp = 0, bresp = 0;
    logic                arlock, awlock;
    logic [3:0]          arcache, awcache, arqos, awqos;
    logic [127:0]        rdata = 0, wdata;
    logic [15:0]         wstrb;

    xs_copy_top #(.CHUNK_LG(CHUNK_LG), .PA_W(PA_W)) dut (
        .clk, .rst_n,
        .s_axi_awvalid(s_awvalid && !rq_sel), .s_axi_awready(awr[0]), .s_axi_awaddr(rq_a), .s_axi_awprot(3'd0),
        .s_axi_wvalid(s_wvalid && !rq_sel), .s_axi_wready(wr[0]), .s_axi_wdata(rq_d), .s_axi_wstrb(rq_s),
        .s_axi_bvalid(bv[0]), .s_axi_bready(s_bready && !rq_sel), .s_axi_bresp(br[0]),
        .s_axi_arvalid(s_arvalid && !rq_sel), .s_axi_arready(arr[0]), .s_axi_araddr(rq_a), .s_axi_arprot(3'd0),
        .s_axi_rvalid(rv[0]), .s_axi_rready(s_rready && !rq_sel), .s_axi_rdata(rd[0]), .s_axi_rresp(rr[0]),
        .m_axi_awvalid(awvalid), .m_axi_awready(awready), .m_axi_awaddr(awaddr), .m_axi_awlen(awlen), .m_axi_awsize(awsize), .m_axi_awburst(awburst),
        .m_axi_awlock(awlock), .m_axi_awcache(awcache), .m_axi_awprot(awprot), .m_axi_awqos(awqos),
        .m_axi_wvalid(wvalid), .m_axi_wready(wready), .m_axi_wdata(wdata), .m_axi_wstrb(wstrb), .m_axi_wlast(wlast),
        .m_axi_bvalid(bvalid), .m_axi_bready(bready), .m_axi_bresp(bresp),
        .m_axi_arvalid(arvalid), .m_axi_arready(arready), .m_axi_araddr(araddr), .m_axi_arlen(arlen), .m_axi_arsize(arsize), .m_axi_arburst(arburst),
        .m_axi_arlock(arlock), .m_axi_arcache(arcache), .m_axi_arprot(arprot), .m_axi_arqos(arqos),
        .m_axi_rvalid(rvalid), .m_axi_rready(rready), .m_axi_rdata(rdata), .m_axi_rresp(rresp), .m_axi_rlast(rlast));

    // A second xs_axil in front of 16 words that take `slow` cycles to answer: its limit is 32 cycles.
    int          slow = 0, slow_cnt = 0, n_late = 0;
    logic        xv, xr, xw, xlate;
    logic [23:0] xa;
    logic [31:0] xd, xq, words [16];
    logic [3:0]  xs;
    xs_axil #(.ADDR_W(16), .LIMIT(32)) alone (
        .clk, .rst_n, .s_awvalid(s_awvalid && rq_sel), .s_awready(awr[1]), .s_awaddr(rq_a), .s_wvalid(s_wvalid && rq_sel), .s_wready(wr[1]), .s_wdata(rq_d),
        .s_wstrb(rq_s), .s_bvalid(bv[1]), .s_bready(s_bready && rq_sel), .s_bresp(br[1]), .s_arvalid(s_arvalid && rq_sel), .s_arready(arr[1]), .s_araddr(rq_a),
        .s_rvalid(rv[1]), .s_rready(s_rready && rq_sel), .s_rdata(rd[1]), .s_rresp(rr[1]),
        .reg_valid(xv), .reg_ready(xr), .reg_write(xw), .reg_addr(xa), .reg_wdata(xd), .reg_strb(xs), .reg_rdata(xq), .late(xlate));
    assign xr = xv && slow_cnt >= slow;
    assign xq = xr && !xw ? words[xa[5:2]] : 32'hX;
    always_ff @(posedge clk) begin
        slow_cnt <= xv && !xr ? slow_cnt + 1 : 0;
        n_late   <= n_late + int'(xlate);
        if (xv && xr && xw) for (int i = 0; i < 4; i++) if (xs[i]) words[xa[5:2]][8*i +: 8] <= xd[8*i +: 8];
    end
    logic        xv_q = 0, xr_q = 0;
    logic [60:0] xp_q = 0;
    always_ff @(posedge clk) begin
        if (rst_n && xv_q && !xr_q && (!xv || {xw, xa, xd, xs} != xp_q)) bad(40);
        if (rst_n && xv && (xa[1:0] != 0 || xa[23:16] != 0 || (!xw && xs != 0))) bad(41);
        xv_q <= xv && rst_n; xr_q <= xr; xp_q <= {xw, xa, xd, xs};
    end

    // ------------------------------------------------------------ register access: address and data in either order
    wire bvx = bv[rq_sel], rvx = rv[rq_sel];
    bit  aw_todo = 0, w_todo = 0, ar_todo = 0;
    always_ff @(posedge clk) begin
        if (rq != ack && !aw_todo && !w_todo && !ar_todo && !s_awvalid && !s_wvalid && !s_arvalid && !s_bready && !s_rready) begin
            if (rq_wr) begin aw_todo = 1; w_todo = 1; s_bready <= 1; end
            else       begin ar_todo = 1; s_rready <= 1; end
        end
        if (s_awvalid && awr[rq_sel]) s_awvalid <= 0;
        if (s_wvalid  && wr[rq_sel])  s_wvalid  <= 0;
        if (s_arvalid && arr[rq_sel]) s_arvalid <= 0;
        if (aw_todo && !dice(p_reg)) begin s_awvalid <= 1; aw_todo = 0; end
        if (w_todo  && !dice(p_reg)) begin s_wvalid  <= 1; w_todo  = 0; end
        if (ar_todo && !dice(p_reg)) begin s_arvalid <= 1; ar_todo = 0; end
        if (bvx && s_bready) begin s_bready <= 0; ack <= rq; if (br[rq_sel] != 0) bad(42); end
        if (rvx && s_rready) begin s_rready <= 0; ack <= rq; ack_d <= rd[rq_sel]; if (rr[rq_sel] != 0) bad(42); end
    end

    // ------------------------------------------------------------ AXI rules, every cycle
    logic ar_q = 0, aw_q = 0, w_q = 0, rst_q = 0;
    logic [PA_W+7:0] arp, awp;
    logic [144:0]    wp;
    task automatic addr_rules(input logic [PA_W-1:0] a, input logic [7:0] l, input logic [2:0] sz, input logic [1:0] bu);
        if (l > 15)                                                         bad(10);
        if (sz != 4 || bu != 1)                                             bad(11);
        if (a[3:0] != 0)                                                    bad(12);
        if (int'(a[11:4]) + int'(l) > 255)                                  bad(13);        // 4 KiB
        if (int'(a[7:4]) + int'(l) > 15)                                    bad(14);        // our own rule: 256 bytes
        if (find(a) < 0)                                                    bad(15);        // no memory of ours
    endtask
    function automatic int find(input logic [PA_W-1:0] a);                                  // index of the beat in `mem`, -1 none
        for (int s = 0; s < SLOTS; s++) if (sl_base[s] == a[PA_W-1:CHUNK_LG]) return s * CB + int'(a[CHUNK_LG-1:4]);
        return -1;
    endfunction
    always_ff @(posedge clk) begin
        rst_q <= rst_n;
        ar_q  <= arvalid && !arready && rst_n;  arp <= {araddr, arlen};
        aw_q  <= awvalid && !awready && rst_n;  awp <= {awaddr, awlen};
        w_q   <= wvalid  && !wready  && rst_n;  wp  <= {wlast, wstrb, wdata};
        if (!rst_q && !rst_n && (arvalid || awvalid || wvalid || bv[0] || rv[0])) bad(1);
        if (rst_n && rst_q) begin
            if (ar_q && (!arvalid || {araddr, arlen} != arp))       bad(2);
            if (aw_q && (!awvalid || {awaddr, awlen} != awp))       bad(3);
            if (w_q  && (!wvalid  || {wlast, wstrb, wdata} != wp))  bad(4);
            if (quiet && (arvalid || awvalid || wvalid || rvalid || (bvalid && !odd) || r_n != 0 || a_n != 0 || w_n != 0 || b_n != 0)) bad(5);
            if (dut.u_copy.q_valid && dut.u_copy.q_data == POISON) bad(30);                 // the stream never hands over a beat that came with an error
            if (rvalid && !rready) bad(6);                                                  // the promise of xs_rd: the port is never held up
            if (bvalid && !bready) bad(7);
            if (arvalid && {arlock, arcache, arprot, arqos} != {1'b0, 4'b0011, 3'b000, 4'd0}) bad(8);
            if (awvalid && {awlock, awcache, awprot, awqos} != {1'b0, 4'b0011, 3'b000, 4'd0}) bad(9);
        end
    end

    // ------------------------------------------------------------ memory, reads
    typedef struct {int at; int n; int t; bit hold;} burst_t;
    burst_t rqq [QN], aqq [QN], bqq [QN];
    int r_h = 0, r_n = 0, r_k = 0, a_h = 0, a_n = 0, b_h = 0, b_n = 0, now = 0;
    always @(posedge clk) begin
        automatic int f;
        now++;
        if (!rst_n) begin
            r_n = 0; r_k = 0; r_h = 0;
            arready <= 0; rvalid <= 0;
        end else begin
            if (arvalid && arready) begin
                addr_rules(araddr, arlen, arsize, arburst);
                if (r_n >= QN) bad(20);
                rqq[(r_h + r_n) % QN] = '{find(araddr), int'(arlen) + 1, now + lat, c_ar == hold_r};
                r_n++; c_ar++;
                if (araddr[PA_W-1:31] != 0) high++;
                if (int'(araddr[11:4]) + int'(arlen) == 255) to4k++;
            end
            arready <= !dice(p_ar);
            if (rvalid && rready) begin
                rvalid <= 0;
                r_k++; c_r++;
                if (r_k == rqq[r_h].n) begin r_h = (r_h + 1) % QN; r_n--; r_k = 0; end
            end
            if ((!rvalid || rready) && r_n > 0 && now >= rqq[r_h].t && !(rqq[r_h].hold && !let_go) && !dice(p_r)) begin
                f = rqq[r_h].at < 0 ? -1 : rqq[r_h].at + r_k;
                rvalid <= 1;
                rdata  <= f < 0 ? '0 : c_r == err_r ? POISON : mem[f];
                rresp  <= c_r == err_r ? 2'd2 : 2'd0;
                rlast  <= (r_k == rqq[r_h].n - 1) ^ (c_r == last_r);
            end
        end
    end

    // ------------------------------------------------------------ memory, writes: addresses and data may come in either order
    logic [144:0] wq [1024];
    logic odd = 0;                                                      // the confirmation that nobody waits for is on the bus
    int w_h = 0, w_n = 0, w_lasts = 0, w_k = 0;
    always @(posedge clk) begin
        automatic logic [144:0] b;
        if (!rst_n) begin
            awready <= 0; wready <= 0; bvalid <= 0; w_h = 0; w_n = 0; w_lasts = 0; w_k = 0; a_h = 0; a_n = 0; b_h = 0; b_n = 0;
        end else begin
            if (bvalid && bready) begin bvalid <= 0; c_b++; odd <= 0; end
            if (awvalid && awready) begin
                addr_rules(awaddr, awlen, awsize, awburst);
                aqq[(a_h + a_n) % QN] = '{find(awaddr), int'(awlen) + 1, 0, 0};
                a_n++; c_aw++;
                if (awaddr[PA_W-1:31] != 0) high++;
            end
            if (wvalid && wready) begin
                wq[(w_h + w_n) % 1024] = {wlast, wstrb, wdata};
                w_n++; c_w++; w_lasts += int'(wlast);
            end
            while (a_n > 0 && w_n > 0) begin                            // one beat finds its address
                b = wq[w_h];
                w_h = (w_h + 1) % 1024; w_n--;
                if (b[144] != (w_k == aqq[a_h].n - 1)) bad(21);         // WLAST
                if (b[143:128] == 0) bad(22);                           // a beat that writes nothing is waste
                for (int i = 0; i < 16; i++) if (b[128+i]) begin
                    wbytes++;
                    if (aqq[a_h].at >= 0) mem[aqq[a_h].at + w_k][8*i +: 8] = b[8*i +: 8];
                end
                w_k++;
                if (w_k == aqq[a_h].n) begin
                    bqq[(b_h + b_n) % QN] = '{0, 0, now + lat, c_aw - a_n == hold_b};
                    b_n++; a_h = (a_h + 1) % QN; a_n--; w_k = 0; w_lasts--;
                end
            end
            awready <= !dice(p_aw) && (!aw_waits || w_lasts > 0);
            wready  <= !dice(p_w);
            if ((!bvalid || bready) && b_n > 0 && now >= bqq[b_h].t && !(bqq[b_h].hold && !let_go) && !dice(p_b)) begin
                bvalid <= 1;
                bresp  <= c_b + int'(bvalid) == err_b ? 2'd3 : 2'd0;
                b_h = (b_h + 1) % QN; b_n--;
            end else if (!bvalid && extra_b >= 0 && c_b == extra_b) begin
                bvalid <= 1; bresp <= 0; extra_b = -1; odd <= 1;                  // a confirmation nobody waits for
            end
        end
    end

    // ------------------------------------------------------------ expected contents
    function automatic logic [31:0] crc_byte(input logic [31:0] c, input logic [7:0] d);
        logic [31:0] x;
        x = c ^ {24'd0, d};
        for (int i = 0; i < 8; i++) x = x[0] ? (x >> 1) ^ 32'hEDB88320 : x >> 1;
        return x;
    endfunction
    function automatic logic [7:0] pattern(input int unsigned sd, input int unsigned p);
        int unsigned x;
        x = sd ^ (p / 4);
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        return x[8*(p % 4) +: 8];
    endfunction
    function automatic int place(input int unsigned off);               // byte number in `mem`
        return tab[off >> CHUNK_LG] * (1 << CHUNK_LG) + int'(off & ((1 << CHUNK_LG) - 1));
    endfunction
    bit          ck = 0, ck_ack = 0, ck_part = 0;                       // ck_part: a run that was cut off; every byte is old or new
    int          ck_mode = 0;
    int unsigned ck_src = 0, ck_dst = 0, ck_len = 0, ck_seed = 0;
    int          diffs = 0, moved = 0, ck_bad = 0, ck_first = -1;
    logic [31:0] ck_crc = 0;
    always @(posedge clk) if (ck != ck_ack) begin
        automatic logic [31:0] c = '1;
        automatic logic [7:0]  v, w;
        automatic int          s, d;
        diffs = 0; moved = 0; ck_bad = 0; ck_first = -1;
        if (ck_mode != 3) for (int unsigned p = 0; p < ck_len; p++) begin       // 3: compare only
            s = ck_mode == 1 ? 0 : place(ck_src + p);
            v = ck_mode == 1 ? pattern(ck_seed, p) : gold[s / 16][8*(s % 16) +: 8];
            c = crc_byte(c, v);
            if (ck_mode == 2) begin
                if (v != pattern(ck_seed, p)) begin ck_bad++; if (ck_first < 0) ck_first = int'(p); end
            end else begin
                d = place(ck_dst + p);
                w = mem[d / 16][8*(d % 16) +: 8];
                if (w == v) moved++;
                if (!ck_part || w == v) gold[d / 16][8*(d % 16) +: 8] = v;
            end
        end
        for (int i = 0; i < NB; i++) if (mem[i] != gold[i]) diffs++;
        ck_crc = ~c;
        ck_ack <= ck;
    end
    // fresh contents
    bit          fl = 0, fl_ack = 0;
    int unsigned fs = 1;
    always @(posedge clk) if (fl != fl_ack) begin
        fs = seed * 32'h9E3779B1 | 1;
        for (int i = 0; i < NB; i++) begin
            for (int k = 0; k < 4; k++) begin fs ^= fs << 13; fs ^= fs >> 17; fs ^= fs << 5; mem[i][32*k +: 32] = fs; end
            gold[i] = mem[i];
        end
        rs = seed | 1;
        fl_ack <= fl;
    end
    // one wrong bit in the memory, for the check mode
    bit fb = 0, fb_ack = 0;
    int unsigned fb_at = 0;
    always @(posedge clk) if (fb != fb_ack) begin
        mem[place(fb_at) / 16][8 * (place(fb_at) % 16)] ^= 1'b1;
        gold[place(fb_at) / 16][8 * (place(fb_at) % 16)] ^= 1'b1;
        fb_ack <= fb;
    end
endmodule
