// host_link: the AXI4 port of the host, 512 bits, on the second plane of the mesh (node (MY_X, MY_Y), collector 6 of the memory ports).
//
//   address   bit 39 = 0: HBM {die 38, half 37, byte 0+37}, 72 GB per half       bit 39 = 1: register {die 29, x 25+4, y 20+5, offset 0+20}, other bits 0
//   writes    beats -> check -> 64 x 512 bits -> packets HWQ: whole words of 256 bytes in four quarters, the rest one by one (single = 1)
//             Each port keeps two words for the host. B comes when every word of the burst is stored.
//   reads     cut at 4 KiB -> REQ with rkind = HRD, at most 2^RD_LG at a time, each with its own 4 KiB of the buffer -> R in the order of the requests
//   registers only writes of 32 bits: packet REG; below +0x100 of a controller: ADD, that rings a bell (soc.md, section 12)
// HBM is written and read in beats of 64 bytes (INCR, all strobes). Everything else is taken, does nothing and ends with SLVERR; a burst in which a strobe is
// missing is written up to the word of 256 bytes before that beat. A read that comes after the B of a write sees it.
//
// The link to the host is gone (`cut`, from host_node): the beats that will not come any more are made up, without strobes, so every burst ends; answers go
// nowhere. `idle` says when nothing of the old link is left. What the ports and the mesh still owe is waited for, never thrown away.
//
// Registers of this node: +0x100 kind and version, +0x104 errors, a 1 clears: 0 ACK without a write, 1 answer of a read that nobody waits for, 2 other packet;
// +0x200 state of the link as host_node says it, +0x204 a write starts the link again
`default_nettype none
module host_link import mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int MY_X    = 0,
    parameter int MY_Y    = 7,
    parameter int Y_MID   = Y_MID_DEF,          // row of the bridge
    parameter int CTL_Y   = Y_MID_DEF,          // the controller stands at (0, CTL_Y)
    parameter int TURN_N  = TURN_N_DEF,         // rows of the ports: near ones beside the middle, far ones at the edge
    parameter int TURN_S  = TURN_S_DEF,
    parameter int FAR_N   = 0,
    parameter int FAR_S   = 12,
    parameter int HALF_GB = 72,                 // HBM of a half
    parameter int RD_LG   = 2,
    parameter int WR_LG   = 3,                  // 2^WR_LG writes may wait for their B
    parameter int IDW     = 8,
    parameter int REG_SIZE = 2,                 // size of a register write: 2 as AXI says it; 6 behind the UCIe link, whose beats have neither size nor strobes
    localparam int SW     = HDR_SEC + EXTRA_W + 512
) (
    input  wire            clk,
    input  wire            rst_n,
    input  wire            die,
    input  wire            aw_valid,
    output wire            aw_ready,
    input  wire  [IDW-1:0] aw_id,
    input  wire  [47:0]    aw_addr,
    input  wire  [7:0]     aw_len,
    input  wire  [2:0]     aw_size,
    input  wire  [1:0]     aw_burst,
    input  wire            w_valid,
    output wire            w_ready,
    input  wire  [511:0]   w_data,
    input  wire  [63:0]    w_strb,
    input  wire            w_last,
    output logic           b_valid,
    input  wire            b_ready,
    output logic [IDW-1:0] b_id,
    output logic [1:0]     b_resp,
    input  wire            ar_valid,
    output wire            ar_ready,
    input  wire  [IDW-1:0] ar_id,
    input  wire  [47:0]    ar_addr,
    input  wire  [7:0]     ar_len,
    input  wire  [2:0]     ar_size,
    input  wire  [1:0]     ar_burst,
    output logic           r_valid,
    input  wire            r_ready,
    output logic [IDW-1:0] r_id,
    output wire  [511:0]   r_data,
    output logic [1:0]     r_resp,
    output logic           r_last,
    // second plane
    output logic           si_valid,
    input  wire            si_ready,
    output logic [SW-1:0]  si_d,
    input  wire            so_valid,
    input  wire  [SW-1:0]  so_d,
    output logic           so_ready,
    output wire            err,
    // host_node
    input  wire            cut,
    output wire            idle,
    input  wire  [31:0]    link,
    output logic           again
);
    localparam logic [1:0] SLVERR = 2'b10;
    localparam int NW = 1 << WR_LG, NR = 1 << RD_LG;
    localparam int DF = 6, UF = 4;              // log2: beats and units that wait
    typedef struct packed {logic [IDW-1:0] id; logic [47:0] a; logic [7:0] len; logic [2:0] size; logic [1:0] burst;} req_t;

    // ------------------------------------------------------------ addresses
    function automatic logic hbm_ok(input req_t r);
        logic [31:0] last;                      // in units of 64 bytes
        last = {1'b0, r.a[36:6]} + 32'(r.len);
        return r.a[47:39] == '0 && r.a[5:0] == '0 && r.size == 3'd6 && r.burst == 2'b01 && last[31:24] < 8'(HALF_GB);
    endfunction
    function automatic logic reg_ok(input req_t r);
        logic [3:0] x;
        logic [4:0] y;
        {x, y} = r.a[28:20];
        return r.a[47:30] == 18'h200 && r.len == '0 && r.size == 3'(REG_SIZE) && r.burst == 2'b01 &&
               (x == 4'd0 ? y == 5'(CTL_Y - 2) || y == 5'(CTL_Y) || y == 5'(CTL_Y + 2) || y == 5'(MY_Y) : x == 4'd9 ? y == 5'(Y_MID) : x < 4'd9 && y <= 5'(FAR_S));
    endfunction
    function automatic logic [3:0] port_of(input logic [24:0] b);       // block -> port of the half, soc.md 6.1
        logic [27:0] n;
        logic [3:0]  p;
        n = 28'(b);
        p = '0;
        for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ n[4*i +: 4];
        return p;
    endfunction
    function automatic logic [YM_W-1:0] row_of(input logic half, input logic away);
        return YM_W'(1) << (half ? (away ? FAR_S : TURN_S) : (away ? FAR_N : TURN_N));
    endfunction
    function automatic logic [HDR_SEC-1:0] head(input logic [3:0] kind, input logic far, input logic [XM_W-1:0] xm, input logic [YM_W-1:0] ym, input logic [24:0] a);
        head = '0;
        head[HDR_KIND_LSB +: HDR_KIND_W] = kind;
        head[HDR_FAR_LSB]                = far;
        head[HDR_XM_LSB +: XM_W]         = xm;
        head[HDR_YM_LSB +: YM_W]         = ym;
        head[HDR_ADDR_LSB +: HDR_ADDR_W] = a;
    endfunction

    // ------------------------------------------------------------ out of the network: always taken
    logic                 a_v, a_ack, a_hrd, a_read, a_write;
    logic [HDR_SEC-1:0]   a_h;
    logic [511+14:0]      a_d;                  // data and the return address of a register read
    logic [3:0]           a_k;
    logic [24:0]          a_a;
    logic [2:0]           bad, bad_new;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {a_v, so_ready} <= '0;
        else        {a_v, so_ready} <= {so_valid && so_ready, 1'b1};
    always_ff @(posedge clk) {a_h, a_d} <= {so_d[EXTRA_W+512 +: HDR_SEC], so_d[525:0]};
    assign a_k     = a_h[HDR_KIND_LSB +: HDR_KIND_W];
    assign a_a     = a_h[HDR_ADDR_LSB +: HDR_ADDR_W];
    assign a_ack   = a_v && a_k == 4'(KIND_ACK) && a_a[A_ACK_WHAT_LSB +: A_ACK_WHAT_W] == 2'd0 && a_a[A_ACK_PLACE_LSB+1 +: A_ACK_PLACE_W-1] == '0;
    assign a_hrd   = a_v && a_k == 4'(KIND_HRD);
    assign a_read  = a_v && a_k == 4'(KIND_REG) && a_a[A_REG_OP_LSB +: A_REG_OP_W] == 2'd0;
    assign a_write = a_v && a_k == 4'(KIND_REG) && a_a[A_REG_OP_LSB +: A_REG_OP_W] == 2'd1;

    // ------------------------------------------------------------ writes: address -> checked -> beats
    typedef struct packed {                     // what goes out in one piece: a word of 256 bytes, 64 bytes, or a register
        logic one, rg, other;                   // other: in the other die
        logic [4:0]  port;                      // {half, port}         register: {x 4, y 5, offset 18, strobes 4, 0} in port, word and q
        logic [24:0] word;
        logic [1:0]  q;
        logic [WR_LG-1:0] slot;
    } unit_t;
    req_t              aq, c;
    logic              aq_v, c_v, c_ok, c_rg, c_bad, c_grp, c_load, c_end, w_go, w_bad, w_whole, w_unit, w_put, w_room;
    logic [WR_LG-1:0]  sa, sh;                  // slot of the next burst, of the next B
    logic [WR_LG:0]    sn;
    logic [WR_LG-1:0]  c_s;
    logic [DF:0]       f_w, f_ok, f_r;          // beats: written, written and good, read
    logic [UF:0]       u_w, u_r;
    unit_t             c_u;
    unit_t             uq [1 << UF];
    logic [3:0]        c_p;
    assign aw_ready = !aq_v && so_ready;
    assign c_end    = w_go && c.len == '0;
    assign c_load   = aq_v && (!c_v || c_end) && !sn[WR_LG];
    assign w_ready  = c_v && w_room;
    assign w_go     = (w_valid || cut) && w_ready;
    assign w_whole  = c.a[7:6] == 2'd0 ? c.len >= 8'd3 : c_grp;
    assign w_unit   = c_rg || !w_whole || c.a[7:6] == 2'd3;
    assign w_bad    = !c_ok || c_bad || cut || (!c_rg && w_strb != '1) || w_last != (c.len == '0);
    assign w_put    = w_go && w_unit && !w_bad;
    assign c_p      = port_of(c.a[36:12]);
    always_comb begin
        c_u = '{one: !w_whole, rg: c_rg, other: c.a[38] != die, port: {c.a[37], c_p}, word: {c.a[36:16], c.a[11:8]}, q: c.a[7:6], slot: c_s};
        if (c_rg) begin
            {c_u.port, c_u.word, c_u.q} = {c.a[28:20], c.a[19:2], w_strb[{c.a[5:2], 2'b00} +: 4], 1'b0};
            {c_u.one, c_u.other} = {1'b1, c.a[29] != die};
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {aq_v, c_v, c_bad, c_grp, sa, f_w, f_ok, u_w, w_room} <= '0;
        end else begin
            aq_v <= (aw_valid && aw_ready) || (aq_v && !c_load);
            c_v  <= c_load || (c_v && !c_end);
            if (c_load) begin {c_bad, c_grp} <= '0; sa <= sa + 1'b1; end
            else if (w_go) begin c_bad <= w_bad; c_grp <= w_whole; end
            if (w_go) begin
                f_w <= w_bad ? f_ok : f_w + 1'b1;
                if (w_put) begin f_ok <= f_w + 1'b1; u_w <= u_w + 1'b1; end
            end
            w_room <= (DF+1)'(f_w - f_r) < (DF+1)'((1 << DF) - 2) && (UF+1)'(u_w - u_r) < (UF+1)'((1 << UF) - 2);
        end
    always_ff @(posedge clk) begin
        if (aw_ready) aq <= '{id: aw_id, a: aw_addr, len: aw_len, size: aw_size, burst: aw_burst};
        if (c_load) begin
            c    <= aq;
            c_ok <= hbm_ok(aq) || reg_ok(aq);
            c_rg <= aq.a[39];
            c_s  <= sa;
        end else if (w_go) begin
            c.a[36:6] <= c.a[36:6] + 1'b1;
            c.len     <= c.len - 1'b1;
        end
        if (w_put) uq[u_w[UF-1:0]] <= c_u;
    end

    // ------------------------------------------------------------ units -> packets; every port has two words for the host, used in turn
    logic               u_v, u_go, u_ok, u_last, p_v, p_go;
    unit_t              u;
    logic [1:0]         u_k;
    logic [5:0]         u_i, k_i;               // {other die, port}
    logic [63:0][1:0]   used;
    logic [63:0]        turn;
    logic [WR_LG-1:0]   owner [128];            // burst
    logic               u_t, k_bad;
    logic [WR_LG-1:0]   k_s, p_s;
    logic               k_v;
    logic [HDR_SEC-1:0] p_h;
    logic [21:0]        p_x;                    // extra
    logic               p_rg;
    logic [3:0]         p_lane;
    logic [511:0]       p_d;
    assign u_i    = {u.other, u.port};
    assign u_t    = turn[u_i];
    assign u_ok   = u.rg || !used[u_i][u_t];
    assign u_last = u.one || u_k == 2'd3;
    assign u_go   = u_v && (u_k != 2'd0 || u_ok) && (!p_v || p_go);
    ram_1r1w #(.AW(DF), .DW(512)) u_beats (.clk, .we(w_go), .waddr(f_w[DF-1:0]), .wdata(w_data), .re(u_go), .raddr(f_r[DF-1:0]), .rdata(p_d));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {u_v, u_k, u_r, f_r, p_v, turn} <= '0;
        else begin
            if (!u_v || (u_go && u_last)) begin
                u_v <= u_w != u_r;
                u_r <= u_r + (UF+1)'(u_w != u_r);
            end
            if (u_go) begin
                u_k <= u_last ? 2'd0 : u_k + 1'b1;
                f_r <= f_r + 1'b1;
                if (u_last && !u.rg) turn[u_i] <= !u_t;
            end
            p_v <= u_go || (p_v && !p_go);
        end
    logic [XM_W-1:0]    g_x;                    // node of a register
    logic [YM_W-1:0]    g_y;
    logic [17:0]        g_o;
    logic [3:0]         g_s;
    logic               g_bell;
    assign g_x    = XM_W'(1) << {u.port[4:1]};
    assign g_y    = YM_W'(1) << {u.port[0], u.word[24:21]};
    assign {g_o, g_s} = {u.word[20:3], u.word[2:0], u.q[1]};
    assign g_bell = g_x[0] && g_y[CTL_Y] && g_o[17:6] == '0;
    always_ff @(posedge clk) begin
        if (!u_v || (u_go && u_last)) u <= uq[u_r[UF-1:0]];
        if (u_go) begin
            p_s    <= u.slot;
            p_rg   <= u.rg;
            p_lane <= g_o[3:0];
            p_h    <= !u.rg ? head(4'(KIND_HWQ), u.other, XM_W'(2) << u.port[2:0], row_of(u.port[4], u.port[3]), u.word)
                    : g_bell ? head(4'(KIND_ADD), u.other, g_x, g_y, {11'd0, g_o[5:0], 8'd0}) : head(4'(KIND_REG), u.other, g_x, g_y, {5'd0, 2'd1, g_o});
            p_x    <= '0;
            if (u.rg) begin
                p_x[X_REG_X_LSB +: X_REG_X_W]           <= 4'(MY_X);
                p_x[X_REG_Y_LSB +: X_REG_Y_W]           <= 5'(MY_Y);
                p_x[X_REG_FAR_LSB]                      <= u.other;
                p_x[X_REG_STROBE_LSB +: X_REG_STROBE_W] <= g_s;
                if (g_bell) p_x <= '0;
            end else begin
                p_x[X_HWQ_QUARTER_LSB +: X_HWQ_QUARTER_W] <= u.one ? u.q : u_k;
                p_x[X_HWQ_COLL_LSB +: X_HWQ_COLL_W]       <= 3'd6;
                p_x[X_HWQ_SINGLE_LSB]                     <= u.one;
                p_x[X_HWQ_X_LSB +: X_HWQ_X_W]             <= 4'(MY_X);
                p_x[X_HWQ_Y_LSB +: X_HWQ_Y_W]             <= 5'(MY_Y);
                p_x[X_HWQ_FAR_LSB]                        <= u.other;
                p_x[X_HWQ_CPLACE_LSB +: X_HWQ_CPLACE_W]   <= 4'(u_t);
            end
        end
        if (u_go && u_k == 2'd0 && !u.rg) owner[{u_i, u_t}] <= u.slot;
        k_s <= owner[{k_i, a_a[A_ACK_PLACE_LSB]}];
    end
    // ACK: a word is free again, its burst has one less to wait for
    assign k_i   = {a_a[A_ACK_QUEUE_LSB], a_a[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(TURN_S) || a_a[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(FAR_S),
                    a_a[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(FAR_N) || a_a[A_ACK_Y_LSB +: A_ACK_Y_W] == 5'(FAR_S), 3'(a_a[A_ACK_X_LSB +: A_ACK_X_W] - 4'd1)};
    assign k_bad = a_ack && !used[k_i][a_a[A_ACK_PLACE_LSB]];
    for (genvar i = 0; i < 64; i++) begin : g_use
        for (genvar j = 0; j < 2; j++) begin : g_two
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n)                                                            used[i][j] <= 1'b0;
                else if (u_go && u_k == 2'd0 && !u.rg && u_i == 6'(i) && u_t == 1'(j)) used[i][j] <= 1'b1;
                else if (a_ack && k_i == 6'(i) && a_a[A_ACK_PLACE_LSB] == 1'(j))       used[i][j] <= 1'b0;
        end
    end

    // ------------------------------------------------------------ B: in the order of the bursts, when nothing of a burst is open any more
    logic [NW-1:0][8:0]  open;
    logic [NW-1:0]       s_all, s_bad;
    logic [IDW-1:0]      s_id [NW];
    logic                b_go, si_go, si_rg;
    logic [WR_LG-1:0]    si_s;
    assign b_go = sn != '0 && s_all[sh] && open[sh] == '0 && (!b_valid || b_ready);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {open, s_all, s_bad, sh, sn, b_valid, b_resp, b_id, k_v} <= '0;
        else begin
            k_v <= a_ack && !k_bad;
            for (int i = 0; i < NW; i++)
                open[i] <= open[i] + 9'(w_put && c_s == WR_LG'(i)) - 9'((k_v && k_s == WR_LG'(i)) || (si_go && si_rg && si_s == WR_LG'(i)));
            if (c_load)          s_all[sa] <= 1'b0;
            if (c_end) begin s_all[c_s] <= 1'b1; s_bad[c_s] <= w_bad; end
            sn      <= sn + (WR_LG+1)'(c_load) - (WR_LG+1)'(b_go);
            b_valid <= b_go || (b_valid && !b_ready);
            if (b_go) begin
                sh     <= sh + 1'b1;
                b_id   <= s_id[sh];
                b_resp <= s_bad[sh] ? SLVERR : 2'b00;
            end
        end
    always_ff @(posedge clk) if (c_load) s_id[sa] <= aq.id;

    // ------------------------------------------------------------ reads: address -> checked -> pieces of at most 4 KiB, each with a field of the buffer
    typedef struct packed {logic [IDW-1:0] id; logic bad, last; logic [7:0] left;} piece_t;
    req_t                 rq, d;
    logic                 rq_v, d_v, d_ok, d_load, d_go, d_all, q_v, q_go, q_far, rd_go, rd_end;
    piece_t               t [NR];
    logic [NR-1:0]        t_v;                  // its beats are not all out
    logic [NR-1:0][5:0]   t_l;                  // next beat
    logic [NR-1:0][6:0]   t_top, t_end;         // answers: the next one, one behind the last one
    logic [RD_LG-1:0]     ta, th, q_t, a_t;
    logic [7:0]           d_n, d_room;          // beats of this piece - 1
    logic [3:0]           d_p, d_w1;
    logic [4:0]           q_port;
    logic [24:0]          q_word;
    logic [3:0]           q_n;
    logic                 a_fit;
    assign ar_ready = !rq_v && so_ready;
    assign d_load   = rq_v && (!d_v || (d_go && d_all));
    assign d_room   = 8'd63 - {2'b00, d.a[11:6]};                   // beats behind this one in its 4 KiB
    assign d_n      = d_ok && d.len > d_room ? d_room : d.len;
    assign d_all    = d_n == d.len;
    assign d_go     = d_v && !t_v[ta] && t_top[ta] == t_end[ta] && (!q_v || q_go);
    assign d_p      = port_of(d.a[36:12]);
    assign d_w1     = 4'((d.a[11:6] + d_n[5:0]) >> 2);              // last word of the piece
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rq_v, d_v, q_v, ta, th, t_v, t_l, t_top, t_end} <= '0;
        else begin
            rq_v <= (ar_valid && ar_ready) || (rq_v && !d_load);
            d_v  <= d_load || (d_v && !(d_go && d_all));
            q_v  <= (d_go && d_ok) || (q_v && !q_go);
            if (a_hrd && a_fit) t_top[a_t] <= t_top[a_t] + 1'b1;
            if (rd_go) t_l[th] <= t_l[th] + 1'b1;
            if (rd_end) begin t_v[th] <= 1'b0; th <= th + 1'b1; end
            if (d_go) begin
                ta        <= ta + 1'b1;
                t_v[ta]   <= 1'b1;
                t_l[ta]   <= d.a[11:6];
                t_top[ta] <= d_ok ? {1'b0, d.a[11:8], 2'b00} : '0;
                t_end[ta] <= d_ok ? {1'b0, d_w1, 2'b00} + 7'd4 : '0;
            end
        end
    always_ff @(posedge clk) begin
        if (ar_ready) rq <= '{id: ar_id, a: ar_addr, len: ar_len, size: ar_size, burst: ar_burst};
        if (d_load) begin
            d    <= rq;
            d_ok <= hbm_ok(rq);
        end else if (d_go) begin
            d.a[36:6] <= {d.a[36:12] + 25'd1, 6'd0};
            d.len     <= d.len - d_n - 8'd1;
        end
        if (d_go) begin
            t[ta] <= '{id: d.id, bad: !d_ok, last: d_all, left: d_n};
            {q_far, q_port, q_word, q_n, q_t} <= {d.a[38] != die, d.a[37], d_p, d.a[36:16], d.a[11:8], d_w1 - d.a[11:8], ta};
        end
        if (rd_go) t[th].left <= t[th].left - 1'b1;
    end
    logic [HDR_SEC-1:0] q_h;
    logic [EXTRA_W-1:0] q_x;
    logic [63:0]        q_f;
    always_comb begin
        q_h = head(4'(KIND_REQ), q_far, XM_W'(2) << q_port[2:0], row_of(q_port[4], q_port[3]), '0);
        q_x = '0;
        q_x[X_REQ_RXM_LSB + MY_X] = 1'b1;
        q_x[X_REQ_RYM_LSB + MY_Y] = 1'b1;
        q_x[X_REQ_RKIND_LSB +: X_REQ_RKIND_W] = 2'd3;
        q_x[X_REQ_RFAR_LSB] = q_far;
        q_f = '0;
        q_f[F_REQ_FIELD_WORD_LSB +: F_REQ_FIELD_WORD_W]   = q_word;
        q_f[F_REQ_FIELD_WORDS_LSB +: F_REQ_FIELD_WORDS_W] = q_n;
        q_f[F_REQ_FIELD_PLACE_LSB +: F_REQ_FIELD_PLACE_W] = 17'({q_t, q_word[3:0], 2'b00});
        q_f[F_REQ_FIELD_VALID_LSB] = 1'b1;
    end

    // answers: the packets of a piece come in order, so one number says what is there
    assign a_t    = a_a[A_HRD_TAG_LSB +: RD_LG];
    assign a_fit  = a_a[A_HRD_TAG_LSB + RD_LG +: A_HRD_TAG_W - RD_LG] == '0 && t_top[a_t] != t_end[a_t] && a_a[5:0] == t_top[a_t][5:0];
    assign rd_go  = t_v[th] && (t[th].bad || {1'b0, t_l[th]} < t_top[th]) && (!r_valid || r_ready);
    assign rd_end = rd_go && t[th].left == '0;
    ram_1r1w #(.AW(RD_LG + 6), .DW(512)) u_field (.clk, .we(a_hrd && a_fit), .waddr({a_t, a_a[5:0]}), .wdata(a_d[511:0]), .re(rd_go), .raddr({th, t_l[th]}), .rdata(r_data));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {r_valid, r_id, r_resp, r_last} <= '0;
        else begin
            r_valid <= rd_go || (r_valid && !r_ready);
            if (rd_go) {r_id, r_resp, r_last} <= {t[th].id, t[th].bad ? SLVERR : 2'b00, t[th].last && t[th].left == '0};
        end

    logic [NR-1:0] t_open;                      // answers are still to come
    for (genvar i = 0; i < NR; i++) begin : g_open
        assign t_open[i] = t_top[i] != t_end[i];
    end
    assign idle = !aq_v && !c_v && sn == '0 && !b_valid && !rq_v && !d_v && !q_v && t_v == '0 && t_open == '0 && !r_valid;

    // ------------------------------------------------------------ registers of this node, and the choice of the next packet
    logic               n_v, n_go, m_v, n_free; // answer to a register read, and a second one: the controllers of both dies may ask, each one at a time
    logic [HDR_SEC-1:0] n_h, m_h, a_n;
    logic [31:0]        n_d, m_d, a_w;
    logic [17:0]        a_o;
    assign a_o     = a_a[A_REG_OFFSET_LSB +: A_REG_OFFSET_W];
    assign bad_new = {a_v && !(a_ack || a_hrd || a_read || a_write), a_hrd && !a_fit, k_bad};
    assign err     = bad != '0;
    assign si_go   = si_valid && si_ready;
    assign n_go    = n_v && (!si_valid || si_ready);
    assign q_go    = q_v && !n_v && (!si_valid || si_ready);
    assign p_go    = p_v && !n_v && !q_v && (!si_valid || si_ready);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {bad, n_v, m_v, si_valid, again} <= '0;
        else begin
            again    <= a_write && a_o == 18'h204 >> 2;
            bad      <= (bad & ~(a_write && a_o == 18'(REG_ERRORS >> 2) ? a_d[2:0] : 3'd0)) | bad_new;
            n_v      <= !n_free || m_v || a_read;
            m_v      <= a_read ? m_v || !n_free : m_v && !n_free;
            si_valid <= n_v || q_v || p_v || (si_valid && !si_ready);
        end
    assign n_free = !n_v || n_go;
    assign a_n    = head(4'(KIND_REG), a_d[512 + X_REG_FAR_LSB], XM_W'(1) << a_d[512 + X_REG_X_LSB +: X_REG_X_W], YM_W'(1) << a_d[512 + X_REG_Y_LSB +: X_REG_Y_W],
                         {a_a[24:20], 2'd2, a_o});
    assign a_w    = a_o == 18'(REG_ID >> 2) ? 32'h484C_0001 : a_o == 18'(REG_ERRORS >> 2) ? 32'(bad) : a_o == 18'h200 >> 2 ? link : '0;
    always_ff @(posedge clk) begin
        if (n_free) {n_h, n_d} <= m_v ? {m_h, m_d} : {a_n, a_w};
        if (a_read) {m_h, m_d} <= {a_n, a_w};
        if (!si_valid || si_ready) begin
            si_rg <= p_go && p_rg;
            si_s  <= p_s;
            si_d  <= {p_h, EXTRA_W'(p_x), p_d};
            if (p_rg) begin
                si_d[31:0] <= p_d[{p_lane, 5'd0} +: 32];
                if (p_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_ADD)) si_d[HDR_ADDR_LSB + EXTRA_W + 512 + A_ADD_VALUE_LSB +: A_ADD_VALUE_W] <= p_d[{p_lane, 5'd0} +: A_ADD_VALUE_W];
            end
            if (q_v) begin
                si_d <= {q_h, q_x, 512'd0};
                si_d[64 * q_port[2:0] +: 64] <= q_f;
            end
            if (n_v) si_d <= {n_h, EXTRA_W'(0), 480'd0, n_d};
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                // assertions count from the first reset on, not on the random values before it
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_beats: assert property (@(posedge clk) disable iff (!rst_n || !armed) (DF+1)'(f_w - f_r) <= (DF+1)'(1 << DF));
    a_units: assert property (@(posedge clk) disable iff (!rst_n || !armed) (UF+1)'(u_w - u_r) <= (UF+1)'(1 << UF));
    a_open:  assert property (@(posedge clk) disable iff (!rst_n || !armed) k_v |-> open[k_s] != '0);
    a_one:   assert property (@(posedge clk) disable iff (!rst_n || !armed) !(a_read && m_v && !n_free));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
