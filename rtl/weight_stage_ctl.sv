// weight_stage_ctl: weight_stage without its data: part table, stream, ring, requests to HBM. A hard macro of the layout.
//
// The 2,048 data bits stay outside, beside the tiles (weight_stage.sv): two words in front of tile A, one at the
// write port of HBM, the buffer behind HBM with its pointers. What comes from there are fill levels out of registers.
`default_nettype none
module weight_stage_ctl #(
    parameter int PART_LG = 7,                  // parts between flash request and release
    parameter int HA_W    = 20,                 // ring size, 256-byte words: 2**20 = 256 MiB per channel, half a layer of M4
    parameter int FIFO_LG = 9,                  // buffer behind HBM, 256-byte words, at least latency x rate
    parameter int XA_W    = 12,
    parameter int HM_W    = 24,                 // HBM address, 256-byte words; more than HA_W with resident parts
    parameter int TAG_W   = 4                   // name of a lot, given with its tokens
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_stage,      // 0: the stream waits for its tokens
    input  wire  [HA_W:0]       cfg_ring,       // ring space in use, at most 2**HA_W words
    input  wire  [1:0][5:0]     cfg_grps,       // [0] gate+up, [1] down: groups on this channel
    input  wire                 cfg_s32,        // 0: a scale per 16 weights, 1: per 32
    input  wire  [1:0][6:0]     cfg_units,      // inputs / 128, nine beats each; with cfg_s32 inputs / 256, 17 beats
    input  wire  [1:0][5:0]     cfg_pad,        // beats that fill the last flash page
    input  wire  [1:0]          cfg_ahead,      // see "one channel is late"; 0: every channel goes its own way

    // parts in stream order; the slot number names the part until it is released
    input  wire                 pt_valid,
    output logic                pt_ready,
    input  wire                 pt_kind,
    input  wire  [1:0]          pt_layer,       // layer number modulo 4
    output logic [PART_LG-1:0]  pt_slot,
    // the tokens of a part are there: how many, and where their activations start
    input  wire                 tk_valid,
    output logic                tk_ready,       // the slot still works on another lot
    input  wire  [PART_LG-1:0]  tk_slot,
    input  wire  [TAG_W-1:0]    tk_tag,         // comes back with the results
    input  wire  [6:0]          tk_tok,         // 0: nobody wants this part
    input  wire  [XA_W-1:0]     tk_x,
    input  wire                 tk_last,        // no further lot
    output logic                nx_valid,       // all groups are launched for the lot: the next one may come
    output logic [PART_LG-1:0]  nx_slot,
    // a resident part with one lot of tokens; held until it is taken
    input  wire                 rj_valid,
    output logic                rj_ready,
    input  wire  [TAG_W-1:0]    rj_tag,         // comes back with the results
    input  wire                 rj_kind,
    input  wire  [1:0]          rj_layer,
    input  wire  [HM_W-1:0]     rj_addr,
    input  wire  [6:0]          rj_tok,
    input  wire  [XA_W-1:0]     rj_x,

    // weights from flash, 4 lanes x 64 bytes
    input  wire                 i_valid,
    output logic                i_ready,
    output logic                ev_part,        // a part has come from flash completely
    input  wire                 ev_all,         // and now it has in all channels of the stack

    // HBM: 256-byte words, reads return in order
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HM_W-1:0]     hw_addr,
    output logic                hw_load,        // the word of i_* goes into the register at this port
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HM_W-1:0]     hr_addr,
    input  wire                 hd_valid,

    // MAC tiles: [0] A, live weights; [1] B, weights from HBM
    output logic [1:0]                sg_valid,
    input  wire  [1:0]                sg_ready,
    output logic [1:0][TAG_W:0]       sg_tag,   // {0, tk_tag} or {1, rj_tag}
    output logic [1:0][5:0]           sg_grp,
    output logic [1:0][6:0]           sg_units,
    output logic [1:0][XA_W-1:0]      sg_x,
    output logic [1:0][6:0]           sg_tok,
    output logic                      wa_put,   // the word of i_* goes to tile A
    input  wire                       wa_room,  // there is a place for it
    input  wire                       wb_pop,   // tile B took a word a cycle ago
    input  wire  [1:0]                y_room    // there is a place for the results of one more group
);
    localparam int NP = 1 << PART_LG;
    typedef logic [PART_LG-1:0] slot_t;
    typedef logic [HA_W:0]      ptr_t;          // one bit more than the address: full and empty differ

    function automatic logic [9:0] beats_of(input logic [6:0] units);      // below 1,024: 14,464 or 15,360 inputs
        return (cfg_s32 ? {units[5:0], 4'b0000} : {units, 3'b000}) + 10'(units);
    endfunction

    // --------------------------------------------------------------- part table
    logic [NP-1:0]           p_kind, p_rdy;
    logic [NP-1:0]           p_last, p_nil;     // the lot is the last one; it is empty
    logic [NP-1:0]           p_str;             // all groups have come from flash
    logic [NP-1:0][1:0]      p_layer;
    logic [NP-1:0][TAG_W-1:0] p_tag;
    logic [NP-1:0][6:0]      p_tok;
    logic [NP-1:0][XA_W-1:0] p_x;
    logic [NP-1:0][5:0]      p_st, p_rp;        // groups this lot needs from the ring, groups fetched
    ptr_t [NP-1:0]           p_ra;              // ring address of the next group to fetch
    ptr_t [NP-1:0]           p_base, p_end;     // ring space of the part
    logic [PART_LG:0]        a_ptr, s_ptr, f_ptr;   // allocate, stream, free
    slot_t                   s_i, f_i;
    logic                    pt_go;
    assign pt_slot  = a_ptr[PART_LG-1:0];
    assign pt_go    = pt_valid && pt_ready;
    // From a register, because it opens every entry of the table: a slot given back counts one cycle later.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pt_ready <= 1'b1;
        else        pt_ready <= (a_ptr - f_ptr) + (PART_LG+1)'(pt_go) != (PART_LG+1)'(NP);
    assign s_i      = s_ptr[PART_LG-1:0];
    assign f_i      = f_ptr[PART_LG-1:0];

    // -------------------------------------------------------------- stream side
    typedef enum logic [2:0] {S_NEXT, S_PICK, S_LIVE, S_STORE, S_BOTH, S_DROP, S_PAD} sst_t;
    sst_t       ss;
    logic       s_kind, s_end, s_last, live_req, live_go;
    logic       s_more, s_nil, s_ring, s_tile;  // further lots follow, nobody wants it; this group goes to the ring, to tile A
    logic [5:0] s_grp;
    logic [9:0] s_beats, s_cnt;
    ptr_t       ring_wp, ring_rp;
    logic       ring_room, i_take, s_rdy, w_hold, s_adv, tk_go, far;
    assign tk_ready  = !p_rdy[tk_slot];
    assign tk_go     = tk_valid && tk_ready;
    assign s_kind    = p_kind[s_i];
    assign s_last    = s_grp == cfg_grps[s_kind] - 1'b1;
    assign live_req  = ss == S_PICK && s_rdy && !s_nil && (!s_more || ring_room);
    assign s_ring    = ss == S_STORE || ss == S_BOTH;
    assign s_tile    = ss == S_LIVE || ss == S_BOTH;
    assign i_take    = i_valid && i_ready;
    assign s_end     = i_take && s_cnt == 10'd1;
    assign s_adv     = s_end && (ss == S_PAD || (s_last && cfg_pad[s_kind] == '0));

    always_comb
        unique case (ss)
            S_LIVE:  i_ready = wa_room;
            S_STORE: i_ready = (!hw_valid || hw_ready) && !w_hold;
            S_BOTH:  i_ready = (!hw_valid || hw_ready) && wa_room;
            S_DROP,
            S_PAD:   i_ready = 1'b1;
            default: i_ready = 1'b0;
        endcase

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ss      <= S_NEXT;
            s_ptr   <= '0;
            s_grp   <= '0;
            s_rdy   <= 1'b0;
            ring_wp <= '0;
            ev_part <= 1'b0;
        end else begin
            s_rdy <= p_rdy[s_i] && ss != S_NEXT;
            if (s_adv) s_ptr <= s_ptr + 1'b1;
            ev_part <= s_adv;
            case (ss)
                S_NEXT:  if (s_ptr != a_ptr) ss <= S_PICK;
                S_PICK:  if (live_go) begin
                             ss <= s_more ? S_BOTH : S_LIVE;
                             if (s_more) ring_wp <= ring_wp + ptr_t'(s_beats);
                         end else if (s_rdy && s_nil) ss <= S_DROP;
                         else if (!s_rdy && !p_rdy[s_i] && cfg_stage && ring_room && !far) begin
                             ss      <= S_STORE;
                             ring_wp <= ring_wp + ptr_t'(s_beats);
                         end
                S_LIVE, S_STORE, S_BOTH, S_DROP:
                         if (s_end) begin
                             s_grp <= s_last ? '0 : s_grp + 1'b1;
                             if (!s_last)                     ss <= S_PICK;
                             else if (cfg_pad[s_kind] != '0)  ss <= S_PAD;
                             else                             ss <= S_NEXT;
                         end
                default: if (s_end) ss <= S_NEXT;       // S_PAD
            endcase
        end
    always_ff @(posedge clk) begin
        ring_room <= ss == S_PICK && (ring_wp - ring_rp) + ptr_t'(s_beats) <= cfg_ring;     // so it counts from the second cycle of S_PICK
        s_more <= !p_last[s_i];                 // these two count only together with s_rdy
        s_nil  <= p_nil[s_i];
        if (ss == S_NEXT) s_beats <= beats_of(cfg_units[s_kind]);
        if (ss == S_PICK)       s_cnt <= s_beats;
        else if (s_end)         s_cnt <= 10'(cfg_pad[s_kind]);
        else if (i_take)        s_cnt <= s_cnt - 1'b1;
    end

    // ------------------------------------------------------- one channel is late
    // The tokens of a part come when all channels have the results of the part before it, or when the lots that hold the places for them are done in all channels.
    // So a channel that is ahead of the others finds no tokens. If it put the parts of the layer in work into the ring then, they would cost the port of HBM and
    // tile B, the lots would end later, the next tokens would come later still, and a delay of some microseconds would grow until the layer is over. Therefore a part of
    // this layer goes into the ring only if fewer than cfg_ahead parts before it are missing in the slowest channel; else the stream waits for the tokens or for that channel.
    // The slowest channel never waits here, and nobody waits for the stream of another one: what the older parts need lies in the tiles and the rings already.
    // Parts of later layers have no tokens in any channel, they go into the ring as fast as they come.
    logic [1:0] run;                            // layer of the last tokens, that is the one in work
    slot_t      t_i;
    logic       t_go;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            t_go <= 1'b0;
            run  <= '1;                         // the first layer has the number 0
        end else begin
            t_go <= tk_go;
            if (t_go) run <= p_layer[t_i];
        end
    always_ff @(posedge clk) if (tk_go) t_i <= tk_slot;
    // parts that have come here and not everywhere: at most those that a channel knows, and the places for commands
    weight_stage_far #(.W(PART_LG+1)) u_far (.clk, .rst_n, .cfg_ahead, .ev_part, .ev_all, .runs(p_layer[s_i] == run), .far);

    // ----------------------------------------------------------- writes to HBM
    logic [HA_W-1:0] hw_next;
    logic            hw_last;                   // the word at the port ends its group
    assign hw_load = s_ring && i_take;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            hw_valid <= 1'b0;
            hw_next  <= '0;
        end else begin
            if (!hw_valid || hw_ready) hw_valid <= s_ring && i_take;
            if (s_ring && i_take) hw_next <= hw_next + 1'b1;
        end
    always_ff @(posedge clk)
        if (s_ring && i_take) begin
            hw_addr <= HM_W'(hw_next);
            hw_last <= s_cnt == 10'd1;
        end

    // ------------------------------ fetch back: the oldest part that can be used
    typedef enum logic [1:0] {R_LOOK, R_PICK, R_LOAD, R_READ} rst_t;
    rst_t                rs;
    logic [NP-1:0]       want, want_hi;
    slot_t               r_i;
    logic                r_any, r_job;          // a group from the ring; none there, but a resident part waits
    logic [1:0]          r_lay;
    logic [5:0]          j_grp;                 // the job's next group and its address
    logic [HM_W-1:0]     j_ra, j_at;
    ptr_t                r_ra;                  // ring address of the group
    logic                j_last;
    logic [9:0]          r_beats, r_cnt;
    logic                r_last, r_wait;        // the last word is next; it may be the one that waits at the write port
    logic                hr_take, rq_room, rq_push;
    logic [FIFO_LG:0]    f_res;                 // words asked for that tile B has not taken yet
    assign hr_valid = rs == R_READ && !f_res[FIFO_LG] && !(r_last && r_wait);       // every word asked for has a place
    assign hr_take  = hr_valid && hr_ready;
    always_ff @(posedge clk) begin
        for (int i = 0; i < NP; i++) want[i] <= p_rdy[i] && !p_nil[i] && p_st[i] != p_rp[i];
        if (rs == R_LOOK) begin
            r_any <= |want;
            r_job <= want == '0 && rj_valid;
            r_i   <= '0;
            for (int i = NP-1; i >= 0; i--) if (|want_hi ? want_hi[i] : want[i]) r_i <= slot_t'(i);
        end
        if (rs == R_PICK) begin
            r_beats <= beats_of(cfg_units[r_job ? rj_kind : p_kind[r_i]]);
            r_lay   <= r_job ? rj_layer : p_layer[r_i];
            r_ra    <= p_ra[r_i];
        end
        // A group counts as stored when its last word enters the register at the write port, all others are in HBM by then
        r_wait <= hw_valid && !hw_ready && (rs == R_LOAD ? hw_last : r_wait);
        if (rs == R_LOAD)     r_last <= 1'b0;
        else if (hr_take)     r_last <= r_cnt == 10'd2;
        if (rs == R_LOAD)  begin
            r_cnt   <= r_beats;
            hr_addr <= r_job ? j_at : HM_W'(r_ra[HA_W-1:0]);
        end else if (hr_take) begin
            r_cnt   <= r_cnt - 1'b1;
            hr_addr <= r_job ? hr_addr + 1'b1 : HM_W'(HA_W'(hr_addr[HA_W-1:0] + 1'b1));     // the ring wraps
        end
        if (rq_push && r_job) j_ra <= j_at + HM_W'(r_beats);
    end
    always_comb for (int i = 0; i < NP; i++) want_hi[i] = want[i] && slot_t'(i) >= f_i;
    assign rq_push  = rs == R_LOAD && rq_room;
    assign j_at     = j_grp == '0 ? rj_addr : j_ra;
    assign j_last   = j_grp == cfg_grps[rj_kind] - 1'b1;
    assign rj_ready = rq_push && r_job && j_last;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                j_grp <= '0;
        else if (rq_push && r_job) j_grp <= j_last ? '0 : j_grp + 1'b1;
    always_ff @(posedge clk) w_hold <= hr_valid && r_lay != p_layer[s_i];
    // The counters behind "want" take a cycle to follow a fetch, so look twice before the next one.
    logic settle;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rs     <= R_LOOK;
            settle <= 1'b0;
        end else begin
            settle <= 1'b0;
            case (rs)
                R_LOOK:  if (!settle) rs <= R_PICK;
                R_PICK:  rs <= r_any || r_job ? R_LOAD : R_LOOK;
                R_LOAD:  if (rq_push) rs <= R_READ;
                default: if (hr_take && r_last) begin
                             rs     <= R_LOOK;
                             settle <= 1'b1;
                         end
            endcase
        end

    // ------------------------------------------------- a lot is done, the next may come
    // Look, act, then two cycles until the table shows it.
    logic [NP-1:0] done;
    logic [1:0]    lc;
    logic          d_any, turn;
    slot_t         d_i;
    assign turn = lc == 2'd1 && d_any;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            lc       <= '0;
            d_any    <= 1'b0;
            nx_valid <= 1'b0;
        end else begin
            lc       <= lc + 1'b1;
            if (lc == 2'd0) d_any <= |done;
            nx_valid <= turn;
        end
    always_ff @(posedge clk) begin
        for (int i = 0; i < NP; i++) done[i] <= p_rdy[i] && !p_last[i] && p_str[i] && p_st[i] == p_rp[i];
        if (lc == 2'd0) begin
            d_i <= '0;
            for (int i = NP-1; i >= 0; i--) if (done[i]) d_i <= slot_t'(i);
        end
        if (turn) nx_slot <= d_i;
    end

    // ------------------------------------------------------------ table updates
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_ptr  <= '0;
            p_rdy  <= '0;
            p_last <= '0;
            p_str  <= '0;
            p_st   <= '0;
            p_rp   <= '0;
        end else begin
            if (pt_go) begin
                a_ptr           <= a_ptr + 1'b1;
                p_rdy[pt_slot]  <= 1'b0;
                p_last[pt_slot] <= 1'b0;
                p_str[pt_slot]  <= 1'b0;
                p_st[pt_slot]   <= '0;                  // here and not when the stream arrives: tokens may be earlier,
                p_rp[pt_slot]   <= '0;                  // and a part nobody wants leaves groups that were never fetched
            end
            if (tk_go) begin
                p_rdy[tk_slot]  <= 1'b1;
                p_last[tk_slot] <= tk_last;
            end
            if (ss == S_STORE && s_end) p_st[s_i] <= p_st[s_i] + 1'b1;
            if (s_end && s_last && ss != S_PAD) p_str[s_i] <= 1'b1;
            if (rq_push && !r_job) p_rp[r_i] <= p_rp[r_i] + 1'b1;
            if (turn) begin                         // later lots find every group in the ring
                p_rdy[d_i] <= 1'b0;
                p_st[d_i]  <= cfg_grps[p_kind[d_i]];
                p_rp[d_i]  <= '0;
            end
        end
    always_ff @(posedge clk) begin
        if (pt_go) begin
            p_kind[pt_slot]  <= pt_kind;
            p_layer[pt_slot] <= pt_layer;
        end
        if (tk_go) begin
            p_tag[tk_slot] <= tk_tag;
            p_tok[tk_slot] <= tk_tok;
            p_x[tk_slot]   <= tk_x;
            p_nil[tk_slot] <= tk_tok == '0;
        end
        if (ss == S_NEXT && s_ptr != a_ptr) begin
            p_ra[s_i]   <= ring_wp;
            p_base[s_i] <= ring_wp;
        end
        if (s_end && s_last && ss != S_PAD) p_end[s_i] <= ring_wp;
        if (rq_push && !r_job) p_ra[r_i] <= r_ra + ptr_t'(r_beats);
        if (turn) p_ra[d_i] <= p_base[d_i];
    end

    // Ring space is given back in stream order, and only after every fetch that
    // was under way has returned: a new write must not overtake an old read.
    logic [HA_W:0] n_req, n_ret, snap_n, gone;
    ptr_t          snap_p;
    logic          fr_wait, fr_pop;
    assign gone = n_ret - snap_n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            f_ptr   <= '0;
            ring_rp <= '0;
            fr_wait <= 1'b0;
            fr_pop  <= 1'b0;
            n_req   <= '0;
            n_ret   <= '0;
        end else begin
            if (rq_push) n_req <= n_req + ptr_t'(r_beats);
            n_ret <= n_ret + ptr_t'(hd_valid);
            if (!fr_wait) begin
                fr_wait <= f_ptr != s_ptr;
                fr_pop  <= f_ptr != s_ptr && p_last[f_i] && (p_nil[f_i] || p_st[f_i] == p_rp[f_i]) && !rq_push;
            end else if (!gone[HA_W]) begin
                ring_rp <= snap_p;
                f_ptr   <= f_ptr + (PART_LG+1)'(fr_pop);
                fr_wait <= 1'b0;
            end
        end
    always_ff @(posedge clk)
        if (!fr_wait) begin
            snap_n <= n_req;
            snap_p <= !p_last[f_i] ? p_base[f_i] : p_nil[f_i] ? p_end[f_i] : p_ra[f_i];
        end

    // ----------------------------------------------------------- replay buffer
    localparam int DW = TAG_W + 1 + 6 + 1 + 7 + XA_W;
    logic [3:0][DW-1:0] rq;                     // groups on their way back
    logic [1:0]         rq_wp, rq_rp;
    logic [2:0]         rq_n;
    logic [DW-1:0]      rq_o;
    logic               rq_pop, o_kind;
    logic [TAG_W:0]     o_tag;
    logic [5:0]         o_grp;
    logic [6:0]         o_tok;
    logic [XA_W-1:0]    o_x;
    logic               rep_ok;
    assign rep_ok  = rq_n != '0;
    assign rq_room = !rq_n[2];
    assign rq_o    = rq[rq_rp];
    assign {o_tag, o_grp, o_kind, o_tok, o_x} = rq_o;
    always_ff @(posedge clk)
        if (rq_push) rq[rq_wp] <= r_job ? {1'b1, rj_tag, j_grp, rj_kind, rj_tok, rj_x}
                                        : {1'b0, p_tag[r_i], p_rp[r_i], p_kind[r_i], p_tok[r_i], p_x[r_i]};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rq_wp  <= '0;
            rq_rp  <= '0;
            rq_n   <= '0;
            f_res  <= '0;
        end else begin
            if (rq_push) rq_wp <= rq_wp + 1'b1;
            if (rq_pop)  rq_rp <= rq_rp + 1'b1;
            rq_n   <= rq_n + 3'(rq_push) - 3'(rq_pop);
            f_res  <= f_res + (FIFO_LG+1)'(hr_take) - (FIFO_LG+1)'(wb_pop);
        end

    // -------------------------------------------------------------- tile sides
    typedef enum logic [1:0] {T_PICK, T_SEG, T_RUN} tst_t;
    tst_t [1:0]      ts;
    logic [1:0]      go, t_take;
    logic [1:0][9:0] t_cnt;
    assign go[0]     = ts[0] == T_PICK && live_req && y_room[0];
    assign go[1]     = ts[1] == T_PICK && rep_ok && y_room[1];
    assign live_go   = go[0];
    assign rq_pop    = go[1];
    assign t_take[0] = s_tile && i_take;            // may start while the segment is still being announced
    assign t_take[1] = wb_pop;                      // words lie ready as they come, the tile takes them only for a segment
    assign wa_put    = t_take[0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ts       <= {T_PICK, T_PICK};
            sg_valid <= '0;
        end else
            for (int t = 0; t < 2; t++) begin
                case (ts[t])
                    T_PICK:  if (go[t]) begin
                                 ts[t]       <= T_SEG;
                                 sg_valid[t] <= 1'b1;
                             end
                    T_SEG:   if (sg_ready[t]) begin
                                 ts[t]       <= T_RUN;
                                 sg_valid[t] <= 1'b0;
                             end
                    default: if (t_cnt[t] == '0) ts[t] <= T_PICK;
                endcase
            end
    always_ff @(posedge clk) begin
        if (go[0]) begin
            sg_tag[0]   <= {1'b0, p_tag[s_i]};
            sg_grp[0]   <= s_grp;
            sg_units[0] <= cfg_units[s_kind];
            sg_tok[0]   <= p_tok[s_i];
            sg_x[0]     <= p_x[s_i];
        end
        if (go[1]) begin
            sg_tag[1]   <= o_tag;
            sg_grp[1]   <= o_grp;
            sg_units[1] <= cfg_units[o_kind];
            sg_tok[1]   <= o_tok;
            sg_x[1]     <= o_x;
        end
        for (int t = 0; t < 2; t++)
            if (go[t])          t_cnt[t] <= beats_of(cfg_units[t == 0 ? s_kind : o_kind]);
            else if (t_take[t]) t_cnt[t] <= t_cnt[t] - 1'b1;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_ring: assert property (@(posedge clk) disable iff (!rst_n) (ring_wp - ring_rp) <= cfg_ring);
    a_fifo: assert property (@(posedge clk) disable iff (!rst_n) f_res <= (FIFO_LG+1)'(1 << FIFO_LG));
    a_pop:  assert property (@(posedge clk) disable iff (!rst_n) wb_pop |-> ts[1] != T_PICK && t_cnt[1] != '0);
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) tk_valid && !tk_ready |=> tk_valid && $stable({tk_slot, tk_tag, tk_tok, tk_x, tk_last}));
    a_more: assert property (@(posedge clk) disable iff (!rst_n) !(tk_valid && !tk_last && (tk_tok == '0 || !cfg_stage)));
    a_order: assert property (@(posedge clk) disable iff (!rst_n) !(hr_valid && hw_valid && hw_addr == hr_addr));    // HBM has it first
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// weight_stage_far: counts how many parts this channel is ahead of the slowest one of its stack. An answer about the last part is right three cycles after its last
// word, in time for the first group of the next part (ring_room in weight_stage_ctl takes as long).
module weight_stage_far #(parameter int W = 8) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [1:0]          cfg_ahead,      // constant; 0: never too far
    input  wire                 ev_part,        // a part has come here
    input  wire                 ev_all,         // and now it has come everywhere
    input  wire                 runs,           // the part at the head of the stream belongs to the layer in work
    output logic                far             // it must not go into the ring
);
    logic [W-1:0] lead;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            lead <= '0;
            far  <= 1'b0;
        end else begin
            lead <= lead + W'(ev_part) - W'(ev_all);
            far  <= cfg_ahead != '0 && lead >= W'(cfg_ahead) && runs;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_lead: assert property (@(posedge clk) disable iff (!rst_n) !(ev_all && lead == '0) && !(ev_part && !ev_all && lead == '1));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
