// Stand-in for eng_adapter, to test the bench before the circuit is there: written from docs/design/soc.md with queues, not a circuit. +bad=n plants a fault, one of BAD in test_eng.py.
`default_nettype none
module eng_adapter import eng_pkg::*, soc_rec_pkg::*; #(
    parameter int NCH = 2, parameter int HA_W = 13, parameter int PORT_LG = 1, parameter int COL_LG = 1, parameter int VEC_Y = 3, parameter int CTL_X = 0, parameter int CTL_Y = 3,
    parameter logic [3:0][4:0] ROW_Y = '0,      // rows of the ports: {half 1 far, half 1 near, half 0 far, half 0 near}
    parameter int LOW = 2, parameter int HALF = 0, parameter int VT = 1, parameter int DIE = 0
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [3:0]          my_x,
    input  wire  [4:0]          my_y,
    input  wire                 my_die, my_half,
    input  wire  [NCH-1:0]      links_up,
    output logic                si_valid,
    input  wire                 si_ready,
    output logic [633:0]        si_d,
    input  wire                 so_valid,
    output logic                so_ready,
    input  wire  [633:0]        so_d,
    output logic [E_W:0]        cfg_nf, cfg_nr,
    output logic [G_W-1:0]      cfg_first,
    output logic [K_W-1:0]      cfg_ktop,
    output logic                cfg_s32,
    output logic [1:0][5:0]     cfg_grps,
    output logic [1:0][6:0]     cfg_units,
    output logic [1:0][5:0]     cfg_pad,
    output logic [1:0][15:0]    cfg_pages,
    output logic signed [5:0]   cfg_exp_i, cfg_exp_o, cfg_exp_d,
    output logic [HA_W:0]       cfg_ring,
    output logic [HM_W-1:0]     cfg_rwords, cfg_rdown,
    output logic [1:0][NQ-1:0]  cfg_qmask,
    output logic [1:0][NS-1:0]  cfg_smask,
    output logic [1:0]          cfg_lead, cfg_ahead,
    output logic [NQ-1:0][XB_W-1:0] cfg_qa,
    output logic [NS-1:0][XB_W-1:0] cfg_sa,
    input  wire                 eng_idle,
    output logic                ly_valid,
    input  wire                 ly_ready,
    output logic [PG_W-1:0]     ly_page,
    output logic [HM_W-1:0]     ly_res,
    output logic                x_valid,
    input  wire                 x_ready,
    output logic [16:0]         x_word,
    output logic [575:0]        x_data,
    output logic                c_valid,
    input  wire                 c_ready,
    output logic [TOK_W-1:0]    c_token,
    output logic [K_W-1:0]      c_slot,
    output logic [G_W-1:0]      c_expert,
    output logic [15:0]         c_gate,
    output logic                c_last,
    input  wire                 layer_done,
    input  wire  [NCH-1:0]      o_valid,
    output logic [NCH-1:0]      o_ready,
    input  wire  [NCH-1:0][TOK_W-1:0] o_token,
    input  wire  [NCH-1:0][GD_W+1:0]  o_index,
    input  wire  [NCH-1:0]      o_last,
    input  wire  [NCH-1:0][7:0][31:0] o_data,
    input  wire  [NCH-1:0][3:0] ev_valid,
    input  wire  [NCH-1:0][3:0][26:0] ev_d,
    output logic [NCH-1:0]      cp_valid,
    input  wire  [NCH-1:0]      cp_ready,
    output logic [75:0]         cp_d,
    input  wire  [NCH-1:0]      dn_valid,
    input  wire  [NCH-1:0][7:0] dn_tag,
    input  wire  [NCH-1:0][3:0] dn_err,
    input  wire  [NCH-1:0]      er_valid,
    input  wire  [NCH-1:0][21:0] er_page,
    input  wire  [NCH-1:0][1:0] er_lane,
    input  wire  [NCH-1:0][3:0] er_code,
    output logic [24:0]         store_base
);
    localparam int YA0 = int'(ROW_Y[0]), YA1 = int'(ROW_Y[1]), YB0 = int'(ROW_Y[2]), YB1 = int'(ROW_Y[3]);
    assign {cp_valid, cp_d, store_base} = '0;
    localparam int H = 576;
    typedef logic [511:0] rec_t;
    typedef struct {rec_t r; int need, sent, open; bit all_cho;} lay_t;
    int bad;
    initial if (!$value$plusargs("bad=%d", bad)) bad = 0;
    logic [15:0]  cnt [64];
    rec_t         rq [$];                       // layers that wait
    lay_t         ly [$];                       // that have started and not ended
    logic [575:0] cho [$];
    logic [575:0] act [$];
    logic [16:0]  act_a [$];
    logic [633:0] small_q [$];                  // ACK, ADD, events
    logic [633:0] big_q [$];                    // sums
    int           big_ly [$];
    int           marks, at, gone;              // layers that have ended
    int           fill = 0;                     // choices of a token for nobody that still have to go: it closes a layer whose last mark came without a choice
    bit           here;
    // place of a sum
    function automatic int port_of(input logic [24:0] b);
        automatic logic [3:0] p = '0;
        if (PORT_LG == 4) for (int i = 6; i >= 0; i--) begin
            p = {p[2:0], 1'b0} ^ (p[3] ? (bad == 2 ? 4'd5 : 4'd3) : 4'd0) ^ 4'(b >> 4*i);
        end else for (int i = 0; i < 25; i += PORT_LG) p ^= 4'(b >> i) & 4'((1 << PORT_LG) - 1);
        return int'(p);
    endfunction
    function automatic logic [15:0] to16(input logic [31:0] x);
        automatic logic [16:0] m = {1'b0, x[30:16], 1'b0} >> 1;
        m = 17'(x[30:16]) + 17'(x[15] && (x[14:0] != '0 || x[16]) && bad != 1);
        if (m >= 17'h7F80) m = 17'h7F7F;
        return m < 17'h80 ? '0 : {x[31], m[14:0]};
    endfunction
    function automatic logic [633:0] mk(input int kind, input logic [9:0] xm, input logic [16:0] ym, input logic far, input logic [24:0] a, input logic [63:0] x, input logic [511:0] d);
        automatic logic [57:0] h = '0;
        h[HDR_XM_LSB +: HDR_XM_W] = xm; h[HDR_YM_LSB +: HDR_YM_W] = ym; h[HDR_FAR_LSB] = far; h[HDR_ADDR_LSB +: HDR_ADDR_W] = a; h[HDR_KIND_LSB +: HDR_KIND_W] = 4'(kind);
        return {h, x, d};
    endfunction
    function automatic logic [24:0] ack_a(input int queue);
        ack_a = '0;
        ack_a[A_ACK_WHAT_LSB +: 2] = 2'd2; ack_a[A_ACK_X_LSB +: 4] = my_x; ack_a[A_ACK_Y_LSB +: 5] = my_y; ack_a[A_ACK_QUEUE_LSB +: 3] = 3'(queue);
    endfunction
    logic [15:0] busy [int];                    // places of a collector on their way; {die, half, port}
    int          turn [int];
    int          owner [int][16][$];            // whose pieces
    logic [255:0] part;
    logic [NCH-1:0][1:0][255:0] gather;
    int          s_g, s_c, s_q;                 // next piece
    logic [255:0] got [NCH][$];
    logic [TOK_W-1:0] tk [NCH][$];
    logic        lst [NCH][$];
    assign so_ready = 1'b1;
    always @(posedge clk) if (!rst_n) begin
        si_valid <= 1'b0; ly_valid <= 1'b0; x_valid <= 1'b0; c_valid <= 1'b0; o_ready <= '0; marks = 0; at = 0; gone = 0; s_g = 0; s_c = 0; s_q = 0; here = 0;
        for (int i = 0; i < 64; i++) cnt[i] = '0;
    end else begin
        // ---------------- from the network
        if (so_valid) begin
            automatic logic [57:0] h = so_d[H +: 58];
            automatic logic [24:0] a = h[HDR_ADDR_LSB +: 25];
            case (int'(h[HDR_KIND_LSB +: 4]))
                KIND_ADD: cnt[a[A_ADD_COUNTER_LSB +: 6]] += 16'(a[A_ADD_VALUE_LSB +: 8]);
                KIND_ACT: begin act.push_back(so_d[575:0]); act_a.push_back(a[A_ACT_WORD_LSB +: 17]); end
                KIND_CHO: cho.push_back(so_d[575:0]);
                KIND_REC: case (int'(a[A_REC_QUEUE_LSB +: 3]))
                    0: rq.push_back(so_d[511:0]);
                    2: begin
                        automatic logic [511:0] r = so_d[511:0];
                        cfg_nf <= (E_W+1)'(r[R_ENG_CONST_NF_LSB +: 10]); cfg_nr <= (E_W+1)'(r[R_ENG_CONST_NR_LSB +: 10]); cfg_first <= G_W'(r[R_ENG_CONST_FIRST_LSB +: 11]); cfg_ktop <= K_W'(r[R_ENG_CONST_KTOP_LSB +: 5]);
                        cfg_s32 <= r[R_ENG_CONST_S32_LSB]; cfg_grps <= r[R_ENG_CONST_GRPS_LSB +: 12]; cfg_units <= r[R_ENG_CONST_UNITS_LSB +: 14]; cfg_pad <= r[R_ENG_CONST_PAD_LSB +: 12]; cfg_pages <= r[R_ENG_CONST_PAGES_LSB +: 32];
                        cfg_exp_i <= r[R_ENG_CONST_EXP_LSB +: 6]; cfg_exp_o <= r[R_ENG_CONST_EXP_LSB+6 +: 6]; cfg_exp_d <= r[R_ENG_CONST_EXP_LSB+12 +: 6]; cfg_ring <= (HA_W+1)'(r[R_ENG_CONST_RING_LSB +: 21]);
                        cfg_rwords <= r[R_ENG_CONST_RWORDS_LSB +: 24]; cfg_rdown <= r[R_ENG_CONST_RDOWN_LSB +: 24]; cfg_qmask <= r[R_ENG_CONST_QMASK_LSB +: 16]; cfg_smask <= r[R_ENG_CONST_SMASK_LSB +: 8];
                        cfg_lead <= r[R_ENG_CONST_LEAD_LSB +: 2]; cfg_ahead <= r[442 +: 2]; cfg_qa <= r[R_ENG_CONST_QA_LSB +: 80]; cfg_sa <= r[R_ENG_CONST_SA_LSB +: 40];
                        if (bad == 11) cfg_exp_o <= r[R_ENG_CONST_EXP_LSB+7 +: 6];
                        small_q.push_back(mk(KIND_ACK, 10'(1 << CTL_X), 17'(1 << CTL_Y), 1'b0, ack_a(2), '0, '0));
                    end
                    default: ;
                endcase
                KIND_ACK: if (a[A_ACK_WHAT_LSB +: 2] != 2'd2) begin
                    automatic logic die = my_die ^ (a[A_ACK_QUEUE_LSB +: 3] == 3'd1);
                    automatic int x = int'(a[A_ACK_X_LSB +: 4]), y = int'(a[A_ACK_Y_LSB +: 5]), pl = int'(a[A_ACK_PLACE_LSB +: 4]);
                    automatic int hf = HALF != 0 && (y == YB0 || y == YB1) ? 1 : 0;
                    automatic int cols = PORT_LG == 4 ? 8 : 1 << PORT_LG;
                    automatic int p = x - 1 + (PORT_LG == 4 && (hf == 0 ? y == YA1 : y == YB1) ? cols : 0);
                    automatic int k = {die, 1'(hf), 4'(p)};
                    busy[k][pl] = 1'b0;
                    while (owner[k][pl].size() != 0) begin ly[owner[k][pl][0] - gone].open--; void'(owner[k][pl].pop_front()); end
                end
                default: ;
            endcase
        end
        // ---------------- activations
        if (x_valid && x_ready) x_valid <= 1'b0;
        if (act.size() != 0 && (!x_valid || x_ready)) begin
            x_valid <= 1'b1;
            x_word  <= act_a[0];
            x_data  <= bad == 9 ? {act[0][287:0], act[0][575:288]} : act[0];
            void'(act.pop_front()); void'(act_a.pop_front());
        end
        // ---------------- layers start in order
        if (ly_valid && ly_ready) ly_valid <= 1'b0;
        if (rq.size() != 0 && (!ly_valid || ly_ready) && (links_up == '1 || bad == 19)) begin
            automatic rec_t r = rq[0];
            if (signed'(16'(cnt[r[R_ENG_LAYER_WAIT_CNT_LSB +: 6]] - r[R_ENG_LAYER_WAIT_VAL_LSB +: 16])) >= 0 || bad == 12) begin
                ly_valid <= 1'b1; ly_page <= r[R_ENG_LAYER_PAGE_LSB +: 22]; ly_res <= r[R_ENG_LAYER_RES_LSB +: 24];
                ly.push_back('{r, 0, 0, 0, 1'b0});
                void'(rq.pop_front());
                small_q.push_back(mk(KIND_ACK, 10'(1 << CTL_X), 17'(1 << CTL_Y), 1'b0, ack_a(0), '0, '0));
                if (bad == 14) small_q.push_back(mk(KIND_ACK, 10'(1 << CTL_X), 17'(1 << CTL_Y), 1'b0, ack_a(0), '0, '0));
            end
        end
        // ---------------- choices: the oldest layer that has not all of them; the last valid one is held back until the last mark has come
        if (c_valid && c_ready) c_valid <= 1'b0;
        if (fill != 0 && (!c_valid || c_ready)) begin
            c_valid <= 1'b1; c_token <= '0; c_slot <= K_W'(int'(cfg_ktop) + 1 - fill); c_expert <= '1; c_gate <= '0; c_last <= fill == 1;
            fill--;
        end else if (cho.size() != 0 && (!c_valid || c_ready)) begin
            automatic int l = -1;
            for (int i = ly.size() - 1; i >= 0; i--) if (!ly[i].all_cho) l = i;
            if (l >= 0) begin
                automatic logic [63:0] w = cho[0][64*at +: 64];
                automatic logic v = w[F_CHO_CHOICE_VALID_LSB], m = w[F_CHO_CHOICE_LAST_LSB];
                automatic logic fin = m && marks + 1 == int'(ly[l].r[R_ENG_LAYER_LASTS_LSB +: 8]) || m && bad == 7;
                automatic int e = int'(w[F_CHO_CHOICE_EXPERT_LSB +: 11]);
                if (!v && fin) fill = int'(cfg_ktop) + 1;
                if (v) begin
                    c_valid <= 1'b1; c_token <= TOK_W'(w[F_CHO_CHOICE_TOKEN_LSB +: 11]); c_slot <= K_W'(w[F_CHO_CHOICE_SLOT_LSB +: 5]); c_expert <= G_W'(e); c_gate <= w[F_CHO_CHOICE_GATE_LSB +: 16]; c_last <= fin;
                    if (v) begin
                        if (e >= int'(cfg_first) && e < int'(cfg_first) + int'(cfg_nf) + int'(cfg_nr)) here = 1;
                        if (int'(w[F_CHO_CHOICE_SLOT_LSB +: 5]) == int'(cfg_ktop)) begin ly[l].need += int'(here || bad == 15); here = 0; end
                    end
                end
                if (m) marks++;
                if (fin) begin ly[l].all_cho = 1; marks = 0; end
                if (at == 7 || cho[0][64*at+64 +: 64] == '0 || at == 6 && 0) begin
                    automatic logic [10:0] t = cho[0][F_CHO_CHOICE_TOKEN_LSB +: 11];
                    if (bad != 13 || $urandom_range(3) != 0) small_q.push_back(mk(KIND_ACK, 10'(2 << (32'(t) >> (LOW + HALF) & ((1 << VT) - 1))), 17'(1 << VEC_Y), my_die ^ (DIE != 0 && t[LOW + HALF + VT]), ack_a(3) | 25'(my_die ^ (DIE != 0 && t[LOW + HALF + VT])), '0, '0));
                    void'(cho.pop_front()); at = 0;
                end else at++;
            end
        end
        // ---------------- sums
        for (int c = 0; c < NCH; c++) begin
            if (o_valid[c] && o_ready[c]) begin
                automatic logic [127:0] b;
                for (int i = 0; i < 8; i++) b[16*i +: 16] = to16(o_data[c][i]);
                got[c].push_back({128'd0, b}); tk[c].push_back(o_token[c]); lst[c].push_back(o_last[c]);
            end
            o_ready[c] <= got[c].size() < 12;
        end
        if (got[s_c].size() >= 4 && big_q.size() < 4) begin
            automatic int T = int'(tk[s_c][0]), l = -1;
            automatic rec_t r;
            automatic logic [30:0] u;
            automatic logic [63:0] x = '0;
            automatic logic [511:0] d;
            automatic logic die, hf, l_end;
            automatic int p, k;
            for (int i = ly.size() - 1; i >= 0; i--) if (!ly[i].all_cho || ly[i].sent < ly[i].need) l = i;
            r   = ly[l].r;
            die = DIE != 0 && T[LOW + HALF + VT]; hf = HALF != 0 && T[LOW];
            u   = r[R_ENG_LAYER_SBASE_LSB +: 31] + 31'((T >> (LOW + HALF) << LOW | T & ((1 << LOW) - 1)) * int'(r[R_ENG_LAYER_SSTEP_LSB +: 16])) + (bad == 16 ? '0 : 31'(int'({my_die, my_half}) >> (1 - HALF)) * 31'(r[R_ENG_LAYER_KSTEP_LSB +: 16])) + 31'(NCH * s_g + s_c);
            p   = port_of(u[30:6]);
            k   = {die, hf, 4'(p)};
            if (!busy.exists(k)) begin busy[k] = '0; turn[k] = 0; end
            if (!busy[k][turn[k]] || u[1:0] != 0 || bad == 3) begin
                for (int i = 0; i < 4; i++) d[128*i +: 128] = got[s_c][i][127:0];
                l_end = lst[s_c][3];
                x[X_HWQ_QUARTER_LSB +: 2] = u[1:0] ^ 2'(bad == 6); x[X_HWQ_COLL_LSB +: 3] = 3'(HALF != 0 ? {my_die, my_half} : {1'b0, my_die}); x[X_HWQ_X_LSB +: 4] = my_x; x[X_HWQ_Y_LSB +: 5] = my_y; x[X_HWQ_FAR_LSB] = die ^ my_die;
                x[X_HWQ_CPLACE_LSB +: 4] = 4'(turn[k]);
                big_q.push_back(mk(KIND_HWQ, 10'(2 << (PORT_LG == 4 ? p % 8 : p)), 17'(1 << (hf ? (p >= 8 ? YB1 : YB0) : (PORT_LG == 4 && p >= 8 ? YA1 : YA0))), die ^ my_die, 25'({u[30:6] >> PORT_LG, u[5:2]}), x, d));
                owner[k][turn[k]].push_back(gone + l);
                ly[l].open++;
                if (u[1:0] == 2'd3) begin busy[k][turn[k]] = 1'b1; turn[k] = (turn[k] + 1) % 16; end
                for (int i = 0; i < 4; i++) begin void'(got[s_c].pop_front()); void'(tk[s_c].pop_front()); void'(lst[s_c].pop_front()); end
                if (s_c == NCH - 1) begin
                    s_c = 0;
                    if (l_end) begin s_g = 0; ly[l].sent++; end else s_g++;
                end else s_c++;
            end
        end
        // ---------------- end of a layer
        if (ly.size() != 0 && ly[0].all_cho && ly[0].sent == ly[0].need && (ly[0].open == 0 || bad == 4)) begin
            automatic rec_t r = ly[0].r;
            for (int f = 0; f < 2; f++) if (r[R_ENG_LAYER_ADD_VAL_LSB +: 8] != 0 && (r[R_ENG_LAYER_ADD_FAR_LSB +: 2] == 2'(f) || r[R_ENG_LAYER_ADD_FAR_LSB +: 2] == 2'd2 && (bad != 5 || f == 0)))
                small_q.push_back(mk(KIND_ADD, r[R_ENG_LAYER_ADD_XM_LSB +: 10], r[R_ENG_LAYER_ADD_YM_LSB +: 17], 1'(f), 25'({r[R_ENG_LAYER_ADD_CNT_LSB +: 6], r[R_ENG_LAYER_ADD_VAL_LSB +: 8]}), '0, '0));
            void'(ly.pop_front()); gone++;
        end
        // ---------------- to the network
        if (si_valid && si_ready || si_valid && bad == 18 && $urandom_range(20) == 0) si_valid <= 1'b0;
        if (!si_valid || si_ready) begin
            if (small_q.size() != 0 && !(small_q[0][H+HDR_KIND_LSB +: 4] == 4'(KIND_ADD) && big_q.size() != 0)) begin si_valid <= 1'b1; si_d <= small_q.pop_front(); end
            else if (big_q.size() != 0) begin si_valid <= 1'b1; si_d <= big_q.pop_front(); end
        end
    end
endmodule
`default_nettype wire
