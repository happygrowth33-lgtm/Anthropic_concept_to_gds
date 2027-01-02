// pkt_if: the packet interface of the controller to the second plane of the mesh (docs/design/soc.md, sections 5 and 13; registers: docs/design/ctl.md).
//
//   out:  SEND from the data registers | registers of a node | write of 64 bytes to HBM | read request to HBM | place given back after an event
//   in :  counters (ADD), places (ACK), events (REC) and HBM lines (HRD) into one RAM of 128 rows outside, answers of registers (REG)
//
// Nothing is sent before its place at the target is certain: a table holds the free places of every queue of every node; HBM writes use the two words that
// every port keeps for this controller; HBM reads go into lines that were set aside before. A packet that comes in is always taken, one per cycle.
// Everything that waits here ends after a limit with a bus error, so that a dead node never stops the processor for good.
`default_nettype none
module pkt_if #(
    parameter int SEND_LIMIT = 1 << 20,         // cycles that a packet may wait for places
    parameter int READ_LIMIT = 1 << 16,         // cycles that a read may wait for its answer
    parameter int XN         = 10,              // nodes of a die: x = 0 .. XN-1, y = 0 .. YN-1
    parameter int YN         = 13,
    parameter logic [9:0]  ATT_X = 10'h1FE,     // attention tiles: these columns in these rows
    parameter logic [16:0] ATT_Y = 17'h0_0F1E,
    parameter logic [9:0]  VEC_X = 10'h1FE,     // vector tiles
    parameter logic [16:0] VEC_Y = 17'h0_0040,
    parameter logic [16:0] ENG_Y = 17'h0_0110,  // engine adapters, x = 0
    parameter int MY_Y       = 6,               // this node stands at (0, MY_Y); the bridge at (XN-1, MY_Y)
    parameter int NEAR0      = 5,               // rows of the ports: near and far of half 0, near and far of half 1
    parameter int FAR0       = 0,
    parameter int NEAR1      = 7,
    parameter int FAR1       = 12,
    parameter int PORT_LG    = 4                // a half has 2**PORT_LG ports of HBM, 1 to 4
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          die,                   // number of this die

    // from the processor: held until ready
    input  wire          b_valid,
    input  wire          b_write,
    input  wire  [3:0]   b_be,
    input  wire  [31:0]  b_addr,
    input  wire  [31:0]  b_wdata,
    output logic         b_ready,
    output logic         b_err,
    output logic [31:0]  b_rdata,

    // socket, d = {header 58, extra 64, data 512}
    output logic         si_valid,
    input  wire          si_ready,
    output logic [633:0] si_d,
    input  wire          so_valid,
    input  wire  [633:0] so_d,

    // RAM, 128 x {addr 25, kind 4, extra 64, data 512}: rows 0 to 63 events, 64 + 4 l + q: quarter q of line l
    output logic         m_we,
    output logic [6:0]   m_wa,
    output logic [604:0] m_d,
    output logic         m_re,
    output logic [6:0]   m_ra,
    input  wire  [604:0] m_q,

    output logic [3:0]   irq                    // [0] places are there, [1] an event waits, [2] the counter has reached its value, [3] errors
);
`ifndef SYNTHESIS
    logic armed;                                    // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    /* verilator lint_on SYNCASYNCNET */
`endif
    localparam logic [3:0] REQ = 4'd0, ADD = 4'd1, ACK = 4'd2, REC = 4'd3, REG = 4'd4, HWQ = 4'd5, HRD = 4'd6;
    localparam int NL_LG = 4, NL = 1 << NL_LG;  // lines of 256 bytes read from HBM
    localparam logic [3:0] MY = 4'd0;
    localparam logic [4:0] MYY = 5'(MY_Y);
    localparam logic [16:0] ROWS = 17'((1 << YN) - 1);
    function automatic logic exists(input logic [3:0] x, input logic [4:0] y);
        if (x == '0) return y == MYY || (y < 5'd17 && ENG_Y[y]);
        else if (int'(x) == XN - 1) return y == MYY;
        else return int'(x) < XN && int'(y) < YN;
    endfunction
    function automatic logic [3:0] port_of(input logic [27:0] b);       // block number -> port, soc.md 6.1; with less than 16 ports the sum of all groups of bits (section 18)
        logic [3:0] p;
        p = '0;
        if (PORT_LG == 4) for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ b[4*i +: 4];
        else              for (int i = 0; i < 28; i++) p[i % PORT_LG] ^= b[i];
        return p;
    endfunction
    function automatic logic [16:0] row_of(input logic half, input logic far_port);
        return 17'd1 << (half ? (far_port ? FAR1 : NEAR1) : (far_port ? FAR0 : NEAR0));
    endfunction

    // ------------------------------------------------------------ what the processor asks for
    logic        a_reg, a_cnt, a_node, a_win;           // region
    logic        word, wr, rd, late;                    // whole word; write, read; it has waited too long
    logic [11:0] o;
    logic        is_data, is_send, is_rx, is_drop, is_sync, is_take, is_place;
    assign a_win    = b_addr[31];
    assign a_node   = b_addr[31:30] == 2'b01;
    assign a_cnt    = b_addr[31:24] == 8'h23;
    assign a_reg    = b_addr[31:24] == 8'h20;
    assign word     = b_be == '1;
    assign wr       = b_valid && b_write && word;
    assign rd       = b_valid && !b_write;
    assign o        = {b_addr[11:2], 2'b00};
    assign is_data  = a_reg && o < 12'h050;
    assign is_send  = a_reg && o == 12'h050;
    assign is_rx    = a_reg && o >= 12'h080 && o < 12'h0CC;
    assign is_drop  = a_reg && o == 12'h0CC;
    assign is_sync  = a_reg && o == 12'h0D8;
    assign is_take  = a_reg && o == 12'h0DC;
    assign is_place = a_reg && o[11];

    // ------------------------------------------------------------ packets coming in
    logic [NL-1:0][3:0] l_gen;                          // of a line of the window: goes into the tag, a new one when an answer has not come in time, never one twice
    logic         r_v, r_add, r_ack, r_rec, r_ans, r_hrd;
    logic [633:0] r;
    logic [3:0]   r_kind;
    logic [24:0]  r_addr;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) r_v <= 1'b0;
        else        r_v <= so_valid;
    always_ff @(posedge clk) if (so_valid) r <= so_d;
    assign r_addr = r[576+29 +: 25];
    assign r_kind = r[576+54 +: 4];
    assign r_add  = r_v && r_kind == ADD;
    assign r_ack  = r_v && r_kind == ACK;
    assign r_rec  = r_v && r_kind == REC;
    assign r_ans  = r_v && r_kind == REG && r_addr[19:18] == 2'd2;
    assign r_hrd  = r_v && r_kind == HRD && r_addr[13:10] == l_gen[r_addr[6 +: NL_LG]];     // what comes too late belongs to nobody

    // ------------------------------------------------------------ data registers, masks, places
    logic [17:0][31:0] tx;                              // w0 to w15, extra
    logic              tx_far, tx_pend, tx_s, take_now, tx_out;
    logic [9:0]        tx_xm;
    logic [16:0]       tx_ym;
    logic [3:0]        s_kind, tk;                      // kind and address that SEND names; of the packet that waits for the network
    logic [24:0]       s_addr, ta;
    logic [YN-1:0][XN-1:0][2:0][4:0] free;              // [row][column][queue]: free places, constant 0 where there is no queue
    logic [YN-1:0][XN-1:0][2:0]      bad, miss, no_ack; // a target without this queue; without a place; an ACK that nobody can have sent
    logic [YN-1:0][XN-1:0]           hit;               // targets of the masks
    logic [2:0]        q_to, q_ok;                      // by queue: all targets take such records; and have a place
    logic              all_there, hw_one, hw_room, hw_s, legal, room, go;
    assign s_kind = b_wdata[31:28];
    assign s_addr = b_wdata[24:0];
    // Queues (soc.md 5.5): attention and vector tiles 0; engine adapters 0 to 2; the other die's controller 0, kept under this node's own number.
    function automatic int places(input int x, input int y, input int k);
        if (x == 0 && y == MY_Y)                return k == 0 ? 8 : 0;
        else if (x == 0)                        return !ENG_Y[y] ? 0 : k == 2 ? 1 : 4;
        else if (VEC_X[x] && VEC_Y[y])          return k == 0 ? 16 : 0;
        else if (ATT_X[x] && ATT_Y[y])          return k == 0 ? 4 : 0;
        else                                    return 0;
    endfunction
    for (genvar y = 0; y < YN; y++) begin : py
        for (genvar x = 0; x < XN; x++) begin : px
            localparam bit ME = x == 0 && y == MY_Y;
            assign hit[y][x] = tx_xm[x] && tx_ym[y] && tx_far == ME;
            for (genvar k = 0; k < 3; k++) begin : pk
                localparam int N = places(x, y, k);
                assign bad[y][x][k]  = hit[y][x] && N == 0;
                assign miss[y][x][k] = hit[y][x] && free[y][x][k] == '0;
                if (N != 0) begin : c
                    logic back, taken, set;
                    assign back  = r_ack && r_addr[9:8] == 2'd2 && r_addr[14:10] == 5'(y) && r_addr[18:15] == 4'(x) && r_addr[21:19] == 3'(k);
                    assign taken = go && s_kind == REC && s_addr[2:0] == 3'(k) && hit[y][x];
                    assign set   = b_valid && b_write && is_place && b_addr[10:2] == {5'(y), 4'(x)} && b_be[k];
                    assign no_ack[y][x][k] = back && int'(free[y][x][k]) >= N;
                    always_ff @(posedge clk or negedge rst_n)
                        if (!rst_n)   free[y][x][k] <= 5'(N);
                        else if (set) free[y][x][k] <= b_wdata[8*k +: 5];
                        else          free[y][x][k] <= free[y][x][k] + 5'(back && !no_ack[y][x][k]) - 5'(taken);
`ifndef SYNTHESIS
                    /* verilator lint_off SYNCASYNCNET */           // assertions read the reset
                    a_place: assert property (@(posedge clk) disable iff (!rst_n || !armed) taken |-> free[y][x][k] != '0);
                    /* verilator lint_on SYNCASYNCNET */
`endif
                end else begin : n
                    assign free[y][x][k]   = '0;
                    assign no_ack[y][x][k] = 1'b0;
                end
            end
        end
    end
    always_comb begin
        all_there = (|tx_xm) && (|tx_ym);
        for (int x = 0; x < 10; x++)
            for (int y = 0; y < 17; y++)
                if (tx_xm[x] && tx_ym[y] && !exists(4'(x), 5'(y))) all_there = 1'b0;
        q_to = {3{all_there}};
        q_ok = '1;
        for (int y = 0; y < YN; y++)
            for (int x = 0; x < XN; x++) begin
                if (tx_xm[x] && tx_ym[y] && tx_far != (x == 0 && y == MY_Y)) q_to = '0;     // records: own die without this node, or the other controller
                q_to &= ~bad[y][x];
                q_ok &= ~miss[y][x];
            end
        q_ok  &= q_to;
        // one column, one row (x & (x - 1) takes the lowest bit away); the synthesis knows no $onehot
        hw_one = all_there && (tx_xm & (tx_xm - 1'b1)) == '0 && (tx_ym & (tx_ym - 1'b1)) == '0 && !tx_xm[0] && !tx_xm[XN-1] && (tx_ym[NEAR0] || tx_ym[FAR0] || tx_ym[NEAR1] || tx_ym[FAR1]);
    end
    always_comb
        unique case (s_kind)
            REC:     {legal, room} = {s_addr[2:0] < 3'd3 && q_to[s_addr[1:0]], q_ok[s_addr[1:0]]};
            ADD:     {legal, room} = {all_there, 1'b1};
            REG:     {legal, room} = {all_there && s_addr[19:18] == 2'd1, 1'b1};
            HWQ:     {legal, room} = {hw_one, hw_room};
            default: {legal, room} = '0;
        endcase
    assign go = wr && is_send && legal && room && !tx_pend && !late;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) tx_pend <= 1'b0;
        else        tx_pend <= go || (tx_pend && !tx_out);
    always_ff @(posedge clk) begin
        if (wr && is_data && !tx_pend)
            unique case (o[6:2])
                5'h12:   {tx_far, tx_xm} <= {b_wdata[31], b_wdata[9:0]};
                5'h13:   tx_ym           <= b_wdata[16:0];
                default: tx[o[6:2]]      <= b_wdata;
            endcase
        if (take_now) tx[15:0] <= m_q[511:0];
        if (go) {tk, ta, tx_s} <= {s_kind, s_addr, hw_s};
    end

    // ------------------------------------------------------------ counters
    logic [63:0][15:0] cnt;
    logic [22:0]       watch;                           // {on, value 16, counter 6}
    logic [15:0]       w_diff;
    logic              w_hit;
    assign cnt[0]  = '0;                                // "nothing to wait for"
    assign w_diff  = cnt[watch[5:0]] - watch[21:6];
    for (genvar k = 1; k < 64; k++) begin : ct
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)                                                             cnt[k] <= '0;
            else if (wr && a_cnt && b_addr[11:8] == '0 && b_addr[7:2] == 6'(k))     cnt[k] <= b_wdata[15:0];
            else if (r_add && r_addr[13:8] == 6'(k))                                cnt[k] <= cnt[k] + 16'(r_addr[7:0]);
    end

    // ------------------------------------------------------------ RAM: events and lines; the row that was read last stays at its output
    logic [5:0] ev_w, ev_r;
    logic [6:0] ev_n, row, row_a;
    logic       ev_put, ev_take, row_need, row_v, row_ok;
    assign ev_put = r_rec && !ev_n[6];
    assign m_we   = ev_put || r_hrd;
    assign m_wa   = r_rec ? {1'b0, ev_w} : {1'b1, r_addr[6 +: NL_LG], r_addr[1:0]};
    assign m_d    = {r_addr, r_kind, r[575:0]};
    assign m_re   = row_need && !row_ok;
    assign m_ra   = row;
    assign row_ok = row_v && row_a == row;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {row_v, ev_w, ev_r, ev_n} <= '0;
        else begin
            row_v <= m_re ? !(m_we && m_wa == row) : row_v && !(m_we && m_wa == row_a);
            ev_w  <= ev_w + 6'(ev_put);
            ev_r  <= ev_r + 6'(ev_take);
            ev_n  <= ev_n + 7'(ev_put) - 7'(ev_take);
        end
    always_ff @(posedge clk) if (m_re) row_a <= row;

    // ------------------------------------------------------------ window into HBM: 64 bytes gathered for a write
    // They leave when they are complete, when a store goes elsewhere, when a load wants the same line, or on SYNC; missing bytes are read first.
    // Two writes may be on their way, in the two words that each port keeps for this controller, and no read leaves before they are stored.
    typedef enum logic [1:0] {W_IDLE, W_OLD, W_SEND, W_NET} wstate_e;
    wstate_e      ws;
    logic [7:0]   window;                               // {die, half, a[30:25]}
    logic         wl_v, wl_flush, wl_same, st_ok, hw_put, hw_ack, w_out, w_s, w_merge, v_here, give_up;
    logic [32:0]  wl_a, st_a;                           // {window, address bits 30:6}
    logic [63:0]  wl_m;
    logic [511:0] wl_d;
    logic [1:0]   hw_b;                                 // words of the collectors in use
    logic [30:0]  v_a;                                  // line that is looked for: {window, address bits 30:8}
    assign st_a     = {window, b_addr[30:6]};
    assign wl_same  = wl_v && ws != W_OLD && wl_a[32:2] == v_a;
    assign wl_flush = wl_v && ws == W_IDLE && (wl_m == '1 || (b_valid && ((a_win && b_write && wl_a != st_a) || (((a_win && !b_write) || is_take) && wl_same) || (is_sync && b_wdata[0]))));
    assign st_ok    = ws == W_IDLE && !wl_flush;
    assign w_merge  = ws == W_OLD && v_here && row_ok;
    assign hw_s     = hw_b[0];
    assign hw_room  = hw_b != '1 && ws != W_SEND;
    assign hw_put   = ws == W_SEND && hw_b != '1;
    assign hw_ack   = r_ack && r_addr[9:8] == 2'd0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ws                 <= W_IDLE;
            {wl_v, wl_m, hw_b} <= '0;
        end else begin
            unique case (ws)
                W_IDLE: if (wl_flush) ws <= wl_m == '1 ? W_SEND : W_OLD;
                W_OLD:  if (w_merge)  ws <= W_SEND;
                        else if (late) ws <= W_IDLE;                        // the port is silent: the bytes are given up, ERROR [6] says so
                W_SEND: if (hw_put)   ws <= W_NET;
                W_NET:  if (w_out)    ws <= W_IDLE;
            endcase
            if (b_valid && b_write && a_win && st_ok) begin
                wl_v <= 1'b1;
                for (int i = 0; i < 4; i++) if (b_be[i]) wl_m[{b_addr[5:2], 2'(i)}] <= 1'b1;
            end
            if (w_out || (late && ws == W_OLD && !w_merge)) {wl_v, wl_m} <= '0;
            for (int i = 0; i < 2; i++)
                hw_b[i] <= ((hw_put || (go && s_kind == HWQ)) && hw_s == 1'(i)) || (hw_b[i] && !(hw_ack && r_addr[7:0] == 8'(i)) && !give_up);
        end
    always_ff @(posedge clk) begin
        if (b_valid && b_write && a_win && st_ok) begin
            wl_a <= st_a;
            for (int i = 0; i < 4; i++) if (b_be[i]) wl_d[{b_addr[5:2], 2'(i), 3'd0} +: 8] <= b_wdata[8*i +: 8];
        end
        if (w_merge) for (int i = 0; i < 64; i++) if (!wl_m[i]) wl_d[8*i +: 8] <= m_q[8*i +: 8];
        if (hw_put) w_s <= hw_s;
    end

    // ------------------------------------------------------------ window into HBM: 16 lines of 256 bytes that were read
    // Line l takes the addresses whose number of 256-byte words ends in l. A line that must be read again loses its address at once; if its answer is
    // still under way, it is free for another address when the answer is complete.
    logic [NL-1:0]       l_v, l_busy, l_ask;            // belongs to an address; answer not complete; request not sent
    logic [NL-1:0][3:0]  l_q;                           // which 64 bytes are here
    logic [NL-1:0][30:0] l_a;
    logic [31:0]         v_addr;
    logic                v_need, v_get, g_go, p_on, quiet, forget, rq_ok, rq_out;
    logic [2:0]          ahead, p_n;
    logic [30:0]         p_a, g_a;                      // reading ahead: the next line, p_n are left; the line that is set aside now
    logic [NL_LG-1:0]    v_l, g_l, rq_l, o_l;
    assign v_addr = ws == W_OLD ? {1'b1, wl_a[24:0], 6'd0} : is_take ? {1'b1, b_wdata[30:0]} : b_addr;
    assign v_a    = {ws == W_OLD ? wl_a[32:25] : window, v_addr[30:8]};
    assign v_l    = v_a[NL_LG-1:0];
    assign v_need = ws == W_OLD || (ws == W_IDLE && !wl_same && ((rd && a_win) || (wr && is_take)));
    assign v_here = l_v[v_l] && l_a[v_l] == v_a && l_q[v_l][v_addr[7:6]];
    assign v_get  = v_need && !(l_v[v_l] && l_a[v_l] == v_a) && !l_busy[v_l];
    assign g_a    = v_get ? v_a : p_a;
    assign g_l    = g_a[NL_LG-1:0];
    assign g_go   = v_get || (p_on && !l_busy[g_l] && !(l_v[g_l] && l_a[g_l] == g_a));
    assign quiet  = !wl_v && ws == W_IDLE && hw_b == '0;       // every store has arrived
    assign forget = wr && is_sync && b_wdata[1] && (quiet || !b_wdata[0]);      // once, at the end: until then a store may need the line it has just read
    assign give_up = wr && is_sync && b_wdata[2];
    assign rq_ok  = l_ask != '0 && hw_b == '0 && ws != W_SEND && ws != W_NET;
    always_comb begin
        rq_l = '0;
        for (int l = NL - 1; l >= 0; l--) if (l_ask[l]) rq_l = NL_LG'(l);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {l_v, l_busy, l_ask, l_gen, l_q, p_on, p_n} <= '0;
        else begin
            for (int l = 0; l < NL; l++)
                if (g_go && g_l == NL_LG'(l)) {l_v[l], l_busy[l], l_ask[l], l_q[l]} <= {3'b111, 4'd0};
                else begin
                    if (r_hrd && r_addr[6 +: NL_LG] == NL_LG'(l)) l_q[l][r_addr[1:0]] <= 1'b1;
                    if (l_q[l] == '1)                             l_busy[l] <= 1'b0;
                    if (rq_out && o_l == NL_LG'(l))               l_ask[l]  <= 1'b0;
                    // new bytes are on their way to it, or old ones are not good enough, or the program says so
                    if (forget || (l_a[l] == wl_a[32:2] && (hw_put || (wl_flush && wl_m != '1)))) l_v[l] <= 1'b0;
                    // Given up: free for another address, under a new number. A request that has not left yet keeps the line until its answer is here; so does the
                    // last number, because an answer of its first use may still come.
                    if (late && v_need && !v_here && v_l == NL_LG'(l)) begin
                        l_v[l] <= 1'b0;
                        if (!l_ask[l] && l_gen[l] != '1) {l_busy[l], l_gen[l]} <= {1'b0, l_gen[l] + 4'd1};
                    end
                end
            // The line in use starts the reading ahead, which stays inside the window of 2 GiB.
            if (v_need && v_here && ws != W_OLD) {p_on, p_n} <= {v_a[22:0] != '1 && ahead != '0, ahead};
            else if (p_on && !v_get)             {p_on, p_n} <= {p_a[22:0] != '1 && p_n != 3'd1, p_n - 1'b1};
            if (forget) p_on <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (g_go) l_a[g_l] <= g_a;
        if (v_need && v_here && ws != W_OLD) p_a <= v_a + 1'b1;
        else if (!v_get)      p_a <= p_a + 31'(p_on);
    end

    // ------------------------------------------------------------ which row, and what happens with it
    logic        ak_pend, ak_out, ak_far;               // a place goes back to the sender of an event
    logic [3:0]  ak_x;
    logic [4:0]  ak_y;
    logic        ev_any;
    assign ev_any   = ev_n != '0;
    assign row      = v_need ? {1'b1, v_l, v_addr[7:6]} : {1'b0, ev_r};
    assign row_need = v_need ? v_here : ev_any && ((rd && is_rx) || (wr && is_drop));
    assign take_now = wr && is_take && ws == W_IDLE && v_need && v_here && row_ok && !tx_pend;      // in W_OLD the row is the one that a store waits for
    assign ev_take  = wr && is_drop && ev_any && row_ok && !v_need && !ak_pend;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ak_pend <= 1'b0;
        else        ak_pend <= ev_take || (ak_pend && !ak_out);
    always_ff @(posedge clk) if (ev_take) {ak_far, ak_y, ak_x} <= {m_q[13] != die, m_q[12:4]};

    // ------------------------------------------------------------ registers of the nodes: a write is given away, a read waits for its answer
    // An answer is known by its tag alone. So the tag of a read that was given up is not used again before its answer has come in, however late that is; the next
    // read takes the next tag that is free. Only when 32 answers are missing no read leaves any more, and every one ends at the limit.
    logic         rg_pend, rg_wait, rg_here, rg_done, rg_out, rg_we, rg_far, n_ok, n_may, n_go;
    logic [31:0]  rg_lost;
    logic [4:0]   rg_tag, rg_t, rg_y;                   // tag of the next request, of the one that is on its way
    logic [3:0]   rg_x, rg_be;
    logic [17:0]  rg_o;
    logic [31:0]  rg_d;
    assign n_ok = exists(b_addr[28:25], b_addr[24:20]) && !(b_addr[28:25] == '0 && b_addr[24:20] == MYY && b_addr[29] == die) && (b_write || b_addr[29] == die);
    assign n_may = b_valid && a_node && n_ok && !rg_pend && !rg_wait && !rg_done && !late;
    assign n_go  = n_may && (b_write || !rg_lost[rg_tag]);
    assign rg_here = rg_wait && r_ans && r_addr[24:20] == rg_tag;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rg_pend, rg_wait, rg_done, rg_tag, rg_lost} <= '0;
        else begin
            rg_pend <= n_go || (rg_pend && !rg_out);
            rg_done <= rg_here && !late;                    // in the last cycle of the limit it is too late
            if (n_go && !b_write)                         rg_wait <= 1'b1;
            else if (rg_here || (late && a_node))         rg_wait <= 1'b0;
            if (rg_done || (late && a_node) || rg_lost[rg_tag]) rg_tag <= rg_tag + 1'b1;
            if (r_ans && !rg_here)                     rg_lost[r_addr[24:20]] <= 1'b0;      // too late: nobody's, and its tag is free again
            if (late && a_node && rg_wait && !rg_here) rg_lost[rg_tag]        <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (n_go) {rg_t, rg_we, rg_far, rg_x, rg_y, rg_o, rg_be, rg_d} <= {rg_tag, b_write, b_addr[29] != die, b_addr[28:20], b_addr[19:2], b_be, b_wdata};
        else if (rg_here) rg_d <= r[31:0];                  // only the answer that is waited for: a write may stand here
    end

    // ------------------------------------------------------------ answer to the processor
    logic [$clog2(SEND_LIMIT+1)-1:0] b_cnt;
    logic        unread;                                // no such register
    logic [6:0]  err, err_new;
    logic [1:0]  roomq;
    assign late = int'(b_cnt) >= (is_send ? SEND_LIMIT : READ_LIMIT) - 1;
    logic [2:0][4:0] row_free;                             // the word of the table that is read; an OR of all nodes, because a chain of choices would be 130 gates long
    always_comb begin
        row_free = '0;
        for (int y = 0; y < YN; y++)
            for (int x = 0; x < XN; x++) row_free |= free[y][x] & {15{b_addr[10:2] == {5'(y), 4'(x)}}};
    end
    always_comb begin
        b_ready = 1'b1;
        b_err   = 1'b0;
        b_rdata = '0;
        unread  = 1'b0;
        if (a_win) begin
            b_ready = b_write ? st_ok : v_need && v_here && row_ok && ws == W_IDLE;
            b_rdata = m_q[{1'b0, b_addr[5:2], 5'd0} +: 32];
        end else if (a_node) begin
            b_ready = b_write ? n_may || !n_ok : rg_done || !n_ok;
            b_err   = !n_ok;
            b_rdata = rg_d;
        end else if (a_cnt) begin
            b_err   = b_addr[11:8] != '0 || (b_write && !word);
            b_rdata = 32'(cnt[b_addr[7:2]]);
        end else if (is_place) begin
            b_rdata = {8'd0, 3'd0, row_free[2], 3'd0, row_free[1], 3'd0, row_free[0]};
            b_err = !exists(b_addr[5:2], b_addr[10:6]);
        end else begin
            unique case (1'b1)
                is_data: begin
                    b_ready = !b_write || !tx_pend;
                    b_rdata = o == 12'h048 ? {tx_far, 21'd0, tx_xm} : o == 12'h04C ? {15'd0, tx_ym} : tx[o[6:2]];
                end
                is_send: {b_ready, b_err} = {go || !legal, !legal};
                is_rx: begin
                    b_ready = !ev_any || (row_ok && !v_need);
                    b_rdata = !ev_any ? '0 : o == 12'h0C8 ? {m_q[579:576], 3'd0, m_q[604:580]} : m_q[{5'(o[6:2]), 5'd0} +: 32];
                end
                is_drop: begin
                    b_ready = !b_write || !ev_any || ev_take;
                    b_rdata = 32'(ev_n);
                end
                is_sync: b_ready = !b_write || !b_wdata[0] || quiet;
                is_take: b_ready = !b_write || take_now;
                default: begin
                    unread = o != 12'h054 && o != 12'h0D0 && o != 12'h0D4 && o != 12'h0E0 && o != 12'h0E4 && o != 12'h0E8;
                    unique case (o)
                        12'h054: b_rdata = {23'd0, tx_pend, 3'd0, hw_room, 1'b0, q_ok};
                        12'h0D0: b_rdata = {24'd0, window};
                        12'h0D4: b_rdata = {29'd0, ahead};
                        12'h0E0: b_rdata = {watch[22], 9'd0, watch[21:0]};
                        12'h0E4: b_rdata = {25'd0, err};
                        12'h0E8: b_rdata = {30'd0, roomq};
                        default: b_err = 1'b1;
                    endcase
                end
            endcase
            if (b_write && !word && !is_place) {b_ready, b_err} = '1;
        end
        if (late) {b_ready, b_err} = '1;
        if (!b_valid) {b_ready, b_err} = '0;
    end
    assign err_new = {late && a_win, late && a_node, late && is_send, b_valid && word && is_send && !legal,
                      (|no_ack) || (hw_ack && (r_addr[7:1] != '0 || !hw_b[r_addr[0]])) || (r_ack && r_addr[9:8] != 2'd0 && r_addr[9:8] != 2'd2),
                      r_rec && ev_n[6], r_v && !(r_add || r_ack || r_rec || r_ans || r_kind == HRD)};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {window, ahead, watch, w_hit, err, b_cnt, irq} <= '0;
            roomq <= 2'd3;
        end else begin
            b_cnt <= b_valid && !b_ready ? b_cnt + 1'b1 : '0;
            err   <= (err & ~(wr && a_reg && o == 12'h0E4 ? b_wdata[6:0] : '0)) | (b_valid ? err_new : err_new & 7'b0000111);
            if (wr && a_reg)
                unique case (o)
                    12'h0D0: window <= b_wdata[7:0];
                    12'h0D4: ahead  <= b_wdata[2:0];
                    12'h0E0: watch  <= {b_wdata[31], b_wdata[21:0]};
                    12'h0E8: roomq  <= b_wdata[1:0];
                    default: ;
                endcase
            w_hit <= watch[22] && !w_diff[15];
            irq   <= {err != '0, w_hit, ev_any, roomq != 2'd3 && q_ok[roomq]};
        end

    // ------------------------------------------------------------ packets going out: one source is chosen and stays until its packet is taken
    typedef enum logic [2:0] {S_ACK, S_REG, S_TX, S_HW, S_REQ} source_e;
    source_e       o_s;
    logic          o_v, taken;
    logic [4:0]    ask;                                 // who has something, but not the one that is just leaving
    logic [27:0]   rb, hb;                              // block numbers
    logic [3:0]    rp, hp;                              // ports
    logic [57:0]   h;
    logic [63:0]   e;
    logic [511:0]  d;
    assign taken  = o_v && si_ready;
    assign ak_out = taken && o_s == S_ACK;
    assign rg_out = taken && o_s == S_REG;
    assign tx_out = taken && o_s == S_TX;
    assign w_out  = taken && o_s == S_HW;
    assign rq_out = taken && o_s == S_REQ;
    assign ask    = {rq_ok, ws == W_NET, tx_pend, rg_pend, ak_pend} & ~(5'(o_v) << o_s);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)              o_v <= 1'b0;
        else if (!o_v || taken)  o_v <= ask != '0;
    always_ff @(posedge clk)
        if (!o_v || taken) begin
            o_s <= ask[0] ? S_ACK : ask[1] ? S_REG : ask[2] ? S_TX : ask[3] ? S_HW : S_REQ;
            o_l <= rq_l;
        end
    assign rb = 28'({l_a[o_l][28:23], l_a[o_l][22:4]});      // a[30:6]: window and address bits 30:12
    assign hb = 28'({wl_a[30:25], wl_a[24:6]});
    assign rp = port_of(rb);
    assign hp = port_of(hb);
    function automatic logic [57:0] header(input logic [9:0] xm, input logic [16:0] ym, input logic far, input logic [24:0] addr, input logic [3:0] kind);
        return {kind, addr, 1'b0, far, ym, xm};
    endfunction
    function automatic logic [63:0] hw_extra(input logic [1:0] quarter, input logic far, input logic place);
        return 64'({3'd0, place, far, MYY, MY, 1'b1, 2'b10, die, quarter});
    endfunction
    always_comb begin
        e = '0;
        d = '0;
        unique case (o_s)
            S_ACK:   h = header(10'd1 << ak_x, 17'd1 << ak_y, ak_far, {3'd0, 3'd0, MY, MYY, 2'd2, 8'd0}, ACK);
            S_REG: begin
                h = header(10'd1 << rg_x, 17'd1 << rg_y, rg_far, {rg_t, 1'b0, rg_we, rg_o}, REG);
                e = 64'({rg_be, rg_far, MYY, MY});
                d = 512'(rg_d);
            end
            S_TX: begin
                h = header(tx_xm, tx_ym, tx_far, ta, tk);
                e = tk == HWQ ? hw_extra(tx[16][1:0], tx_far, tx_s) : {tx[17], tx[16]};
                d = tx[15:0];
            end
            S_HW: begin
                h = header(10'd2 << hp[2:0], row_of(wl_a[31], hp[3]), wl_a[32] != die, {21'(hb >> PORT_LG), wl_a[5:2]}, HWQ);
                e = hw_extra(wl_a[1:0], wl_a[32] != die, w_s);
                d = wl_d;
            end
            default: begin
                h = header(10'd2 << rp[2:0], row_of(l_a[o_l][29], rp[3]), l_a[o_l][30] != die, '0, REQ);
                e = 64'({l_a[o_l][30] != die, 7'd0, 2'd0, 2'd3, 17'd1 << MY_Y, 10'd1});
                d[{rp[2:0], 6'd0} +: 64] = {1'b1, 2'd0, 15'd0, 3'd0, l_gen[o_l], 4'(o_l), 6'd0, 4'd0, 21'(rb >> PORT_LG), l_a[o_l][3:0]};
            end
        endcase
    end
    assign si_valid = o_v;
    assign si_d     = {h, e, d};

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */           // assertions read the reset
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n || !armed) si_valid && !si_ready |=> si_valid && $stable(si_d));
    a_events: assert property (@(posedge clk) disable iff (!rst_n || !armed) ev_take |-> ev_n != '0);
    a_lines: assert property (@(posedge clk) disable iff (!rst_n || !armed) r_hrd |-> l_busy[r_addr[6 +: NL_LG]] && !l_ask[r_addr[6 +: NL_LG]]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
