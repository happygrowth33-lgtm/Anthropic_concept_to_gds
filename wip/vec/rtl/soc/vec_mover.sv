// vec_mover: moves between the RAM of one cluster and the outside: loads (requests to the ports, answers go straight into the RAM), stores, activations, choices.
//
//   command --> check --> queue --> walker: pieces of up to 16 words --+--> request --> table of open fields <-- words of the answers
//                                   inside one block of 4 KiB          +--> 8 lanes --> place at the target --> RAM --> FIFO of 3 words --> mesh --> ACK
//
// The walker does one move after the other, but it goes on as soon as everything of a move is in a request or a lane. Up to 2**MV_LG moves are open; they are
// reported as done in the order in which they came. Every open field has a number that travels with the request and comes back with every word, so answers may
// come in any order. The words of a block all go to one port, and a port has only four places for this tile: so the lanes send in turn, each to its own port.
// A move that takes longer than time_max is given up: what still comes for it is thrown away, its places stay taken until it comes.
`default_nettype none
module vec_mover
    import soc_rec_pkg::*;
    import vec_pkg::*;
#(
    parameter int PORT_LG = 4,
    parameter int LN_LG   = 3                   // lanes for words that go out
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [31:0]         time_max,       // cycles, 0: no limit
    // command: the first eight words of a vec_move
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [255:0]        c_d,
    output logic [MV_LG:0]      open,
    output logic                e_move,         // a command that is not allowed: nothing is done
    output logic                e_time,
    // requests, one field each
    output logic                q_valid,
    input  wire                 q_ready,
    output logic                q_half,
    output logic [3:0]          q_port,
    output logic [24:0]         q_word,
    output logic [3:0]          q_words,        // less one
    output logic [1:0]          q_conv,
    output logic [FLD_LG-1:0]   q_fld,
    output logic [RAM_LG-1:0]   q_ram,
    // words of the answers: the RAM takes them in the same cycle if a_ok
    input  wire                 a_valid,
    input  wire  [FLD_LG-1:0]   a_fld,
    output logic                a_ok,
    output logic                a_lost,         // a word that nobody waits for
    output logic                f_valid,        // a request has got its first word: its place at the port is free again
    output logic [4:0]          f_port,         // {half, port}
    // place for a word that goes out: who has room (own die by {half, port}; the other die; choices: for nobody yet, or for this move of ours)
    input  wire  [31:0]         own_ok,
    input  wire                 far_ok,
    input  wire                 cho_free,
    input  wire                 cho_more,
    input  wire  [MV_LG-1:0]    cho_slot,
    output logic                p_wait,         // words wait, but no target has room
    output logic                p_valid,
    input  wire                 p_ready,
    output out_t                p_d,            // without idx
    input  wire  [5:0]          p_idx,
    // ACKs of this cluster's words; the move that is given up
    input  wire                 k_valid,
    input  wire  [MV_LG-1:0]    k_slot,
    output logic                x_valid,
    output logic [MV_LG-1:0]    x_slot,
    // RAM, data one cycle after the grant
    output logic                r_req,
    input  wire                 r_gnt,
    output logic [RAM_LG-1:0]   r_addr,
    input  wire  [2047:0]       r_data,
    // words to the mesh
    output logic                w_valid,
    input  wire                 w_ready,
    output out_t                w_h,
    output logic [2047:0]       w_d
);
    localparam int NMV = 1 << MV_LG;
    localparam int NFL = 1 << FLD_LG;
    localparam int NLN = 1 << LN_LG;
    typedef struct packed {
        logic [1:0]       dir, where, conv;
        logic             half;
        logic [30:0]      addr;
        logic [9:0]       words1;
        logic [11:0]      lines1;
        logic [23:0]      stride;
        logic [10:0]      ram, rstep;
        logic [MV_LG-1:0] slot;
    } move_t;

    // ------------------------------------------------------------ the moves in their order
    logic [MV_LG-1:0]       hp, tp;                     // oldest, next free
    logic [NMV-1:0]         all_out;                    // everything of this move has been asked for or sent
    logic [NMV-1:0][8:0]    owed;                       // fields without their last word, words without ACK
    logic                   take, pop, gone;
    logic [31:0]            age;                        // of the oldest
    logic                   dn_f, dn_w, fin_v;          // a field less, an activation has left (nobody answers it), nothing comes after this
    logic [4:0]             up_n;                       // so many more
    logic [MV_LG-1:0]       cand_s, dn_fs;
    logic                   bad_v;
    logic [MV_LG-1:0]       bad_s;
    assign take = c_valid && c_ready;
    assign pop  = open != '0 && all_out[hp] && owed[hp] == '0 && !gone;
    assign x_valid = gone;
    assign x_slot  = hp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            hp      <= '0;
            tp      <= '0;
            open    <= '0;
            all_out <= '0;
            owed    <= '0;
            gone    <= 1'b0;
            e_time  <= 1'b0;
        end else begin
            if (take) tp <= tp + 1'b1;
            if (pop)  hp <= hp + 1'b1;
            open   <= open + (MV_LG+1)'(take) - (MV_LG+1)'(pop);
            gone   <= !gone && open != '0 && !pop && time_max != '0 && age >= time_max;
            e_time <= gone;
            for (int s = 0; s < NMV; s++) begin
                owed[s] <= owed[s] + (cand_s == MV_LG'(s) ? 9'(up_n) : 9'd0) - 9'(dn_f && dn_fs == MV_LG'(s)) - 9'(k_valid && k_slot == MV_LG'(s)) - 9'(dn_w && w_h.slot == MV_LG'(s));
                if ((fin_v && cand_s == MV_LG'(s)) || (bad_v && bad_s == MV_LG'(s))) all_out[s] <= 1'b1;
                if (gone && hp == MV_LG'(s)) {all_out[s], owed[s]} <= {1'b1, 9'd0};
                if (take && tp == MV_LG'(s)) {all_out[s], owed[s]} <= '0;
            end
        end
    always_ff @(posedge clk) age <= open == '0 || pop || gone ? '0 : age + 1'b1;

    // ------------------------------------------------------------ check: three cycles for the last place in the RAM
    // Loads and stores move whole words of 256 bytes, activations 128 bytes, choices 64. No line may leave the RAM; a line with conversion stays inside the code words of one block.
    move_t                  ck, qi;
    logic [3:0]             ck_t;                       // where the check stands
    logic [22:0]            ck_p;
    logic [12:0]            ck_n;                       // length of a line in units of 64 bytes
    logic [23:0]            ck_e;
    logic                   ck_bad, ck_ok, dir_mem;
    logic [4:0]             ck_w;                       // word of the block behind the line
    assign dir_mem = ck.dir == DIR_LOAD || ck.dir == DIR_STORE;
    assign c_ready = !open[MV_LG] && ck_t == '0;
    assign ck_w    = 5'(ck.addr[5:2]) + 5'(ck.words1[3:0]);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ck_t <= '0;
        else        ck_t <= {ck_t[2:0], take};
    always_ff @(posedge clk) begin
        if (take) begin
            ck.dir    <= c_d[R_VEC_MOVE_DIR_LSB +: 2];
            ck.where  <= c_d[R_VEC_MOVE_WHERE_LSB +: 2];
            ck.conv   <= c_d[R_VEC_MOVE_CONV_LSB +: 2];
            ck.half   <= c_d[R_VEC_MOVE_HALF_LSB];
            ck.addr   <= c_d[R_VEC_MOVE_ADDR_LSB +: 31];
            ck.words1 <= c_d[R_VEC_MOVE_WORDS1_LSB +: 10];
            ck.lines1 <= c_d[R_VEC_MOVE_LINES1_LSB +: 12];
            ck.stride <= c_d[R_VEC_MOVE_STRIDE_LSB +: 24];
            ck.ram    <= c_d[R_VEC_MOVE_RAM_LSB +: 11];
            ck.rstep  <= c_d[R_VEC_MOVE_RSTEP_LSB +: 11];
            ck.slot   <= tp;
        end
        ck_p <= 23'(ck.lines1) * 23'(ck.rstep);
        ck_n <= 13'(ck.words1 + 11'd1) << (ck.dir == DIR_CHO ? 0 : ck.dir == DIR_ACT ? 1 : ck.conv != '0 ? 3 : 2);
        ck_e <= 24'(ck_p) + 24'(ck.ram) + 24'(ck_n);
        ck_bad <= ck.where == 2'd3 || (dir_mem && (ck.addr[1:0] != '0 || ck.stride[1:0] != '0 || ck.ram[1:0] != '0 || ck.rstep[1:0] != '0))
               || (ck.dir == DIR_ACT && (ck.ram[0] || ck.rstep[0])) || (ck.dir != DIR_LOAD && ck.conv != '0) || (ck.dir == DIR_LOAD && ck.where != '0) || ck.conv == 2'd3
               || (ck.conv != '0 && (ck.words1 > 10'd15 || ck_w > 5'd15 || ck.addr[5:2] < (ck.conv == 2'd1 ? 4'd2 : 4'd1) || ck.stride[5:0] != '0));
    end
    assign ck_ok = !ck_bad && ck_e <= 24'd2048;
    assign bad_v = ck_t[3] && !ck_ok;
    assign bad_s = ck.slot;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) e_move <= 1'b0;
        else        e_move <= bad_v;

    // ------------------------------------------------------------ queue; it has a place for every open move
    move_t [NMV-1:0]        mq;
    logic [MV_LG-1:0]       qw, qr;
    logic [MV_LG:0]         qn;
    logic                   q_put, q_get;
    assign qi    = mq[qr];
    assign q_put = ck_t[3] && ck_ok;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            qw <= '0;
            qr <= '0;
            qn <= '0;
        end else begin
            if (q_put) qw <= qw + 1'b1;
            if (q_get) qr <= qr + 1'b1;
            qn <= qn + (MV_LG+1)'(q_put) - (MV_LG+1)'(q_get);
        end
    always_ff @(posedge clk) if (q_put) mq[qw] <= ck;

    // ------------------------------------------------------------ walker
    move_t                  m;
    logic                   run, second, cand_v, cand_go, cand_last, step, last_piece, last_line;
    logic [11:0]            line;
    logic [30:0]            la, ca, cand_a;             // first unit of the line, unit now
    logic [10:0]            lr, cr, cand_r;             // the same in the RAM
    logic [10:0]            wl;                         // words left in the line
    logic [4:0]             room, n;
    logic [1:0]             cand_dir;
    logic                   cand_far;
    logic [3:0]             cand_n1, cand_p;
    logic [1:0]             cand_c;
    logic                   cand_h;
    assign room       = m.conv != '0 ? 5'd8 : m.dir[1] ? 5'd16 : 5'd16 - 5'(ca[5:2]);
    assign n          = wl < 11'(room) ? wl[4:0] : room;
    assign last_piece = wl == 11'(n);
    assign last_line  = line == m.lines1;
    assign step       = run && (!cand_v || cand_go);
    assign q_get      = qn != '0 && (!run || (step && last_piece && last_line && !(m.where == 2'd2 && !second)));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            run    <= 1'b0;
            cand_v <= 1'b0;
            second <= 1'b0;
        end else begin
            if (q_get) run <= 1'b1;
            else if ((step && last_piece && last_line && !(m.where == 2'd2 && !second)) || (gone && m.slot == hp)) run <= 1'b0;
            if (step)         second <= m.where == 2'd2 && !second;
            if (q_get)        second <= 1'b0;
            if (step)         cand_v <= !(gone && m.slot == hp);
            else if (cand_go || (gone && cand_s == hp)) cand_v <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (step) begin
            cand_a    <= ca;
            cand_r    <= cr;
            cand_dir  <= m.dir;
            cand_far  <= m.where == 2'd1 || second;
            cand_n1   <= 4'(n - 5'd1);
            cand_c    <= m.conv;
            cand_s    <= m.slot;
            cand_h    <= m.half;
            cand_p    <= port_of(ca[30:6], PORT_LG);
            cand_last <= last_piece && last_line && !(m.where == 2'd2 && !second);
        end
        if (q_get) begin                                // the first line of the next move
            m    <= qi;
            line <= '0;
            {la, ca} <= {qi.addr, qi.addr};
            {lr, cr} <= {qi.ram, qi.ram};
            wl   <= 11'(qi.words1) + 11'd1;
        end else if (step && !(m.where == 2'd2 && !second)) begin       // both dies: every piece twice
            if (last_piece) begin
                line <= line + 1'b1;
                la   <= la + 31'(m.stride);
                ca   <= la + 31'(m.stride);
                lr   <= lr + m.rstep;
                cr   <= lr + m.rstep;
                wl   <= 11'(m.words1) + 11'd1;
            end else begin
                ca   <= ca + (m.dir == DIR_ACT ? 31'(n) : m.dir == DIR_CHO ? 31'd0 : 31'({n, 2'b00}));
                cr   <= cr + (m.dir == DIR_ACT ? 11'({n, 1'b0}) : m.dir == DIR_CHO ? 11'(n) : m.conv != '0 ? 11'({n, 3'b000}) : 11'({n, 2'b00}));
                wl   <= wl - 11'(n);
            end
        end
    end

    // ------------------------------------------------------------ requests and their fields
    typedef struct packed {
        logic             dead;                         // its move was given up
        logic             first;                        // no word has come yet
        logic [3:0]       left;                         // words after the next one
        logic [4:0]       port;
        logic [MV_LG-1:0] slot;
    } field_t;
    field_t [NFL-1:0]       fl;
    logic [NFL-1:0]         fb;                         // open
    logic [FLD_LG-1:0]      fp;                         // the next number: they are used in turn
    field_t                 fa;
    logic                   q_take, a_hit;
    assign q_valid = cand_v && cand_dir == DIR_LOAD && !fb[fp] && !gone;
    assign q_take  = q_valid && q_ready;
    assign q_half  = cand_h;
    assign q_port  = cand_p;
    assign q_word  = 25'({cand_a[30:6] >> PORT_LG, cand_a[5:2]});
    assign q_words = cand_n1;
    assign q_conv  = cand_c;
    assign q_fld   = fp;
    assign q_ram   = cand_r[10:2];
    assign fa      = fl[a_fld];
    assign a_hit   = a_valid && fb[a_fld];
    assign a_ok    = a_hit && !fa.dead;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fb      <= '0;
            fp      <= '0;
            f_valid <= 1'b0;
            a_lost  <= 1'b0;
            dn_f    <= 1'b0;
        end else begin
            if (q_take) begin
                fb[fp] <= 1'b1;
                fp     <= fp + 1'b1;
            end
            if (a_hit && fa.left == '0) fb[a_fld] <= 1'b0;
            f_valid <= a_hit && fa.first;
            a_lost  <= a_valid && !fb[a_fld];
            dn_f    <= a_hit && fa.left == '0 && !fa.dead && !(gone && fa.slot == hp);
        end
    always_ff @(posedge clk) begin
        f_port <= fa.port;
        dn_fs  <= fa.slot;
        if (a_hit) begin
            fl[a_fld].first <= 1'b0;
            fl[a_fld].left  <= fa.left - 1'b1;
        end
        for (int i = 0; i < NFL; i++) if (gone && fl[i].slot == hp) fl[i].dead <= 1'b1;
        if (q_take) fl[fp] <= '{dead: 1'b0, first: 1'b1, left: cand_c != '0 ? {cand_n1[2:0], 1'b1} : cand_n1, port: {cand_h, cand_p}, slot: cand_s};
    end

    // ------------------------------------------------------------ words that go out: lanes, place, RAM, FIFO
    typedef struct packed {
        logic [1:0]       dir;
        logic [MV_LG-1:0] slot;
        logic             other, half;
        logic [3:0]       port;
        logic [30:0]      a;                            // next word: its address, its place in the RAM
        logic [10:0]      r;
        logic [3:0]       left;                         // words after it
    } lane_t;
    lane_t [NLN-1:0]            ln;
    lane_t                      lp;
    logic [NLN-1:0]             ln_v, ln_ok;
    logic [LN_LG-1:0]           ln_f, ln_p, ln_last;    // a free lane, the one that sends, the one that sent last
    logic                       ln_cho, l_put, l_any;
    out_t [1:0]                 s1_h;                   // two words with a place wait for the RAM
    logic [1:0][RAM_LG-1:0]     s1_a;
    logic                       s1_w, s1_r;
    logic [1:0]                 s1_n;
    out_t                       s2_h;
    logic                       s2_v, p_take, w_take;
    logic [1:0]                 used;                   // places of the FIFO that are taken or promised
    always_comb begin
        ln_f   = '0;
        ln_p   = '0;
        ln_cho = 1'b0;
        for (int i = NLN-1; i >= 0; i--) begin
            if (!ln_v[i]) ln_f = LN_LG'(i);
            ln_cho  |= ln_v[i] && ln[i].dir == DIR_CHO;
            ln_ok[i] = ln_v[i] && (ln[i].dir == DIR_ACT || (ln[i].dir == DIR_CHO ? cho_free || (cho_more && cho_slot == ln[i].slot) : ln[i].other ? far_ok : own_ok[{ln[i].half, ln[i].port}]));
        end
        for (int k = NLN; k > 0; k--) if (ln_ok[LN_LG'(int'(ln_last) + k)]) ln_p = LN_LG'(int'(ln_last) + k);
    end
    assign l_put   = cand_v && cand_dir != DIR_LOAD && ln_v != '1 && !(cand_dir == DIR_CHO && ln_cho) && !gone;       // choices keep their order: one lane at a time
    assign l_any   = ln_ok != '0;
    assign lp      = ln[ln_p];
    assign p_valid = l_any && !s1_n[1] && !gone;
    assign p_wait  = ln_v != '0 && !l_any;
    assign p_take  = p_valid && p_ready;
    always_comb begin
        p_d       = '0;
        p_d.dir   = lp.dir;
        p_d.slot  = lp.slot;
        p_d.other = lp.other;
        p_d.half  = lp.half;
        p_d.port  = lp.port;
        p_d.word  = lp.dir == DIR_STORE ? 25'({lp.a[30:6] >> PORT_LG, lp.a[5:2]}) : lp.a[24:0];
        p_d.sel   = lp.r[1:0];
    end
    assign cand_go = q_take || l_put;
    assign up_n    = q_take ? 5'd1 : l_put ? 5'(cand_n1) + 5'd1 : 5'd0;
    assign fin_v   = cand_go && cand_last;
    assign r_req   = s1_n != '0 && used != 2'd3;
    assign r_addr  = s1_a[s1_r];
    assign w_take  = w_valid && w_ready;
    assign dn_w    = w_take && w_h.dir == DIR_ACT && !w_h.drop;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ln_v    <= '0;
            ln_last <= '0;
        end else begin
            for (int i = 0; i < NLN; i++)
                if (l_put && ln_f == LN_LG'(i))                                                     ln_v[i] <= 1'b1;
                else if ((p_take && ln_p == LN_LG'(i) && lp.left == '0) || (gone && ln[i].slot == hp)) ln_v[i] <= 1'b0;
            if (p_take) ln_last <= ln_p;
        end
    always_ff @(posedge clk) begin
        if (p_take) begin
            ln[ln_p].a    <= lp.a + (lp.dir == DIR_STORE ? 31'd4 : lp.dir == DIR_ACT ? 31'd1 : 31'd0);
            ln[ln_p].r    <= lp.r + (lp.dir == DIR_STORE ? 11'd4 : lp.dir == DIR_ACT ? 11'd2 : 11'd1);
            ln[ln_p].left <= lp.left - 1'b1;
        end
        if (l_put) ln[ln_f] <= '{dir: cand_dir, slot: cand_s, other: cand_far, half: cand_h, port: cand_p, a: cand_a, r: cand_r, left: cand_n1};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s1_w <= 1'b0;
            s1_r <= 1'b0;
            s1_n <= '0;
            s2_v <= 1'b0;
            used <= '0;
        end else begin
            if (p_take) s1_w <= !s1_w;
            if (r_gnt)  s1_r <= !s1_r;
            s1_n <= s1_n + 2'(p_take) - 2'(r_gnt);
            s2_v <= r_gnt;
            used <= used + 2'(r_gnt) - 2'(w_take);
        end
    function automatic out_t late(input out_t h);               // a word whose move is given up in this cycle still goes, but it does not count
        late      = h;
        late.drop = h.drop || (gone && h.slot == hp);
    endfunction
    always_ff @(posedge clk) begin
        for (int i = 0; i < 2; i++) s1_h[i] <= late(s1_h[i]);
        if (p_take) begin
            s1_h[s1_w]     <= p_d;
            s1_h[s1_w].idx <= p_idx;
            s1_a[s1_w]     <= lp.r[10:2];
        end
        s2_h <= late(s1_h[s1_r]);
    end
    logic [2:0][2047:0]     fd;
    out_t [2:0]             fh;
    logic [1:0]             fwp, frp, fn;
    assign w_valid = fn != '0;
    assign w_h     = fh[frp];
    assign w_d     = fd[frp];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fwp <= '0;
            frp <= '0;
            fn  <= '0;
        end else begin
            if (s2_v)   fwp <= fwp == 2'd2 ? '0 : fwp + 1'b1;
            if (w_take) frp <= frp == 2'd2 ? '0 : frp + 1'b1;
            fn <= fn + 2'(s2_v) - 2'(w_take);
        end
    always_ff @(posedge clk) begin
        for (int i = 0; i < 3; i++) fh[i] <= late(fh[i]);
        if (s2_v) begin
            fd[fwp] <= r_data;
            fh[fwp] <= late(s2_h);
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_owed:  assert property (@(posedge clk) disable iff (!rst_n) dn_f |-> owed[dn_fs] != '0);
    a_kowed: assert property (@(posedge clk) disable iff (!rst_n) k_valid |-> owed[k_slot] != '0);
    a_room:  assert property (@(posedge clk) disable iff (!rst_n) s2_v |-> fn != 2'd3);
    a_queue: assert property (@(posedge clk) disable iff (!rst_n) q_put |-> !qn[MV_LG]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
