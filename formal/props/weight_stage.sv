// weight_stage and its ring in HBM. The words are not looked at, only their places in the ring: the stream numbers its
// words by the ring pointer, one bit longer than the address, and one address A, any one, is followed in HBM.
//
//   a_first  no word is asked for while its write still waits at the port (4.1)
//   a_right  what HBM holds at A when a read of A is accepted is the word that the read wants, and no older one and no newer one
//   a_over   no write to A while a read of A is under way: HBM may do the two in any order
//
// The size of the ring: 2**HA_W words >= 2**FIFO_LG + the words of a group, else the count of the reads under way (`gone`) is ambiguous.
// Since the layout the control is a module of its own, weight_stage_ctl; the words and the buffer behind HBM are not needed here. OLD_RTL: files from before that.
// Environment: HBM takes writes and reads whenever it likes and returns the reads in order; the client names a slot
// once per lot, the first time after it has got the slot, then after nx_valid; resident parts lie behind the ring.
`default_nettype none
module ws_props #(
    parameter int PART_LG = 1, parameter int HA_W = 4, parameter int FIFO_LG = 3, parameter int XA_W = 1, parameter int HM_W = 5,
    parameter int UNITS0 = 1, parameter int UNITS1 = 1, parameter int BEATS0 = 9, parameter int BEATS1 = 9,   // inputs / 128 and words of a group, both kinds
    parameter int GRPS = 2, parameter int PADS = 1      // groups of a part, beats of padding at most
) (
    input wire                clk, rst_n, cfg_stage, cfg_s32, pt_valid, pt_ready, tk_valid, tk_last, nx_valid, rj_valid, rj_ready, rj_kind,
    input wire [HA_W:0]       cfg_ring, ring_wp, ring_rp, r_ra,
    input wire [1:0][5:0]     cfg_grps, cfg_pad,
    input wire [1:0][6:0]     cfg_units,
    input wire [PART_LG-1:0]  pt_slot, tk_slot, nx_slot,
    input wire [6:0]          tk_tok,
    input wire                hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, s_ring, i_take, r_job, loads, reads,
    input wire [HM_W-1:0]     hw_addr, hr_addr, rj_addr,
    input wire [HA_W-1:0]     hw_next,
`ifdef OLD_RTL
    input wire [FIFO_LG:0]    f_have,
`else
    input wire                wb_pop,                   // tile B took a word a cycle ago
`endif
    input wire [FIFO_LG:0]    f_res
);
    localparam int NP = 1 << PART_LG;
    logic seen, gone;                                   // reset was there; a cycle after it
    initial {seen, gone} = 2'b00;
    always_ff @(posedge clk) begin
        if (!rst_n) seen <= 1'b1;
        gone <= seen;
    end

    // ------------------------------------------------------------ environment
    localparam int C_W = 1 + 1 + HA_W + 1 + 12 + 12 + 14;
    wire  [C_W-1:0] cfg = {cfg_stage, cfg_s32, cfg_ring, cfg_grps, cfg_pad, cfg_units};
    logic [C_W-1:0] cfg_q;
    logic [NP-1:0]  asks;                               // the slot wants the tokens of its next lot
    logic [FIFO_LG:0] out;                              // reads under way in HBM
    logic           rj_q;
    logic [HM_W:0]  rj_a;
    always_ff @(posedge clk) begin
        cfg_q <= cfg;
        rj_a  <= {rj_kind, rj_addr};
    end
    wire hr_take = hr_valid && hr_ready, hw_take = hw_valid && hw_ready;
`ifndef OLD_RTL
    logic [FIFO_LG:0] f_have;                           // words in the buffer behind HBM, which lies outside of the control
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) f_have <= '0;
        else        f_have <= f_have + (FIFO_LG+1)'(hd_valid) - (FIFO_LG+1)'(wb_pop);
`endif
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            asks <= '0; out <= '0; rj_q <= 1'b0;
        end else begin
            if (pt_valid && pt_ready) asks[pt_slot] <= 1'b1;
            if (nx_valid)             asks[nx_slot] <= 1'b1;
            if (tk_valid)             asks[tk_slot] <= 1'b0;
            out  <= out + (FIFO_LG+1)'(hr_take) - (FIFO_LG+1)'(hd_valid);
            rj_q <= rj_valid && !rj_ready;
        end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (gone)  r_cfg:   assume (cfg == cfg_q);
        r_unit: assume (!cfg_s32 && cfg_units == {7'(UNITS1), 7'(UNITS0)});
        r_grps: assume (cfg_grps[0] >= 6'd1 && cfg_grps[0] <= 6'(GRPS) && cfg_grps[1] >= 6'd1 && cfg_grps[1] <= 6'(GRPS));
        r_pad:  assume (cfg_pad[0] <= 6'(PADS) && cfg_pad[1] <= 6'(PADS));
        r_ring: assume (cfg_ring <= (HA_W+1)'(1 << HA_W));
        r_tk:   assume (!tk_valid || (asks[tk_slot] && (tk_last || (tk_tok != '0 && cfg_stage))));
        r_hd:   assume (!hd_valid || out != '0);
`ifndef OLD_RTL
        r_pop:  assume (!wb_pop || f_have != '0);
`endif
        r_stay: assume (!rj_q || (rj_valid && rj_a == {rj_kind, rj_addr}));
        r_far:  assume (!rj_valid || (rj_addr >= HM_W'(1 << HA_W) && (HM_W+1)'(rj_addr) + (HM_W+1)'(GRPS * (rj_kind ? BEATS1 : BEATS0)) <= (HM_W+1)'(1 << HM_W)));
    end

    // ------------------------------------------------------------ the followed address
    typedef logic [HA_W:0] ptr_t;
    logic [HA_W-1:0]  a, a_open;
    ptr_t             s_ptr, w_ptr, r_ptr, m_ptr;       // of the next word of the stream, at the write port, wanted by the read, in HBM at A
    logic             m_v, u_v;                         // HBM has something at A; a read of A is under way
    logic [FIFO_LG:0] u_n;                              // reads that return before it
    wire              hit_r = hr_take && !r_job && hr_addr == HM_W'(a), hit_w = hw_valid && hw_addr == HM_W'(a);
    always_ff @(posedge clk) begin
        if (!rst_n) a <= a_open;
        if (s_ring && i_take) w_ptr <= s_ptr;
        if (loads)        r_ptr <= r_ra;
        else if (hr_take) r_ptr <= r_ptr + 1'b1;
        if (hit_w && hw_ready) m_ptr <= w_ptr;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s_ptr <= '0; m_v <= 1'b0; u_v <= 1'b0; u_n <= '0;
        end else begin
            if (s_ring && i_take)  s_ptr <= s_ptr + 1'b1;
            if (hit_w && hw_ready) m_v <= 1'b1;
            if (hit_r) {u_v, u_n} <= {1'b1, out - (FIFO_LG+1)'(hd_valid)};
            else if (hd_valid) begin
                if (u_n == '0) u_v <= 1'b0;
                else           u_n <= u_n - 1'b1;
            end
        end

    always @(posedge clk) if (seen && rst_n) begin
        a_first: assert (!(hr_valid && hw_valid && hr_addr == hw_addr));
        a_right: assert (!hit_r || (m_v && m_ptr == r_ptr));
        a_over:  assert (!(hit_w && u_v));
        a_ring:  assert (ptr_t'(ring_wp - ring_rp) <= cfg_ring);
        a_place: assert (f_have <= f_res && f_res <= (FIFO_LG+1)'(1 << FIFO_LG) && out == f_res - f_have);
        a_area:  assert (!hr_take || (r_job == (hr_addr >= HM_W'(1 << HA_W))));

        c_wait:  cover (reads && !hr_valid && hw_valid && hr_addr == hw_addr && !f_res[FIFO_LG]);   // the read waits for its write
        c_lap:   cover (hit_r && r_ptr[HA_W]);          // a word of the second round through the ring
        c_lot:   cover (nx_valid && f_have != '0);      // a lot is done
        c_job:   cover (hr_take && r_job);
    end
endmodule
`ifdef OLD_RTL
`define STAGE weight_stage
`else
`define STAGE weight_stage_ctl
`endif
bind `STAGE ws_props #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .XA_W(XA_W), .HM_W(HM_W),
                             .UNITS0(`UNITS0), .UNITS1(`UNITS1), .BEATS0(`BEATS0), .BEATS1(`BEATS1), .GRPS(`GRPS), .PADS(`PADS)) u_props (.*, .loads(rs == R_LOAD), .reads(rs == R_READ));

`ifndef OLD_RTL
// Helps the induction. v(x): so many words lies the place x behind the write end of the ring. What is still needed lies between
// its free end (fill) and the end of the last complete group (vb). g: groups of a part that stand in the ring completely.
module ws_help #(
    parameter int PART_LG = 1, parameter int HA_W = 4, parameter int FIFO_LG = 3, parameter int HM_W = 5,
    parameter int BEATS0 = 9, parameter int BEATS1 = 9, parameter int GRPS = 2
) (
    input wire                              clk, rst_n,
    input wire [2:0]                        s_st,                               // states of the two machines
    input wire [1:0]                        r_st,
    input wire [(1<<PART_LG)-1:0]           p_kind, p_rdy, p_last, p_nil, p_str, want, done, asks,
    input wire [(1<<PART_LG)-1:0][5:0]      p_st, p_rp,
    input wire [(1<<PART_LG)-1:0][HA_W:0]   p_ra, p_base, p_end,
    input wire [PART_LG:0]                  a_ptr, s_ptr, f_ptr,
    input wire [PART_LG-1:0]                r_i, d_i, nx_slot, pt_slot,
    input wire                              pt_valid, pt_ready, s_rdy, s_more, s_nil, s_ring, s_end, ring_room, hw_valid, hw_last,
    input wire [5:0]                        s_grp, j_grp,
    input wire [9:0]                        s_beats, s_cnt, r_beats, r_cnt,
    input wire [HA_W:0]                     ring_wp, ring_rp, cfg_ring, r_ra, snap_p, snap_n, n_req, n_ret,
    input wire [HA_W-1:0]                   hw_next,
    input wire [HM_W-1:0]                   hw_addr, hr_addr, j_ra,
    input wire                              r_any, r_job, r_last, r_wait, fr_wait, fr_pop, d_any, nx_valid,
    input wire [1:0]                        lc,
    input wire [1:0][5:0]                   cfg_grps,
    // of the checker
    input wire [HA_W:0]                     w, w_ptr, r_ptr, m_ptr,
    input wire [HA_W-1:0]                   a,
    input wire                              m_v, u_v, hit_r, rj_q,
    input wire [FIFO_LG:0]                  u_n, out,
    input wire [HM_W:0]                     rj_a
);
    localparam int NP = 1 << PART_LG;
    localparam logic [2:0] S_NEXT = 3'd0, S_PICK = 3'd1, S_LIVE = 3'd2, S_STORE = 3'd3, S_BOTH = 3'd4, S_DROP = 3'd5, S_PAD = 3'd6;
    localparam logic [1:0] R_LOOK = 2'd0, R_PICK = 2'd1, R_LOAD = 2'd2, R_READ = 2'd3;
    typedef logic [HA_W:0]   ptr_t;
    typedef logic [HA_W+8:0] sum_t;                     // wide enough for sums without a wrap
    localparam ptr_t HALF = ptr_t'(1 << HA_W);
    function automatic logic [9:0] words(input logic kind);         // of a group
        return kind ? 10'(BEATS1) : 10'(BEATS0);
    endfunction
    function automatic sum_t times(input logic [5:0] n, input logic kind);     // of n groups; as a table, which is easier for a solver than a product
        times = '0;
        for (int k = 1; k <= GRPS; k++) if (n == 6'(k)) times = kind ? sum_t'(k * BEATS1) : sum_t'(k * BEATS0);
    endfunction
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);

    logic [NP-1:0][5:0] g;
    ptr_t               u_ptr;                          // place of the followed read
    wire [PART_LG-1:0]  s_i = s_ptr[PART_LG-1:0], f_i = f_ptr[PART_LG-1:0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) g <= '0;
        else begin
            if (pt_valid && pt_ready) g[pt_slot] <= '0;
            if (s_ring && s_end)      g[s_i]     <= g[s_i] + 1'b1;
        end
    always_ff @(posedge clk) if (hit_r) u_ptr <= r_ptr;

    function automatic sum_t v(input ptr_t x, input ptr_t e);
        ptr_t y;
        y = e - x;
        return sum_t'(y);
    endfunction
    wire [9:0] sw   = words(p_kind[s_i]);                // of the group in the stream
    wire sum_t fill = v(ring_rp, ring_wp), vs = v(snap_p, ring_wp), vb = s_ring ? sum_t'(sw) : '0, vr = v(r_ra, ring_wp);
    wire ptr_t wr   = w - ptr_t'(hw_valid);             // words that HBM has got
    wire ptr_t req  = n_req - n_ret, sna = snap_n - n_ret;
    wire [PART_LG:0]    n_al = a_ptr - f_ptr, n_st = s_ptr - f_ptr;
    logic [NP-1:0]      alive, over, nowx, begun, first, whole, can, fin;
    for (genvar i = 0; i < NP; i++) begin : slot
        localparam int K = (i + 1) % NP;
        wire [PART_LG-1:0] off = PART_LG'(i) - f_i;
        assign alive[i] = (PART_LG+1)'(off) < n_al;
        assign over[i]  = (PART_LG+1)'(off) < n_st;                             // has come completely
        assign nowx[i]  = alive[i] && s_st != S_NEXT && s_i == PART_LG'(i);     // comes now
        assign begun[i] = over[i] || nowx[i];
        assign first[i] = off == '0;
        assign whole[i] = over[i] || (nowx[i] && s_st == S_PAD);
        assign can[i]   = p_rdy[i] && !p_nil[i] && p_st[i] != p_rp[i];
        assign fin[i]   = alive[i] && p_rdy[i] && !p_last[i] && p_str[i] && p_st[i] == p_rp[i];
        wire [5:0] grps = cfg_grps[p_kind[i]];
        // the end of its last complete group; its begin and the next group to be fetched lie so many groups before
        wire ptr_t en   = over[i] ? p_end[i] : ring_wp - ptr_t'(vb);
        wire sum_t ve   = v(en, ring_wp), v0 = v(p_base[i], ring_wp), vq = v(p_ra[i], ring_wp);
        wire       part = first[i] && p_last[i];                                // its place is freed group by group
        wire sum_t need = !part ? v0 : p_nil[i] ? ve : vq;
        always @(posedge clk) if (seen && rst_n) begin
            h_dead: assert (alive[i] || !p_rdy[i] || (p_last[i] && (p_nil[i] || p_st[i] == p_rp[i])));
            h_new:  assert (!alive[i] || begun[i] || {p_st[i], p_rp[i], g[i]} == '0);
            h_str:  assert (!alive[i] || p_str[i] == whole[i]);
            h_cnt:  assert (!begun[i] || (p_rp[i] <= p_st[i] && p_st[i] <= g[i] && g[i] <= grps));
            h_ra:   assert (!begun[i] || (part && p_nil[i]) || vq == ve + times(g[i] - p_rp[i], p_kind[i]));
            h_base: assert (!begun[i] || part || v0 == ve + times(g[i], p_kind[i]));
            h_rdy:  assert (!alive[i] || ((!p_last[i] || p_rdy[i]) && (p_rdy[i] || p_rp[i] == '0) && (!(p_rdy[i] && p_nil[i]) || p_last[i])));
            h_asks: assert (!(asks[i] || (nx_valid && nx_slot == PART_LG'(i))) || (alive[i] && !p_rdy[i]));
            h_some: assert (!nowx[i] || s_st == S_PAD || (s_grp < grps && (p_last[i] || g[i] == s_grp) && ((p_rdy[i] && !p_last[i]) || p_st[i] == g[i])
                                                          && (s_st != S_STORE || (p_st[i] == g[i] && g[i] == s_grp))));
            h_all:  assert (!whole[i] || ((p_last[i] ? p_st[i] == g[i] : g[i] == grps) && (p_rdy[i] || p_st[i] == grps) && p_end[i] == en));
            h_next: assert (!over[i] || p_end[i] == (off != '1 && begun[K] ? p_base[K] : ring_wp));
            h_need: assert (!begun[i] || (need <= fill && ve >= vb));
            h_keep: assert (!(fr_wait && begun[i] && !(fr_pop && first[i])) || need <= vs);
        end
    end

    always @(posedge clk) if (seen && rst_n) begin
        // stream
        h_ord:   assert (n_st <= n_al && n_al <= (PART_LG+1)'(NP) && s_st <= S_PAD && (s_st == S_NEXT || n_st != n_al));
        h_full:  assert (!pt_ready || n_al != (PART_LG+1)'(NP));                 // a register since the layout
        h_grp:   assert (!(s_st inside {S_NEXT, S_PAD}) || s_grp == '0);
        h_pick:  assert (!(s_st == S_PICK && s_rdy) || (p_rdy[s_i] && s_more == !p_last[s_i] && s_nil == p_nil[s_i]));
        h_how:   assert ((s_st != S_LIVE || (p_rdy[s_i] && p_last[s_i])) && (s_st != S_BOTH || (p_rdy[s_i] && !p_last[s_i])) && (s_st != S_DROP || (p_rdy[s_i] && p_last[s_i])));
        h_room:  assert (!(s_st == S_PICK && ring_room) || fill + sum_t'(sw) <= sum_t'(cfg_ring));
        h_beats: assert (s_st == S_NEXT || s_beats == sw);
        h_left:  assert (!(s_st inside {S_LIVE, S_STORE, S_BOTH, S_DROP}) || (s_cnt != '0 && s_cnt <= sw));
        h_w:     assert (w == ring_wp - (s_ring ? ptr_t'(s_cnt) : '0) && hw_next == w[HA_W-1:0]);
        h_port:  assert (!hw_valid || (w_ptr == w - 1'b1 && hw_addr == HM_W'(w_ptr[HA_W-1:0]) && (hw_last || (s_ring && s_cnt != sw))));
        // fetch
        h_look:  assert (r_st != R_LOOK || (want & ~can) == '0);
        h_took:  assert (r_st != R_PICK || (!(r_any && r_job) && (!r_any || can[r_i]) && (!r_job || rj_q)));
        h_load:  assert (r_st != R_LOAD || (r_job ? rj_q && r_beats == words(rj_a[HM_W]) : can[r_i] && r_ra == p_ra[r_i] && r_beats == words(p_kind[r_i])));
        h_read:  assert (r_st != R_READ || (r_beats inside {10'(BEATS0), 10'(BEATS1)} && r_cnt != '0 && r_cnt <= r_beats && r_last == (r_cnt == 10'd1)));
        h_ring:  assert (!(r_st == R_READ && !r_job) || (r_ptr == r_ra + ptr_t'(r_beats) - ptr_t'(r_cnt) && hr_addr == HM_W'(r_ptr[HA_W-1:0])
                                                         && vr <= fill && vr >= vb + sum_t'(r_beats)
                                                         && (!fr_wait || snap_n == n_req || vr <= vs)));
        h_wait:  assert (!(r_st == R_READ && !r_job && hw_valid && w == r_ra + ptr_t'(r_beats)) || r_wait);
        h_far:   assert (!(r_st == R_READ && r_job) || (hr_addr[HM_W-1:HA_W] != '0 && (HM_W+1)'(hr_addr) + (HM_W+1)'(r_cnt) <= (HM_W+1)'(1 << HM_W)));
        h_job:   assert (j_grp == '0 || (rj_q && j_grp < cfg_grps[rj_a[HM_W]] && j_ra == HM_W'(rj_a[HM_W-1:0] + (HM_W+1)'(times(j_grp, rj_a[HM_W])))));
        h_done:  assert ((lc != 2'd0 || (done & ~fin) == '0) && (!(lc == 2'd1 && d_any) || fin[d_i]));
        // free
        h_num:   assert (req == ptr_t'(out) + (r_st == R_READ ? ptr_t'(r_cnt) : '0));
        h_snap:  assert (!fr_wait || (n_st != '0 && vs <= fill && vs >= vb && sna <= req && (!fr_pop || (p_last[f_i] && (p_nil[f_i] || p_st[f_i] == p_rp[f_i])))));
        // the followed address
        h_mem:   assert (m_v ? m_ptr[HA_W-1:0] == a && ptr_t'(wr - 1'b1 - m_ptr) < HALF : wr <= ptr_t'(a) && ring_rp <= w);
        h_u:     assert (!u_v || (u_n < out && u_ptr[HA_W-1:0] == a && ptr_t'(wr - 1'b1 - u_ptr) < HALF && v(u_ptr, ring_wp) <= fill
                                  && (!fr_wait || ptr_t'(u_n) < sna || v(u_ptr, ring_wp) <= vs)));
    end
endmodule
bind `STAGE ws_help #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HM_W(HM_W), .BEATS0(`BEATS0), .BEATS1(`BEATS1), .GRPS(`GRPS)) u_help (
    .*, .s_st(3'(ss)), .r_st(2'(rs)), .asks(u_props.asks), .w(u_props.s_ptr), .w_ptr(u_props.w_ptr), .r_ptr(u_props.r_ptr), .m_ptr(u_props.m_ptr),
    .a(u_props.a), .m_v(u_props.m_v), .u_v(u_props.u_v), .hit_r(u_props.hit_r), .rj_q(u_props.rj_q), .u_n(u_props.u_n), .out(u_props.out), .rj_a(u_props.rj_a));
`endif
`default_nettype wire
