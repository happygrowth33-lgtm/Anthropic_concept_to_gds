// The sums of a stack on their way to memory: FP32 to BF16, 32 numbers of a channel to a packet of 64 bytes, a chain through all channels, and a place at the
// memory port for every word before anything of it leaves (docs/design/soc.md, 5.5 and 11.1).
`default_nettype none

// eng_sum_tap: the station of one channel. It keeps four packets, and the chain runs without a hole although no station knows what the others do:
//   have   "from here to the far end everybody has one more group", one pulse per group, towards the adapter
//   go     "send one group", away from the adapter, one station per cycle. A station sends its two beats when the pulse passes. The data come back one station per
//          cycle, so the beats of station c arrive 2 c cycles after those of station 0: one behind the other, in the order of the channels.
// The adapter sends the next go 2 NCH cycles later at the earliest, and only if it has room for the whole group.
module eng_sum_tap import eng_pkg::*; #(
    parameter int LG = 2,                       // log2 of the packets kept here
    localparam int CW = 1 + TOK_W + 256
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 last_i,         // constant: no station behind this one
    // sums of the channel, stay until ready
    input  wire                 i_valid,
    output logic                i_ready,
    input  wire  [TOK_W-1:0]    i_token,
    input  wire                 i_last,         // last ones of the token
    input  wire  [7:0][31:0]    i_data,         // FP32, quarter after quarter
    // chain
    input  wire                 have_i,
    output logic                have_o,
    input  wire                 go_i,
    output logic                go_o,
    input  wire                 d_v_i,
    input  wire  [CW-1:0]       d_i,            // {last group of the token, token, 16 numbers}
    output logic                d_v_o,
    output logic [CW-1:0]       d_o
);
    localparam int N = 1 << LG;
    // to the nearest, ties to even. An exponent field of 0 is zero, the largest number stands for everything above it.
    function automatic logic [15:0] bf16(input logic [31:0] x);
        automatic logic [15:0] y = x[31:16] + 16'(x[15] && (x[16] || x[14:0] != '0));
        if (x[30:23] == '0)      return '0;
        if (y[14:7] == 8'hFF || x[30:23] == 8'hFF) return {x[31], 15'h7F7F};
        return y;
    endfunction

    logic [LG:0]        used;                   // packets begun and not sent
    logic [1:0]         qi, r_q;                // quarter
    logic [LG-1:0]      wp, r_wp, rp;
    logic               r_v, sent, ready;
    logic [7:0][15:0]   r_d;
    logic [N-1:0][3:0][127:0]    mem;
    logic [N-1:0][TOK_W:0]       side;
    logic [LG:0]        own, beyond;               // complete packets here, groups that all others have, both not told yet
    logic               take, full, tell;
    assign i_ready = qi != '0 || !used[LG];
    assign take    = i_valid && i_ready;
    assign full    = r_v && r_q == '1;
    assign ready   = own != '0;
    assign tell    = ready && (last_i || beyond != '0);
    assign sent    = go_o;                      // the second beat leaves
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {used, qi, wp, rp, own, beyond} <= '0;
            {r_v, have_o, go_o, d_v_o}   <= '0;
        end else begin
            if (take) qi <= qi + 1'b1;
            if (take && qi == '1) wp <= wp + 1'b1;
            if (sent) rp <= rp + 1'b1;
            used   <= used + (LG+1)'(take && qi == '0) - (LG+1)'(sent);
            r_v    <= take;
            own    <= own + (LG+1)'(full) - (LG+1)'(tell);
            beyond    <= last_i ? '0 : beyond + (LG+1)'(have_i) - (LG+1)'(tell);
            have_o <= tell;
            go_o   <= go_i;
            d_v_o  <= go_i || go_o || d_v_i;
        end
    always_ff @(posedge clk) begin
        r_q  <= qi;
        r_wp <= wp;
        for (int k = 0; k < 8; k++) r_d[k] <= bf16(i_data[k]);
        if (take && qi == '1) side[wp] <= {i_last, i_token};
        if (r_v) mem[r_wp][r_q] <= r_d;
        d_o  <= go_i ? {side[rp], mem[rp][1:0]} : go_o ? {side[rp], mem[rp][3:2]} : d_i;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_go:   assert property (@(posedge clk) disable iff (!rst_n) !((go_i || go_o) && d_v_i)) else $error("eng_sum_tap: two stations in one cycle");
    a_two:  assert property (@(posedge clk) disable iff (!rst_n) !(go_i && go_o));
    a_used: assert property (@(posedge clk) disable iff (!rst_n) go_i |-> used != '0) else $error("eng_sum_tap: go without a packet");
    a_far:  assert property (@(posedge clk) disable iff (!rst_n) beyond <= (LG+1)'(N) && own <= (LG+1)'(N));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// eng_adapter_sum: the end of the chain. Beats go into a RAM; meanwhile the addresses of the token are made and each word of 256 bytes gets a place in the
// collector of its port: the next word in turn, when its last contents have been acknowledged. Two beats and a place make a packet.
module eng_adapter_sum import eng_pkg::*, eng_adapter_pkg::*, soc_rec_pkg::*; #(
    parameter int NCH     = 16,
    parameter int PORT_LG = 4,                  // ports of a half
    parameter int COL_LG  = 3,                  // ports of a row, at x = 1 upwards
    parameter logic [3:0][4:0] ROW_Y = {5'd12, 5'd7, 5'd0, 5'd5},       // rows of the ports: [{half, upper half of the port numbers}]
    parameter int LOW     = 2,                  // fields of a token number, lowest first: low bits, half, vector tile, die (soc.md section 7)
    parameter int HALF    = 1,
    parameter int VT      = 3,
    parameter int DIE     = 1,
    localparam int CW     = 1 + TOK_W + 256
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [3:0]          my_x,
    input  wire  [4:0]          my_y,
    input  wire                 my_die,
    input  wire                 my_half,
    input  wire  [GD_W:0]       cfg_gd,         // groups of a token on a channel
    // the oldest layer in work
    input  wire                 s_on,           // its choices are complete, so s_due is right
    input  wire  [TOK_W:0]      s_due,          // tokens that get a sum
    input  wire  [30:0]         s_base,
    input  wire  [15:0]         s_sstep,
    input  wire  [15:0]         s_kstep,
    output logic                s_idle,         // everything of it is stored
    input  wire                 s_next,         // pulse: the next layer
    // chain
    input  wire                 have,
    output logic                go,
    input  wire                 b_v,
    input  wire  [CW-1:0]       b_d,
    // a port has stored a word
    input  wire                 ak_v,
    input  wire                 ak_far,         // of the other die
    input  wire  [3:0]          ak_x,
    input  wire  [4:0]          ak_y,
    input  wire  [3:0]          ak_place,
    // packets
    output logic                w_valid,
    input  wire                 w_ready,
    output logic [57:0]         w_h,
    output logic [63:0]         w_e,
    output logic [511:0]        w_d,
    // observer
    output logic                ev_wait,        // a word waits for a place
    output logic                er_ack,         // an ACK for a word that is not open
    output logic                er_order        // the channels do not agree about the token
);
    localparam int N_LG = $clog2(NCH);
    localparam int B_LG = N_LG + 3;             // four groups of beats
    localparam int P_N  = 4 << PORT_LG;         // ports: {other die, half, port}
    localparam int PW   = PORT_LG + 2;

    // ------------------------------------------------------------ the chain: one go per group
    logic [2:0]        avail;
    logic [N_LG+1:0]   gap;                     // cycles until the next go may leave
    logic [B_LG:0]     free;
    logic              go_now;
    assign go_now = avail != '0 && gap == '0 && free >= (B_LG+1)'(2 * NCH);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            avail <= '0;
            gap   <= '0;
            go    <= 1'b0;
        end else begin
            avail <= avail + 3'(have) - 3'(go_now);
            gap   <= go_now ? (N_LG+2)'(2 * NCH - 1) : gap - (N_LG+2)'(gap != '0);
            go    <= go_now;
        end
    logic              re, rd_v, rd_pop;
    logic [B_LG-1:0]   wa, ra;
    logic [CW-1:0]     rd_d;
    eng_ramq #(.LG(B_LG)) u_q (.clk, .rst_n, .take(go_now), .take_n((B_LG+1)'(2 * NCH)), .free, .put(b_v), .waddr(wa), .re, .raddr(ra), .valid(rd_v), .ready(rd_pop));
    ram_1r1w #(.AW(B_LG), .DW(CW)) u_ram (.clk, .we(b_v), .waddr(wa), .wdata(b_d), .re, .raddr(ra), .rdata(rd_d));

    // ------------------------------------------------------------ tokens, as their first beat comes in
    logic              bt_first;                // the next beat is the first one of a group; of a token
    logic [N_LG:0]     bt_n;
    logic              tk_first, tk_v, tk_pop, tk_rdy;
    logic [TOK_W-1:0]  tk, b_tok, was;
    assign b_tok    = b_d[256 +: TOK_W];
    assign bt_first = bt_n == '0;
    eng_fifo #(.W(TOK_W), .LG(3)) u_tk (.clk, .rst_n, .i_valid(b_v && bt_first && tk_first), .i_ready(tk_rdy), .i_data(b_tok), .o_valid(tk_v), .o_ready(tk_pop), .o_data(tk));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            bt_n     <= '0;
            tk_first <= 1'b1;
            er_order <= 1'b0;
        end else begin
            if (b_v) bt_n <= bt_n + 1'b1;       // 2 NCH is a power of two
            if (b_v && bt_n == '1) tk_first <= b_d[CW-1];
            er_order <= b_v && !(bt_first && tk_first) && b_tok != was;
        end
    always_ff @(posedge clk) if (b_v) was <= b_tok;

    // ------------------------------------------------------------ places
    // T0: multiply  T1: add  P0: port of the word  P1: look at its collector  P2: take the word or look again
    typedef enum logic [2:0] {IDLE, T0, T1, P0, P1, P2} st_t;
    st_t               st;
    logic [P_N-1:0][15:0] busy;                 // words that are open
    logic [P_N-1:0][3:0]  nx;                   // the next one in turn
    logic [15:0]       p_busy;
    logic [3:0]        p_nx;
    logic [PW-1:0]     p_i, p_n;
    logic [TOK_W:0]    begun, done;             // tokens of this layer
    logic [TOK_W-1:0]  line;
    logic [TOK_W+15:0] prod;
    logic [17:0]       skip;                    // stack times kstep
    logic [30:0]       a;                       // address of 64 bytes
    logic [GD_W+N_LG:0] left;
    logic              t_far, t_half, one, take, g_rdy, g_v, g_pop;
    grant_t            g_d, g;
    function automatic logic [3:0] port_of(input logic [24:0] b);        // soc.md 6.1
        automatic logic [3:0] p = '0;
        if (PORT_LG == 4) for (int i = 6; i >= 0; i--) p = {p[2:0], 1'b0} ^ (p[3] ? 4'd3 : 4'd0) ^ 4'(28'(b) >> 4*i);
        else              for (int i = 0; i < 25; i++) p[i % PORT_LG] ^= b[i];
        return p;
    endfunction
    assign one    = a[1:0] != '0 || left < (GD_W+N_LG+1)'(4);            // the token does not fill this word: quarter by quarter
    assign p_n    = {t_far, t_half, PORT_LG'(port_of(a[30:6]))};
    assign take   = st == P2 && !p_busy[p_nx] && g_rdy;
    assign tk_pop = st == IDLE && tk_v && s_on && begun != s_due && !s_next;
    assign g_d    = '{last: left <= (GD_W+N_LG+1)'(one ? 1 : 4), single: one, other: p_i[PW-1], half: p_i[PW-2], port: 4'(p_i[PORT_LG-1:0]), word: 25'({a[30:6] >> PORT_LG, a[5:2]}),
                      quarter: a[1:0], place: p_nx};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) st <= IDLE;
        else case (st)
            IDLE:    if (tk_pop) st <= T0;
            T0:      st <= T1;
            T1:      st <= P0;
            P0:      st <= P1;
            P1:      st <= P2;
            default: st <= !take ? P1 : g_d.last ? IDLE : P0;
        endcase
    always_ff @(posedge clk) begin
        skip <= (DIE != 0 && my_die ? {1'b0, s_kstep, 1'b0} : '0) + (HALF != 0 && my_half ? {2'b0, s_kstep} : '0);
        if (tk_pop) begin
            line   <= TOK_W'({tk >> (LOW + HALF), tk[LOW-1:0]});
            t_half <= HALF != 0 && tk[LOW];
            t_far  <= DIE != 0 && tk[LOW + HALF + VT] != my_die;
        end
        if (st == T0) prod <= line * s_sstep;
        if (st == T1) begin
            a    <= s_base + 31'(prod) + 31'(skip);
            left <= (GD_W+N_LG+1)'(cfg_gd) << N_LG;
        end else if (take) begin
            a    <= a + (one ? 31'd1 : 31'd4);
            left <= left - (GD_W+N_LG+1)'(one ? 1 : 4);
        end
        if (st == P0) p_i <= p_n;
        p_busy <= busy[p_i];
        p_nx   <= nx[p_i];
    end
    eng_fifo #(.W($bits(grant_t)), .LG(2)) u_g (.clk, .rst_n, .i_valid(take), .i_ready(g_rdy), .i_data(g_d), .o_valid(g_v), .o_ready(g_pop), .o_data(g));

    // what comes back: row and column to the number of the port
    logic              a_v, a_hit, a_ok;
    logic [1:0]        a_row;
    logic [PW-1:0]     a_i, a_n;
    logic [3:0]        a_place;
    logic [PW+4:0]     open;
    always_comb begin
        a_hit = 1'b0;
        a_row = '0;
        // Decode only the rows that gr can select. On the small die all
        // unused entries are also zero and must not turn row 0 into half 1.
        for (int i = 0; i < 4; i++)
            if ((HALF != 0 || i < 2) && (PORT_LG > COL_LG || i%2 == 0) && ak_y == ROW_Y[i]) begin
                a_hit = 1'b1;
                a_row = 2'(i);
            end
        a_n = {ak_far, a_row[1], PORT_LG'({a_row[0], COL_LG'(ak_x - 4'd1)})};
    end
    assign a_ok = a_v && busy[a_i][a_place];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            busy   <= '0;
            nx     <= '0;
            a_v    <= 1'b0;
            open   <= '0;
            er_ack <= 1'b0;
        end else begin
            a_v    <= ak_v && a_hit;
            er_ack <= ak_v && !a_hit || a_v && !a_ok;
            if (a_ok) busy[a_i][a_place] <= 1'b0;
            if (take) begin
                busy[p_i][p_nx] <= 1'b1;
                nx[p_i]         <= p_nx + 1'b1;
            end
            open <= open + (PW+5)'(take) - (PW+5)'(a_ok);
        end
    always_ff @(posedge clk) {a_i, a_place} <= {a_n, ak_place};

    // ------------------------------------------------------------ packets
    logic              lo_v, mk;
    logic [255:0]      lo;
    logic [1:0]        k;                       // packet of the word
    logic [3:0]        gx;
    logic [1:0]        gr;
    assign mk     = lo_v && rd_v && g_v && (!w_valid || w_ready);
    assign rd_pop = rd_v && (!lo_v || mk);
    assign g_pop  = mk && (g.single || k == '1);
    assign gx     = 4'(COL_LG'(g.port)) + 4'd1;
    assign gr     = {g.half, PORT_LG > COL_LG && g.port[COL_LG]};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {lo_v, w_valid, k}  <= '0;
            {begun, done}       <= '0;
            s_idle              <= 1'b0;
        end else begin
            if (rd_pop)  lo_v <= !lo_v;
            if (mk)      k    <= g.single ? '0 : k + 1'b1;
            if (mk)      w_valid <= 1'b1;
            else if (w_ready) w_valid <= 1'b0;
            begun  <= s_next ? '0 : begun + (TOK_W+1)'(tk_pop);
            done   <= s_next ? '0 : done + (TOK_W+1)'(g_pop && g.last);
            s_idle <= s_on && !s_next && done == s_due && open == '0;
        end
    always_ff @(posedge clk) begin
        if (rd_pop && !lo_v) lo <= rd_d[255:0];
        if (mk) begin
            w_d <= {rd_d[255:0], lo};
            w_h <= '0;
            w_h[HDR_XM_LSB +: HDR_XM_W]     <= HDR_XM_W'(1) << gx;
            w_h[HDR_YM_LSB +: HDR_YM_W]     <= HDR_YM_W'(1) << ROW_Y[gr];
            w_h[HDR_FAR_LSB]                <= g.other;
            w_h[HDR_ADDR_LSB +: HDR_ADDR_W] <= g.word;
            w_h[HDR_KIND_LSB +: HDR_KIND_W] <= HDR_KIND_W'(KIND_HWQ);
            w_e <= '0;
            w_e[X_HWQ_QUARTER_LSB +: X_HWQ_QUARTER_W] <= g.quarter + k;
            w_e[X_HWQ_COLL_LSB +: X_HWQ_COLL_W]       <= {1'b0, my_die, my_half};
            w_e[X_HWQ_SINGLE_LSB]                     <= g.single;
            w_e[X_HWQ_X_LSB +: X_HWQ_X_W]             <= my_x;
            w_e[X_HWQ_Y_LSB +: X_HWQ_Y_W]             <= my_y;
            w_e[X_HWQ_FAR_LSB]                        <= g.other;
            w_e[X_HWQ_CPLACE_LSB +: X_HWQ_CPLACE_W]   <= g.place;
        end
    end
    assign ev_wait = st == P2 && p_busy[p_nx];
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_tokens: assert property (@(posedge clk) disable iff (!rst_n) b_v && bt_first && tk_first |-> tk_rdy) else $error("eng_adapter_sum: more tokens than places");
    a_stay:   assert property (@(posedge clk) disable iff (!rst_n) w_valid && !w_ready |=> w_valid && $stable({w_h, w_e, w_d}));
    a_have:   assert property (@(posedge clk) disable iff (!rst_n) !(have && avail == '1));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
