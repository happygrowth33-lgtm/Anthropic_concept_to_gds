// hbf_rd_port: one of the four AXI read ports of an HBF channel, base-die side.
//
//   AR -> s0 -> s1: ID in use? fields legal? -> cq -> directory of the plane: which buffer?
//                     \-> eq, answered without data      \-> list of that page buffer
//   page has arrived -> queue -> its list -> issuer, one beat per cycle -> page buffer -> of -> R
//
// A command that waits for its page stands in a list, one list per page buffer. The
// lists are pieces of 64 places in one RAM and are handed out when the first command
// for a buffer comes in. A page can be read by 64 single commands, and a host that
// interleaves pages over the four ports has a quarter of the buffers waiting per port:
// 2**LST_LG = buffers / 4 lists keep 16,384 single reads of a channel outstanding.
//
// Order (5.3.1 rule 5): a command whose AXI ID is still in use waits in s1 until the last
// beat of the older one is on its way out. Answers of different IDs come in any order, but the commands of a port go to
// the directory in the order in which they came: behind one that waits in s1, or that has got no page buffer yet, wait
// all younger ones of this port, also those whose page is there (rule 8, l. 2224, not kept to the letter: latency only).
// The table behind it is a pair of bits per ID, one turned by AR and one by R: the ID
// is in use while they differ. A word cannot be read in the cycle in which it is written,
// so the words are chosen such that IDs that follow each other, one by one or in steps of
// any power of two, lie in different ones.
//
// The port waits for nobody but its own commands and the page buffers they need:
// RREADY low on one port does not stop another one. ARREADY is low only while these commands fill the port, also in
// severe throttling: hbf_route never takes an offer back, and an offer counts as a command under way there.
`default_nettype none
module hbf_rd_port
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,                   // planes of the channel, 4..8
    parameter int LST_LG = PL_LG - 1,           // lists of 64 commands
    parameter int XD     = 3                    // cycles that the page buffers add to the three of a beat
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [2:0]              cfg_max_lvl,    // last read-retry stage
    input  wire                     refuse,         // severe throttling: new commands get 0x9
    output logic                    idle,           // nothing at all in here

    // AXI (table 11)
    input  wire                     ar_valid,
    output logic                    ar_ready,
    input  wire  [ID_W-1:0]         ar_id,
    input  wire  [ADDR_W-1:0]       ar_addr,
    input  wire  [7:0]              ar_len,
    input  wire  [USER_W-1:0]       ar_user,
    output logic                    r_valid,
    input  wire                     r_ready,
    output logic [ID_W-1:0]         r_id,
    output logic [511:0]            r_data,
    output logic [2:0]              r_resp,
    output logic                    r_last,
    output logic [USER_W-1:0]       r_user,

    // table of used IDs: two RAMs of 512 x 32 bits with bit enables, one read port each
    output logic                    id_re,
    output logic [ID_W-6:0]         id_raddr,
    input  wire  [31:0]             id_ar_q,
    input  wire  [31:0]             id_r_q,
    output logic                    id_ar_we,
    output logic [ID_W-6:0]         id_ar_waddr,
    output logic [31:0]             id_ar_wmask,
    output logic [31:0]             id_ar_wdata,
    output logic                    id_r_we,
    output logic [ID_W-6:0]         id_r_waddr,
    output logic [31:0]             id_r_wmask,
    output logic [31:0]             id_r_wdata,

    // question to the directory, answer three cycles after the grant, in order
    output logic                    lq_valid,
    input  wire                     lq_ready,
    output logic [PAGE_W-1:0]       lq_page,
    output logic [2:0]              lq_stage,
    output logic                    lq_batch,
    input  wire                     lr_valid,
    input  wire                     lr_ok,          // 0: no room for the page now, ask again
    input  wire                     lr_e,           // which of the two buffers of the plane

    // list RAM, 2**(LST_LG+6) x 27
    output logic                    ls_we,
    output logic [LST_LG+BEAT_W-1:0] ls_waddr,
    output logic [ID_W+2*BEAT_W:0]  ls_wdata,
    output logic                    ls_re,
    output logic [LST_LG+BEAT_W-1:0] ls_raddr,
    input  wire  [ID_W+2*BEAT_W:0]  ls_rdata,

    // state of the page buffers {plane[1:0], plane[PL_LG-1:2], entry}
    input  wire  [(2<<PL_LG)-1:0]   pgo,            // the whole page is there, or none is wanted

    // read of a beat, data 3 + XD cycles after the grant (bq_* out of a skid buffer, see the issuer)
    output logic                    bq_valid,
    input  wire                     bq_ready,
    output logic [PL_LG:0]          bq_b,
    output logic [BEAT_W-1:0]       bq_beat,
    output logic                    bq_last,        // last beat of the command
    input  wire  [511:0]            bd_data,
    input  wire  [1:0]              bd_st,          // W_*
    input  wire  [2:0]              bd_lvl,         // retry stage the page was sensed with
    input  wire                     bd_over,        // read count of the block above the threshold; see bd_err
    input  wire  [1:0]              bd_err,         // not from the array: 1 retired block, 3 blank block, 2 unfinished
                                                    // write, and with bd_over = 1 pieces with W_OK are there
    input  wire                     bd_dead         // below the last stage: a word of the page failed, so all of it has to be read
                                                    // again; at the last one: the block was given up because of this page
);
    localparam int B_LG  = PL_LG + 1;           // page buffers of the channel
    localparam int NB    = 1 << B_LG;
    localparam int NL    = 1 << LST_LG;
    localparam int IT_LG = ID_W - 5;            // words of the ID table
    localparam int CQ_LG = 3;                   // a command stays in cq for six cycles at full speed
    localparam int OF_N  = 4 + XD;              // answers under way between issue and RREADY: one beat per cycle
    localparam int OF_W  = $clog2(OF_N + 1);

    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic [PAGE_W-1:0]  page;
        logic [BEAT_W-1:0]  beat;
        logic [7:0]         len;
        logic [2:0]         stage;
        logic               batch;
        logic [3:0]         code;
    } s1_t;
    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic               par;                // the value its ID bit was turned to
        logic [PAGE_W-1:0]  page;
        logic [BEAT_W-1:0]  beat;
        logic [BEAT_W-1:0]  len;
        logic [2:0]         stage;
        logic               batch;
    } cq_t;
    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic               par;
        logic [7:0]         len;
        logic [3:0]         code;
        logic [2:0]         info;
    } eq_t;
    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic               par;
        logic [BEAT_W-1:0]  beat;
        logic [BEAT_W-1:0]  len;
    } ls_t;

    // ------------------------ after reset: clear the ID tables, put all lists in the free store
    logic [IT_LG:0] ini;
    logic           up;
    assign up = ini[IT_LG];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)   ini <= '0;
        else if (!up) ini <= ini + 1'b1;

    // ------------------------------------------------------------ AR: s0, s1
    logic               s0_v, s0_rdy, s1_v, s1_in, s1_go;
    logic [ID_W-1:0]    s0_id;
    logic               s0_odd;                 // the address is not the begin of a beat
    logic [ADDR_W-7:0]  s0_addr;
    logic [7:0]         s0_len;
    logic [USER_W-1:0]  s0_user;
    s1_t                s1;
    assign ar_ready = s0_rdy && up;

    hbf_fifo #(.W(ID_W + 1 + ADDR_W-6 + 8 + USER_W), .LG(1)) u_s0 (
        .clk, .rst_n, .i_valid(ar_valid && up), .i_ready(s0_rdy),
        .i_data({ar_id, ar_addr[5:0] != '0, ar_addr[ADDR_W-1:6], ar_len, ar_user}),
        .o_valid(s0_v), .o_ready(s1_in), .o_data({s0_id, s0_odd, s0_addr, s0_len, s0_user}));

    logic [BEAT_W:0]    s0_end;                 // last beat of the burst
    logic               s0_bad;
    assign s0_end = {1'b0, s0_addr[BEAT_W-1:0]} + {1'b0, s0_len[BEAT_W-1:0]};
    assign s0_bad = s0_user[5:3] != '0 || s0_user[1:0] != '0 || s0_user[8:6] > cfg_max_lvl
                 || s0_len[7:BEAT_W] != '0 || s0_end[BEAT_W] || s0_odd;

    function automatic logic [IT_LG-1:0] word(input logic [ID_W-1:0] id);
        return id[IT_LG-1:0] ^ IT_LG'(id[ID_W-1:IT_LG]);
    endfunction

    // The table is read with the ID at the head of s0, so its answer is there in the first
    // cycle in s1. Two things it cannot tell: that the command right before took the same ID
    // (its bit is written a cycle later), and that the ID is given back while s1 waits for it.
    // In the first cycle `freed` still speaks of the command before.
    logic               clash, s1_new, tb_ar, tb_r, fore, freed, id_used, used_q, par, par_q, eq_rdy, cq_rdy;
    logic               fore_v, fore_par;       // the last command that left s1
    logic [ID_W-1:0]    fore_id;
    logic               back_v;                 // the last beat of a command is on its way out,
    logic [ID_W-1:0]    back_id;                // its ID is free
    logic [3:0]         s1_code;
    assign clash    = (fore_v && word(fore_id) == word(s0_id)) || (back_v && word(back_id) == word(s0_id));
    assign s1_in    = s0_v && !clash && (!s1_v || s1_go);
    assign id_re    = s0_v && !clash;
    assign id_raddr = word(s0_id);
    assign tb_ar    = id_ar_q[s1.id[ID_W-1:IT_LG]];
    assign tb_r     = id_r_q[s1.id[ID_W-1:IT_LG]];
    assign fore     = fore_v && fore_id == s1.id;
    assign id_used  = s1_new ? tb_ar != tb_r || fore : used_q && !freed;
    assign par      = s1_new ? tb_ar == fore : par_q;           // what the bit of AR is turned to
    assign s1_code  = s1.code != ST_OK ? s1.code : refuse ? ST_BLOCKED : ST_OK;
    assign s1_go    = s1_v && !id_used && (s1_code == ST_OK ? cq_rdy : eq_rdy);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            s1_v   <= 1'b0;
            fore_v <= 1'b0;
        end else begin
            s1_v   <= s1_in || (s1_v && !s1_go);
            fore_v <= s1_go;
        end
    always_ff @(posedge clk) begin
        s1_new   <= s1_in;
        used_q   <= id_used;
        par_q    <= par;
        freed    <= back_v && back_id == s1.id;
        fore_id  <= s1.id;
        fore_par <= par;
        if (s1_in) s1 <= '{id: s0_id, page: s0_addr[BEAT_W +: PAGE_W], beat: s0_addr[BEAT_W-1:0], len: s0_len,
                           stage: s0_user[8:6], batch: s0_user[2],
                           code: s0_bad ? ST_FIELD : s0_addr[ADDR_W-7] ? ST_ADDR : ST_OK};
    end

    // ------------------------------------------------------------ cq: ask the directory
    // A refused question is asked again, and everything behind it: the port keeps the
    // order of its commands. Younger questions that are on their way by then do not count.
    cq_t                cq   [1 << CQ_LG];
    logic               cq_e [1 << CQ_LG];
    logic [CQ_LG:0]     cq_wp, cq_ask, cq_ans, cq_rp;   // written, asked, answered, put into a list
    logic [2:0]         pause;
    logic               refused, hd_in;
    cq_t                ask, old;
    assign cq_rdy   = cq_wp != {~cq_rp[CQ_LG], cq_rp[CQ_LG-1:0]};
    assign refused  = lr_valid && !lr_ok;
    assign ask      = cq[cq_ask[CQ_LG-1:0]];
    assign lq_valid = cq_ask != cq_wp && pause == '0;
    assign lq_page  = ask.page;
    assign lq_stage = ask.stage;
    assign lq_batch = ask.batch;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cq_wp  <= '0;
            cq_ask <= '0;
            cq_ans <= '0;
            cq_rp  <= '0;
            pause  <= '0;
        end else begin
            if (s1_go && s1_code == ST_OK) cq_wp <= cq_wp + 1'b1;
            if (refused)                   cq_ask <= cq_ans;
            else if (lq_valid && lq_ready) cq_ask <= cq_ask + 1'b1;
            if (lr_valid && lr_ok)         cq_ans <= cq_ans + 1'b1;
            if (hd_in)                     cq_rp  <= cq_rp + 1'b1;
            if (refused)          pause <= '1;
            else if (pause != '0) pause <= pause - 1'b1;
        end
    always_ff @(posedge clk) begin
        if (s1_go && s1_code == ST_OK)
            cq[cq_wp[CQ_LG-1:0]] <= '{id: s1.id, par: par, page: s1.page, beat: s1.beat, len: s1.len[BEAT_W-1:0],
                                      stage: s1.stage, batch: s1.batch};
        if (lr_valid && lr_ok) cq_e[cq_ans[CQ_LG-1:0]] <= lr_e;
    end

    // ------------------------------------------------------------ lists of waiting commands
    logic [NB-1:0]      has;                    // commands wait for this buffer
    logic [LST_LG-1:0]  lst [NB];               // in this list
    logic [BEAT_W:0]    num [NL];               // that holds so many
    logic               hd_v, enlist;           // the oldest command that knows its buffer
    ls_t                hd;
    logic [B_LG-1:0]    in_b, hd_b;
    logic               hd_has;                 // has[hd_b]
    logic [LST_LG-1:0]  hd_q, hd_l, fr_l;       // lst[hd_b]; the list it goes to; the next free one
    logic [BEAT_W:0]    hd_n;
    logic               fr_v, fr_rdy;
    logic               pk_v, ld;
    logic [B_LG-1:0]    pk_b;
    assign old    = cq[cq_rp[CQ_LG-1:0]];
    assign in_b   = {old.page[1:0], old.page[PL_LG-1:2], cq_e[cq_rp[CQ_LG-1:0]]};
    assign hd_in  = cq_rp != cq_ans && (!hd_v || enlist);
    assign hd_l   = hd_has ? hd_q : fr_l;
    assign hd_n   = hd_has ? num[hd_q] : '0;
    assign enlist = hd_v && (hd_has ? !hd_n[BEAT_W] : fr_v) && !(ld && pk_b == hd_b);

    assign ls_we    = enlist;
    assign ls_waddr = {hd_l, hd_n[BEAT_W-1:0]};
    assign ls_wdata = hd;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            has  <= '0;
            hd_v <= 1'b0;
        end else begin
            hd_v <= hd_in || (hd_v && !enlist);
            if (ld)     has[pk_b] <= 1'b0;
            if (enlist) has[hd_b] <= 1'b1;
        end
    always_ff @(posedge clk) begin
        // The buffer's entries in has and lst are read on the way into hd. What the command in
        // front and the page that is taken up change in that cycle or later is added here.
        if (hd_in) begin
            hd     <= '{id: old.id, par: old.par, beat: old.beat, len: old.len};
            hd_b   <= in_b;
            hd_has <= (has[in_b] && !(ld && pk_b == in_b)) || (enlist && hd_b == in_b);
            hd_q   <= enlist && hd_b == in_b ? hd_l : lst[in_b];
        end else if (ld && pk_b == hd_b) hd_has <= 1'b0;
        if (enlist) begin
            lst[hd_b] <= hd_l;
            num[hd_l] <= hd_n + 1'b1;
        end
    end

    // ------------------------------------------------------------ which page next
    // Pages that are ready are served in the order in which they got ready. Many hosts use the
    // data in the order of their commands; they would stand still if a page waited behind younger ones.
    // A search in two steps, blocks of 16 buffers first, finds what has become ready and puts it
    // into a queue. What the first step found is one cycle old, so a block sits out in the cycle
    // after one of its pages has been picked.
    localparam int NK = NB / 16;
    localparam int K_LG = $clog2(NK);
    logic [NB-1:0]              inq;            // from the pick until the list is taken up
    logic [NK-1:0]              k_any, kq_any, k_rq;
    logic [NK-1:0][3:0]         k_idx, kq_idx;
    logic                       pick, pick_q, pk_rdy, wt_v, wt_rdy;
    logic [K_LG-1:0]            pick_k, last_k;
    logic [B_LG-1:0]            pick_b, wt_b;
    for (genvar k = 0; k < NK; k++) begin : blk
        hbf_rr #(.N(16)) u_rr (.clk, .rst_n, .req(has[16*k +: 16] & pgo[16*k +: 16] & ~inq[16*k +: 16]), .any(k_any[k]),
                               .idx(k_idx[k]), .done(pick && pick_k == K_LG'(k)), .done_idx(kq_idx[k]));
        assign k_rq[k] = kq_any[k] && !(pick_q && last_k == K_LG'(k));
    end
    hbf_rr #(.N(NK)) u_rr2 (.clk, .rst_n, .req(k_rq), .any(pick), .idx(pick_k), .done(pick), .done_idx(pick_k));
    assign pick_b = {pick_k, kq_idx[pick_k]};

    // every page in the queue has a list, so there is always room
    hbf_fifo #(.W(B_LG), .LG(LST_LG)) u_wait (
        .clk, .rst_n, .i_valid(pick && (wt_v || !pk_rdy)), .i_ready(wt_rdy), .i_data(pick_b),
        .o_valid(wt_v), .o_ready(pk_rdy), .o_data(wt_b));

    logic                       rd_act, rd_last;
    logic [B_LG-1:0]            rd_b;
    logic [LST_LG-1:0]          rd_l;
    logic [BEAT_W-1:0]          rd_p;
    logic [BEAT_W:0]            rd_left;
    assign ld     = pk_v && (!rd_act || rd_last);
    assign pk_rdy = !pk_v || ld;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            kq_any <= '0;
            pick_q <= 1'b0;
            inq    <= '0;
            pk_v   <= 1'b0;
        end else begin
            kq_any <= k_any;
            pick_q <= pick;
            if (ld)   inq[pk_b]   <= 1'b0;
            if (pick) inq[pick_b] <= 1'b1;
            pk_v   <= !pk_rdy || wt_v || pick;
        end
    always_ff @(posedge clk) begin
        kq_idx <= k_idx;
        last_k <= pick_k;
        if (pk_rdy) pk_b <= wt_v ? wt_b : pick_b;
    end

    // ------------------------------------------------------------ read the list of that page
    logic               sf_v, sf_pop, rq_v;
    logic [2:0]         sf_n;                   // places of sf in use or promised
    logic [B_LG-1:0]    sf_b, rq_b;
    ls_t                sf;
    assign ls_re    = rd_act && !sf_n[2];
    assign ls_raddr = {rd_l, rd_p};
    assign rd_last  = ls_re && rd_left == (BEAT_W+1)'(1);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd_act <= 1'b0;
            rq_v   <= 1'b0;
            sf_n   <= '0;
        end else begin
            rd_act <= ld || (rd_act && !rd_last);
            rq_v   <= ls_re;
            sf_n   <= sf_n + 3'(ls_re) - 3'(sf_pop);
        end
    always_ff @(posedge clk) begin
        rq_b <= rd_b;
        if (ld) begin
            rd_b    <= pk_b;
            rd_l    <= lst[pk_b];
            rd_left <= num[lst[pk_b]];
            rd_p    <= '0;
        end else if (ls_re) begin
            rd_left <= rd_left - 1'b1;
            rd_p    <= rd_p + 1'b1;
        end
    end
    hbf_fifo #(.W(B_LG + $bits(ls_t)), .LG(2)) u_sf (
        .clk, .rst_n, .i_valid(rq_v), .i_ready(), .i_data({rq_b, ls_rdata}), .o_valid(sf_v), .o_ready(sf_pop), .o_data({sf_b, sf}));

    // a list is free again with its last entry read
    hbf_fifo #(.W(LST_LG), .LG(LST_LG)) u_free (
        .clk, .rst_n, .i_valid(up ? rd_last : ini < (IT_LG+1)'(NL)), .i_ready(fr_rdy), .i_data(up ? rd_l : LST_LG'(ini)),
        .o_valid(fr_v), .o_ready(enlist && !hd_has), .o_data(fr_l));

    // ------------------------------------------------------------ eq: answers without data
    logic   eq_v, eq_pop;
    eq_t    eq;
    hbf_fifo #(.W($bits(eq_t)), .LG(2)) u_eq (
        .clk, .rst_n, .i_valid(s1_go && s1_code != ST_OK), .i_ready(eq_rdy),
        .i_data({s1.id, par, s1.len, s1_code, s1_code == ST_BLOCKED ? INF_SEVERE : 3'd0}),
        .o_valid(eq_v), .o_ready(eq_pop), .o_data(eq));

    // ------------------------------------------------------------ issuer, one beat per cycle
    typedef struct packed {
        logic               err;                // no page behind it, code and info count
        logic [B_LG-1:0]    b;
        logic [ID_W-1:0]    id;
        logic               par;
        logic [BEAT_W-1:0]  beat;
        logic [7:0]         left;
        logic [3:0]         code;
        logic [2:0]         info;
    } is_t;
    is_t        is, is_nx;
    logic       is_v, is_take, is_adv, is_end, turn, sel_e;
    logic [OF_W-1:0] of_occ, of_occ_nx;         // beats between issue and RREADY
    logic       of_full;                        // of_occ == OF_N, out of a register: bq_valid leaves early
    logic       r_pop;

    // A beat that is not granted at once waits in a skid buffer of two, so the issuer never looks at bq_ready: in the
    // layout the arbiters sit between all four ports, up to 300 um away, and the way there and back is one cycle.
    // While nothing waits the beat of the issuer goes out in the same cycle.
    typedef struct packed {
        logic               err, last, par;
        logic [B_LG-1:0]    b;
        logic [BEAT_W-1:0]  beat;
        logic [ID_W-1:0]    id;
        logic [3:0]         code;
        logic [2:0]         info;
    } sk_t;
    // The beat goes into a free place whether it has to wait or not, so bq_ready only reaches the few bits that count.
    sk_t        sk, nw, cur;
    sk_t        sk_m [2];
    logic       sk_wp, sk_rp;                   // next place to write, place of the older one
    logic       sk_v, sk_full, sk_rdy, sk_pop, sk_push, go, gone;
    assign nw       = '{err: is.err, last: is.left == '0, par: is.par, b: is.b, beat: is.beat, id: is.id, code: is.code, info: is.info};
    assign sk_rdy   = !sk_full;
    assign sk       = sk_m[sk_rp];
    assign is_adv   = is_v && sk_rdy && !of_full;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            sk_v    <= 1'b0;
            sk_full <= 1'b0;
            sk_wp   <= 1'b0;
            sk_rp   <= 1'b0;
        end else begin
            sk_v    <= sk_push || sk_full || (sk_v && !sk_pop);
            sk_full <= !sk_pop && (sk_full || (sk_v && sk_push));
            sk_wp   <= sk_wp ^ sk_push;
            sk_rp   <= sk_rp ^ sk_pop;
        end
    always_ff @(posedge clk) if (is_adv) sk_m[sk_wp] <= nw;
    assign cur      = sk_v ? sk : nw;
    assign go       = sk_v || is_adv;
    assign gone     = go && (cur.err || bq_ready);  // answers without data need no grant
    assign sk_pop   = sk_v && gone;
    assign sk_push  = is_adv && (sk_v || !gone);
    assign bq_valid = go && !cur.err;
    assign bq_b     = cur.b;
    assign bq_beat  = cur.beat;
    assign bq_last  = cur.last;
    assign is_end   = is_adv && is.left == '0;
    assign is_take  = (!is_v || is_end) && (eq_v || sf_v);
    assign sel_e    = eq_v && (!sf_v || turn);
    assign eq_pop   = is_take && sel_e;
    assign sf_pop   = is_take && !sel_e;

    always_comb begin
        is_nx = is;
        if (is_take)
            is_nx = sel_e ? '{err: 1'b1, b: '0, id: eq.id, par: eq.par, beat: '0, left: eq.len, code: eq.code, info: eq.info}
                          : '{err: 1'b0, b: sf_b, id: sf.id, par: sf.par, beat: sf.beat, left: 8'(sf.len), code: ST_OK, info: '0};
        else if (is_adv) begin
            is_nx.beat = is.beat + 1'b1;
            is_nx.left = is.left - 1'b1;
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            is_v   <= 1'b0;
            turn   <= 1'b0;
            of_occ <= '0;
            of_full <= 1'b0;
        end else begin
            is_v   <= is_take || (is_v && !is_end);
            if (is_take) turn <= !sel_e;
            of_occ <= of_occ_nx;
            of_full <= of_occ_nx == OF_W'(OF_N);
        end
    assign of_occ_nx = of_occ + OF_W'(is_adv) - OF_W'(r_pop);
    always_ff @(posedge clk) is <= is_nx;

    // ------------------------------------------------------------ what travels next to the data
    typedef struct packed {
        logic               err, last, par;
        logic [ID_W-1:0]    id;
        logic [3:0]         code;
        logic [2:0]         info;
    } wq_t;
    wq_t                w1, w2;
    logic               w1_v, w2_v;
    wq_t  [XD:0]        wd;                     // w1 and the cycles that follow, w2 = the last
    logic [XD:0]        wd_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            w1_v <= 1'b0;
            wd_v <= '0;
        end else begin
            w1_v <= gone;
            wd_v[0] <= w1_v;
            for (int k = 1; k <= XD; k++) wd_v[k] <= wd_v[k-1];
        end
    always_ff @(posedge clk) begin
        w1 <= '{err: cur.err, last: cur.last, par: cur.par, id: cur.id, code: cur.code, info: cur.info};
        wd[0] <= w1;
        for (int k = 1; k <= XD; k++) wd[k] <= wd[k-1];
    end
    assign w2   = wd[XD];
    assign w2_v = wd_v[XD];

    // the ID is free from here on: whatever comes later leaves later
    assign back_v      = w1_v && w1.last;
    assign back_id     = w1.id;
    assign id_ar_we    = !up || fore_v;
    assign id_ar_waddr = up ? word(fore_id) : ini[IT_LG-1:0];
    assign id_ar_wmask = up ? 32'd1 << fore_id[ID_W-1:IT_LG] : '1;
    assign id_ar_wdata = {32{up && fore_par}};
    assign id_r_we     = !up || back_v;
    assign id_r_waddr  = up ? word(back_id) : ini[IT_LG-1:0];
    assign id_r_wmask  = up ? 32'd1 << back_id[ID_W-1:IT_LG] : '1;
    assign id_r_wdata  = {32{up && w1.par}};

    // ------------------------------------------------------------ status of a beat (table 12)
    logic [3:0] st_code;
    logic [2:0] st_info;
    logic       st_bad;
    always_comb begin
        st_code = ST_OK;
        st_info = '0;
        if (w2.err) begin
            st_code = w2.code;
            st_info = w2.info;
        end else if (bd_err != '0)
            st_code = bd_err == 2'd1 ? ST_ADDR : bd_err == 2'd3 ? ST_ERASED : bd_over && bd_st == W_OK ? ST_OK : ST_PENDW;
        else if (bd_dead && bd_lvl < cfg_max_lvl) begin
            st_code = ST_RETRY;
            st_info = bd_lvl + 1'b1;
        end else unique case (bd_st)
            W_OK: if (bd_over) begin                    // good data, but the block has been read too often (11.5)
                st_code = ST_CECC;
                st_info = INF_COUNT;
            end
            W_CECC: begin
                st_code = ST_CECC;
                st_info = bd_over ? INF_COUNT : INF_HEALTH;
            end
            W_UECC: begin
                st_code = bd_dead ? ST_DEAD : ST_UECC;
                st_info = bd_dead ? INF_BLOCK : bd_over ? INF_COUNT : INF_HEALTH;
            end
            W_ERASED: st_code = ST_ERASED;
            default: ;
        endcase
        st_bad = st_code != ST_OK && st_code != ST_CECC;
    end

    // ------------------------------------------------------------ of: R channel out of registers
    // Invalid data leaves as zero, so that no other page shows through.
    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic               last, bad;
        logic [3:0]         code;
        logic [2:0]         info;
        logic [511:0]       data;
    } of_t;
    of_t        of [OF_N];
    of_t        of_in;
    logic [OF_W-1:0] of_n, of_at;
    assign of_in   = '{id: w2.id, last: w2.last, bad: st_bad, code: st_code, info: st_info, data: st_bad ? '0 : bd_data};
    assign r_pop   = r_valid && r_ready;
    assign of_at   = of_n - OF_W'(r_pop);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) of_n <= '0;
        else        of_n <= of_at + OF_W'(w2_v);
    always_ff @(posedge clk)
        for (int i = 0; i < OF_N; i++)
            if (w2_v && of_at == OF_W'(i)) of[i] <= of_in;
            else if (r_pop && i < OF_N-1)  of[i] <= of[(i+1) % OF_N];
    assign r_valid = of_n != '0;
    assign r_id    = of[0].id;
    assign r_data  = of[0].data;
    assign r_last  = of[0].last;
    assign r_resp  = of[0].bad ? RESP_SLVERR : RESP_OKAY;
    assign r_user  = {of[0].info, of[0].code, 2'b00};

    // ------------------------------------------------------------ idle
    logic [ID_W:0] wait_n;                      // commands between s1 and their last beat
    logic          one_in, one_out;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            one_in  <= 1'b0;
            one_out <= 1'b0;
            wait_n  <= '0;
        end else begin
            one_in  <= s1_go && s1_code == ST_OK;
            one_out <= is_end && !is.err;
            wait_n  <= wait_n + (ID_W+1)'(one_in) - (ID_W+1)'(one_out);
        end
    assign idle = up && wait_n == '0 && !one_in && !s0_v && !s1_v && !eq_v && !is_v && of_occ == '0;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    // the stores are sized so that they cannot overflow
    a_free:  assert property (@(posedge clk) disable iff (!rst_n) up && rd_last |-> fr_rdy);
    a_wait:  assert property (@(posedge clk) disable iff (!rst_n) pick |-> wt_rdy && !inq[pick_b]);
    a_of:    assert property (@(posedge clk) disable iff (!rst_n) w2_v |-> of_at < OF_W'(OF_N));
    a_order: assert property (@(posedge clk) disable iff (!rst_n) lr_valid |-> cq_ans != cq_ask);
    a_head:  assert property (@(posedge clk) disable iff (!rst_n) hd_v |-> hd_has == has[hd_b] && (!hd_has || hd_q == lst[hd_b]))
        else $error("the head of the line knows a wrong list");
    a_page:  assert property (@(posedge clk) disable iff (!rst_n) ld |-> has[pk_b] && pgo[pk_b])
        else $error("a page was taken up that is not there");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
