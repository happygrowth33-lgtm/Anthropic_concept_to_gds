// vec_gate: the side of the vector tile that looks at the mesh. It gives places at the targets (soc.md 5.5) to the clusters, brings the packets of all in an
// order on both planes, and takes the ACKs back to the move that waits for them.
//
//   requests  12 open fields per port, until the first word of the answer          stores, own die    4 places per port, until the ACK
//   choices   at most 3 ACKs owed per engine row before the next packet            stores, other die  48 places in the bridge, until the ACK
//
// An ACK of an engine adapter does not say its die. So packets of choices of two moves are never on their way at the same time, and the count per row is kept so
// low that none of the two adapters of a row can have more than four packets, whoever has answered.
`default_nettype none
module vec_gate
    import soc_rec_pkg::*;
    import vec_pkg::*;
#(
    parameter int          NCL     = 3,
    parameter int          CTL_X   = 0,
    parameter int          CTL_Y   = 6,
    parameter logic [16:0] ENG_Y   = 17'h0_0110,
    parameter int          HALVES  = 2,
    parameter int          PORT_LG = 4,
    parameter int          COLS_LG = 3,
    parameter int          NEAR0   = 5,
    parameter int          FAR0    = 0,
    parameter int          NEAR1   = 7,
    parameter int          FAR1    = 12
) (
    input  wire                          clk,
    input  wire                          rst_n,
    input  wire  [3:0]                   x,
    input  wire  [4:0]                   y,
    // requests of the movers; first words of their answers
    input  wire  [NCL-1:0]               q_valid,
    output logic [NCL-1:0]               q_ready,
    input  wire  [NCL-1:0]               q_half,
    input  wire  [NCL-1:0][3:0]          q_port,
    input  wire  [NCL-1:0][24:0]         q_word,
    input  wire  [NCL-1:0][3:0]          q_words,
    input  wire  [NCL-1:0][1:0]          q_conv,
    input  wire  [NCL-1:0][FLD_LG-1:0]   q_fld,
    input  wire  [NCL-1:0][RAM_LG-1:0]   q_ram,
    input  wire  [NCL-1:0]               f_valid,
    input  wire  [NCL-1:0][4:0]          f_port,
    // places for words that go out: who has room, then one word per cycle
    output logic [31:0]                  own_ok,         // {half, port}
    output logic                         far_ok,
    output logic                         cho_free,       // nobody's choices are on their way
    output logic [NCL-1:0]               cho_more,       // those of cluster c are, and one more packet may follow
    output logic [MV_LG-1:0]             cho_slot,
    input  wire  [NCL-1:0]               p_wait,
    input  wire  [NCL-1:0]               p_valid,
    output logic [NCL-1:0]               p_ready,
    input  out_t [NCL-1:0]               p_d,
    output logic [5:0]                   p_idx,
    output logic [NCL-1:0]               k_valid,        // ACK for this move
    output logic [MV_LG-1:0]             k_slot,
    input  wire  [NCL-1:0]               x_valid,        // this move was given up
    input  wire  [NCL-1:0][MV_LG-1:0]    x_slot,
    // the words
    input  wire  [NCL-1:0]               w_valid,
    output logic [NCL-1:0]               w_ready,
    input  out_t [NCL-1:0]               w_h,
    input  wire  [NCL-1:0][2047:0]       w_d,
    // events
    input  wire  [NCL-1:0]               v_valid,
    output logic [NCL-1:0]               v_ready,
    input  wire  [NCL-1:0][511:0]        v_d,
    output logic [NCL-1:0]               v_done,
    // packets of vec_ctl, they go first; ACKs that it has received
    input  wire                          c_valid,
    output logic                         c_ready,
    input  wire  [P2_W-1:0]              c_d,
    input  wire                          ak_valid,
    input  wire  [24:0]                  ak_addr,
    output logic                         e_ack,          // an ACK that nobody waits for
    output logic                         stall,          // a store waits for its place or for the mesh
    // mesh
    output logic                         mi_valid,
    input  wire                          mi_ready,
    output logic [P1_W-1:0]              mi_d,
    output logic                         si_valid,
    input  wire                          si_ready,
    output logic [P2_W-1:0]              si_d
);
    localparam int NP   = 1 << PORT_LG;
    localparam int P_LG = PORT_LG + (HALVES > 1 ? 1 : 0);
    localparam int ALL  = 1 << P_LG;                    // ports of the die
    localparam int NSRC = 3 * NCL;                      // requests, activations and choices, events
    localparam int C_LG = NCL > 1 ? $clog2(NCL) : 1;
    localparam int S_LG = $clog2(NSRC);
    localparam int NENG = $countones(ENG_Y);
    typedef struct packed {
        logic             dead;
        logic [1:0]       unit;
        logic [MV_LG-1:0] slot;
    } owner_t;
    logic [2:0] col;                                    // column of the tile, less one
    assign col = 3'(x - 4'd1);

    function automatic logic [P_LG-1:0] port_no(input logic half, input logic [3:0] p);
        return P_LG'({half, p[PORT_LG-1:0]});
    endfunction
    function automatic logic [9:0] port_xm(input logic [3:0] p);
        return 10'd2 << (p & 4'((1 << COLS_LG) - 1));
    endfunction
    function automatic logic [16:0] port_ym(input logic half, input logic [3:0] p);
        return 17'd1 << (PORT_LG > COLS_LG && 4'(p >> COLS_LG) != '0 ? (half ? FAR1 : FAR0) : (half ? NEAR1 : NEAR0));
    endfunction

    // ------------------------------------------------------------ second plane: vec_ctl first, then in turn
    logic [ALL-1:0][3:0]    rq_n;                       // open requests
    logic [NSRC-1:0]        s_ok, s_g;
    logic [S_LG-1:0]        s_last, s_i;                // who was last, who is next
    logic                   s_any, s_load;
    logic [2:0]             ev_n;
    logic [NCL-1:0][P_LG-1:0] q_no;
    logic [P2_W-1:0]        s_d;
    always_comb begin
        for (int c = 0; c < NCL; c++) begin
            q_no[c]       = port_no(q_half[c], q_port[c]);
            s_ok[c]       = q_valid[c] && rq_n[q_no[c]] != 4'(REQ_PL);
            s_ok[NCL+c]   = w_valid[c] && w_h[c].dir != DIR_STORE;
            s_ok[2*NCL+c] = v_valid[c] && ev_n != 3'(EV_PL);
        end
        s_any = 1'b0;
        s_i   = '0;
        for (int k = NSRC; k > 0; k--) begin            // the first one behind the last
            automatic int j = (int'(s_last) + k) % NSRC;
            if (s_ok[j]) {s_any, s_i} = {1'b1, S_LG'(j)};
        end
        s_g    = '0;
        s_load = !si_valid || si_ready;
        if (s_any && s_load && !c_valid) s_g[s_i] = 1'b1;
        c_ready = s_load;
        q_ready = s_g[0 +: NCL];
        v_ready = s_g[2*NCL +: NCL];
    end
    always_comb begin
        automatic logic [C_LG-1:0]  c = C_LG'(int'(s_i) % NCL);
        automatic logic [1023:0]    h = w_d[c][{w_h[c].sel[1], 10'd0} +: 1024];
        automatic logic [63:0]      f = '0;
        s_d = '0;
        if (int'(s_i) < NCL) begin
            f[F_REQ_FIELD_WORD_LSB +: F_REQ_FIELD_WORD_W]   = q_word[c];
            f[F_REQ_FIELD_WORDS_LSB +: F_REQ_FIELD_WORDS_W] = q_words[c];
            f[F_REQ_FIELD_PLACE_LSB +: F_REQ_FIELD_PLACE_W] = {q_fld[c], 2'(c), q_ram[c]};
            f[F_REQ_FIELD_VALID_LSB]                        = 1'b1;
            for (int i = 0; i < 8; i++) if (3'(i) == 3'(q_port[c] & 4'((1 << COLS_LG) - 1))) s_d[64*i +: 64] = f;
            s_d[512 + X_REQ_RXM_LSB +: X_REQ_RXM_W]     = X_REQ_RXM_W'(1) << x;
            s_d[512 + X_REQ_RYM_LSB +: X_REQ_RYM_W]     = X_REQ_RYM_W'(1) << y;
            s_d[512 + X_REQ_RKIND_LSB +: X_REQ_RKIND_W] = X_REQ_RKIND_W'(2);
            s_d[512 + X_REQ_CONV_LSB +: X_REQ_CONV_W]   = q_conv[c];
            s_d[576 +: H2_W] = header(port_xm(q_port[c]), port_ym(q_half[c], q_port[c]), 1'b0, '0, KIND_REQ);
        end else if (int'(s_i) >= 2 * NCL) begin
            s_d[511:0]       = v_d[c];
            s_d[576 +: H2_W] = header(10'd1 << CTL_X, 17'd1 << CTL_Y, 1'b0, '0, KIND_REC);
        end else if (w_h[c].dir == DIR_ACT) begin
            for (int i = 0; i < 8; i++) s_d[72*i +: 72] = {h[512 + 8*i +: 8], h[64*i +: 64]};
            s_d[576 +: H2_W] = header(10'd1, ENG_Y, w_h[c].other, 25'(w_h[c].word[16:0]), KIND_ACT);
        end else begin
            s_d[511:0]       = h[{w_h[c].sel[0], 9'd0} +: 512];
            s_d[576 +: H2_W] = header(10'd1, ENG_Y, w_h[c].other, 25'(w_h[c].word[0]), KIND_CHO);
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            si_valid <= 1'b0;
            s_last   <= '0;
        end else begin
            if (s_load) si_valid <= c_valid || s_any;
            if (s_g != '0) s_last <= s_i;
        end
    always_ff @(posedge clk) if (s_load) si_d <= c_valid ? c_d : s_d;

    // open requests: one more with a request, one less with the first word of an answer. All first words come over one plane, so at most one per cycle.
    logic                   rq_up, rq_dn;
    logic [P_LG-1:0]        rq_u, rq_d;
    always_comb begin
        rq_up = q_ready != '0;
        rq_u  = '0;
        rq_dn = f_valid != '0;
        rq_d  = '0;
        for (int c = 0; c < NCL; c++) begin
            if (q_ready[c]) rq_u |= q_no[c];
            if (f_valid[c]) rq_d |= port_no(f_port[c][4], f_port[c][3:0]);
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rq_n <= '0;
        else for (int p = 0; p < ALL; p++) rq_n[p] <= rq_n[p] + 4'(rq_up && rq_u == P_LG'(p)) - 4'(rq_dn && rq_d == P_LG'(p));

    // ------------------------------------------------------------ memory plane: stores in turn
    logic [NCL-1:0]         m_ok, m_g;
    logic [C_LG-1:0]        m_last, m_i;
    logic                   m_load;
    always_comb begin
        m_i = '0;
        for (int c = 0; c < NCL; c++) m_ok[c] = w_valid[c] && w_h[c].dir == DIR_STORE;
        for (int k = NCL; k > 0; k--) begin
            automatic int j = (int'(m_last) + k) % NCL;
            if (m_ok[j]) m_i = C_LG'(j);
        end
        m_load  = !mi_valid || mi_ready;
        m_g     = '0;
        if (m_load && m_ok != '0) m_g[m_i] = 1'b1;
        w_ready = m_g | s_g[NCL +: NCL];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            mi_valid <= 1'b0;
            m_last   <= '0;
        end else begin
            if (m_load) mi_valid <= m_ok != '0;
            if (m_g != '0) m_last <= m_i;
        end
    always_ff @(posedge clk) if (m_load)
        mi_d <= {w_h[m_i].other ? {1'b1, col, w_h[m_i].idx} : {5'b00010, col, w_h[m_i].idx[1:0]},
                 header(port_xm(w_h[m_i].port), port_ym(w_h[m_i].half, w_h[m_i].port), w_h[m_i].other, w_h[m_i].word, KIND_HWR), w_d[m_i]};

    // ------------------------------------------------------------ places
    logic [ALL-1:0][3:0]    own_b;                      // taken
    owner_t [ALL-1:0][3:0]  own_o;
    logic [FAR_PL-1:0]      far_b;
    owner_t [FAR_PL-1:0]    far_o;
    logic [5:0]             far_p;                      // the next one, they are given in turn
    logic [16:0][2:0]       cho_n;                      // ACKs owed per row
    logic                   cho_any, cho_full;
    owner_t                 cho_o;
    logic [4:0]             cho_k;                      // ACKs of a packet that have come
    logic [NCL-1:0]         p_ok;
    logic [C_LG-1:0]        p_last, p_i;
    out_t                   ps;
    logic [P_LG-1:0]        p_no;
    logic [1:0]             own_i;
    logic                   p_any;
    always_comb begin
        cho_any  = 1'b0;
        cho_full = 1'b0;
        for (int r = 0; r < 17; r++) if (ENG_Y[r]) begin
            cho_any  |= cho_n[r] != '0;
            cho_full |= cho_n[r] >= 3'(CHO_PL);
        end
        cho_free = !cho_any;
        cho_slot = cho_o.slot;
        far_ok   = !far_b[far_p];
        own_ok   = '0;
        for (int h = 0; h < HALVES; h++) for (int p = 0; p < NP; p++) own_ok[16*h + p] = own_b[h*NP + p] != '1;
        for (int c = 0; c < NCL; c++) begin
            cho_more[c] = !cho_full && !cho_o.dead && cho_o.unit == 2'(c);
            p_ok[c]     = p_valid[c];                   // the mover has looked at the lines above
        end
        p_any = p_ok != '0;
        p_i   = '0;
        for (int k = NCL; k > 0; k--) begin
            automatic int j = (int'(p_last) + k) % NCL;
            if (p_ok[j]) p_i = C_LG'(j);
        end
        p_ready = '0;
        if (p_any) p_ready[p_i] = 1'b1;
        ps    = p_d[p_i];
        p_no  = port_no(ps.half, ps.port);
        own_i = !own_b[p_no][0] ? 2'd0 : !own_b[p_no][1] ? 2'd1 : !own_b[p_no][2] ? 2'd2 : 2'd3;
        p_idx = ps.other && ps.dir == DIR_STORE ? far_p : 6'(own_i);
    end
    assign stall = p_wait != '0 || (mi_valid && !mi_ready);

    // ------------------------------------------------------------ ACKs
    logic [1:0]             ak_what;
    logic [3:0]             ak_x;
    logic [4:0]             ak_y;
    logic [7:0]             ak_place;
    logic                   ak_port, ak_own, ak_far, ak_cho, ak_ev, ak_hit;
    logic [P_LG-1:0]        ak_no;
    owner_t                 ak_o;
    logic [3:0][1:0]        ev_o;                       // whose events are on their way
    logic [1:0]             ev_w, ev_r;
    assign {ak_x, ak_y, ak_what, ak_place} = {ak_addr[A_ACK_X_LSB +: 4], ak_addr[A_ACK_Y_LSB +: 5], ak_addr[A_ACK_WHAT_LSB +: 2], ak_addr[A_ACK_PLACE_LSB +: 8]};
    always_comb begin
        ak_port = 1'b0;
        ak_no   = '0;
        for (int h = 0; h < HALVES; h++) begin          // which port is at (x, y)
            if (ak_y == 5'(h == 0 ? NEAR0 : NEAR1))                      {ak_port, ak_no} = {1'b1, port_no(h != 0, 4'(ak_x - 4'd1))};
            if (PORT_LG > COLS_LG && ak_y == 5'(h == 0 ? FAR0 : FAR1))   {ak_port, ak_no} = {1'b1, port_no(h != 0, 4'(ak_x - 4'd1) | 4'(1 << COLS_LG))};
        end
        ak_own = ak_valid && ak_what == 2'd0 && ak_port && ak_place[7:2] == {3'b010, col} && own_b[ak_no][ak_place[1:0]];
        ak_far = ak_valid && ak_what == 2'd1 && ak_place < 8'(FAR_PL) && far_b[ak_place[5:0]];
        ak_cho = ak_valid && ak_what == 2'd2 && ak_addr[A_ACK_QUEUE_LSB +: 3] == 3'd3 && ak_x == '0 && ak_y < 5'd17 && ENG_Y[ak_y] && cho_n[ak_y] != '0;
        ak_ev  = ak_valid && ak_what == 2'd2 && ak_addr[A_ACK_QUEUE_LSB +: 3] == 3'd0 && ev_n != '0;
        ak_o   = ak_cho ? cho_o : ak_far ? far_o[ak_place[5:0]] : own_o[ak_no][ak_place[1:0]];
        ak_hit = (ak_own || ak_far || (ak_cho && cho_k == 5'(NENG - 1))) && !ak_o.dead;
        for (int c = 0; c < NCL; c++) if (x_valid[c] && ak_o.unit == 2'(c) && ak_o.slot == x_slot[c]) ak_hit = 1'b0;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            own_b   <= '0;
            far_b   <= '0;
            far_p   <= '0;
            cho_n   <= '0;
            cho_k   <= '0;
            p_last  <= '0;
            k_valid <= '0;
            e_ack   <= 1'b0;
            v_done  <= '0;
            ev_n    <= '0;
            ev_w    <= '0;
            ev_r    <= '0;
        end else begin
            if (p_any) p_last <= p_i;
            if (ak_own) own_b[ak_no][ak_place[1:0]] <= 1'b0;
            if (ak_far) far_b[ak_place[5:0]]        <= 1'b0;
            if (p_any && ps.dir == DIR_STORE) begin
                if (ps.other) begin
                    far_b[far_p] <= 1'b1;
                    far_p        <= far_p == 6'(FAR_PL-1) ? '0 : far_p + 1'b1;
                end else own_b[p_no][own_i] <= 1'b1;
            end
            for (int r = 0; r < 17; r++)
                if (ENG_Y[r]) cho_n[r] <= cho_n[r] + 3'(p_any && ps.dir == DIR_CHO) - 3'(ak_cho && ak_y == 5'(r));
                else          cho_n[r] <= '0;
            if (ak_cho) cho_k <= cho_k == 5'(NENG - 1) ? '0 : cho_k + 1'b1;
            k_valid <= '0;
            v_done  <= '0;
            for (int c = 0; c < NCL; c++) begin
                if (ak_hit && ak_o.unit == 2'(c))       k_valid[c] <= 1'b1;
                if (ak_ev && ev_o[ev_r] == 2'(c))       v_done[c]  <= 1'b1;
            end
            e_ack <= ak_valid && !(ak_own || ak_far || ak_cho || ak_ev);
            ev_n  <= ev_n + 3'(v_ready != '0) - 3'(ak_ev);
            if (v_ready != '0) ev_w <= ev_w + 1'b1;
            if (ak_ev)         ev_r <= ev_r + 1'b1;
        end
    always_ff @(posedge clk) begin
        k_slot <= ak_o.slot;
        for (int c = 0; c < NCL; c++) begin
            if (v_ready[c]) ev_o[ev_w] <= 2'(c);
            if (x_valid[c]) begin                       // given up: the places stay taken, but nobody waits for them
                for (int p = 0; p < ALL; p++)
                    for (int i = 0; i < 4; i++) if (own_o[p][i].unit == 2'(c) && own_o[p][i].slot == x_slot[c]) own_o[p][i].dead <= 1'b1;
                for (int i = 0; i < FAR_PL; i++) if (far_o[i].unit == 2'(c) && far_o[i].slot == x_slot[c]) far_o[i].dead <= 1'b1;
                if (cho_o.unit == 2'(c) && cho_o.slot == x_slot[c]) cho_o.dead <= 1'b1;
            end
        end
        if (p_any) begin
            if (ps.dir == DIR_STORE && ps.other)  far_o[far_p]       <= '{dead: 1'b0, unit: 2'(p_i), slot: ps.slot};
            if (ps.dir == DIR_STORE && !ps.other) own_o[p_no][own_i] <= '{dead: 1'b0, unit: 2'(p_i), slot: ps.slot};
            if (ps.dir == DIR_CHO)              cho_o              <= '{dead: 1'b0, unit: 2'(p_i), slot: ps.slot};
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_mi: assert property (@(posedge clk) disable iff (!rst_n) mi_valid && !mi_ready |=> mi_valid && $stable(mi_d));
    a_si: assert property (@(posedge clk) disable iff (!rst_n) si_valid && !si_ready |=> si_valid && $stable(si_d));
    a_f:  assert property (@(posedge clk) disable iff (!rst_n) $onehot0(f_valid));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
