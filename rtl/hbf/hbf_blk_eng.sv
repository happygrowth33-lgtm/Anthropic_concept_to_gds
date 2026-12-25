// hbf_blk_eng: everything in the block management that takes more than a look-up. One step at a time:
// read the entries, decide, write. The states of a block and what leads from one to the other are
// listed in the header of hbf_blk.sv.
//
//   who gets the next step: lost pages; then, taking turns, the write path and one of the others
//   (reads over the limit, zone jobs, Secure Erase, questions of the registers)
//
// What a reset in the middle may leave behind: each step changes the entry of the host's block in one
// cycle, together with what belongs to it. A block that is released after that, or was taken before,
// is one that nobody points to: the walk after the reset sets it free. The two entries of a swap are written
// one after the other; the walk finds two entries with the same block then, and empties the second one.
`default_nettype none
module hbf_blk_eng
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int SPARES = 4,
    parameter int ZB_LG  = 1
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            idle,
    input  wire  [1:0]                      cfg_wls,
    input  wire                             cfg_keep,
    input  wire  [1:0]                      cfg_lost_limit,

    // lost pages and reads over the limit
    input  wire  [1:0]                      uq_valid,
    output logic [1:0]                      uq_ready,
    input  wire  [1:0][LB_W+PL_LG-1:0]      uq_block,
    input  wire  [1:0][BLK_LG-1:0]          uq_page,
    input  wire  [1:0]                      uq_retire,
    output logic [(1<<PL_LG)-1:0]           dry,            // planes without a spare block
    input  wire  [1:0]                      ov_valid,
    output logic [1:0]                      ov_ready,
    input  wire  [1:0][LB_W+PL_LG-1:0]      ov_block,
    input  wire  [1:0][PB_W-1:0]            ov_phys,

    // as hbf_blk
    input  wire                             wb_valid,
    output logic                            wb_ready,
    input  wire  [2:0]                      wb_op,
    input  wire  [LB_W+PL_LG-1:0]           wb_block,
    input  wire  [BLK_LG-1:0]               wb_page,
    output logic                            wa_valid,
    output logic [3:0]                      wa_status,
    output logic [2:0]                      wa_info,
    output logic [PB_W-1:0]                 wa_phys,
    output logic                            wa_erase,
    output logic [NEXT_W-1:0]               wa_next,
    output logic                            er_valid,
    input  wire                             er_ready,
    output logic [PL_LG-1:0]                er_plane,
    output logic [PB_W-1:0]                 er_phys,
    input  wire                             ed_valid,
    input  wire  [PL_LG-1:0]                ed_plane,
    input  wire                             ed_fail,
    output logic                            ib_valid,
    input  wire                             ib_ready,
    output logic [LB_W+PL_LG-1:0]           ib_block,
    input  wire                             ad_valid,
    output logic                            ad_ready,
    input  wire  [1:0]                      ad_op,
    input  wire  [ZN_W-1:0]                 ad_a,
    input  wire  [ZN_W-1:0]                 ad_b,
    input  wire  [ZONES-1:0]                ad_zones,
    output logic                            ad_done,
    output logic [1:0]                      ad_dop,
    output logic [3:0]                      ad_status,
    output logic                            ad_busy,
    output logic [15:0]                     ad_left,
    input  wire                             ad_stop,
    input  wire                             bm_req,
    input  wire  [7:0]                      bm_idx,
    output logic                            bm_ack,
    output logic [511:0]                    bm_data,
    input  wire                             bq_req,
    input  wire  [LB_W+PL_LG-1:0]           bq_block,
    output logic                            bq_ack,
    output map_t                            bq_map,
    output phy_t                            bq_phy,
    input  wire                             own,
    input  wire                             tb_valid,
    output logic                            tb_ready,
    input  wire                             tb_we,
    input  wire                             tb_sel,
    input  wire  [LB_W+PL_LG:0]             tb_addr,
    input  wire  [39:0]                     tb_wdata,
    output logic                            tb_rvalid,
    output logic [39:0]                     tb_rdata,
    input  wire                             walk,
    output logic                            walk_done,
    output logic                            tab_dirty,
    output logic                            lv_valid,
    input  wire                             lv_ready,
    output event_t                          lv_event,
    output logic [31:0]                     st_pec_sum,
    output logic [15:0]                     st_pec_max,
    output logic [15:0]                     st_good,        // blocks that are not bad
    output logic [15:0]                     st_retired,
    output logic [15:0]                     st_bad,
    output logic [2:0]                      st_spare_min,

    // tables: a read takes 1 cycle. map: address {block, plane}; pst: {physical block, plane}; plr: plane
    output logic                            map_re,
    output logic [LB_W+PL_LG-1:0]           map_ra,
    input  wire  map_t                      map_rd,
    output logic                            map_we,
    output logic [LB_W+PL_LG-1:0]           map_wa,
    output map_t                            map_wd,
    output logic                            ue_we,          // copy for hbf_blk_look, same address space as map
    output logic [LB_W+PL_LG-1:0]           ue_wa,
    output logic [2:0]                      ue_wd,          // {not at rest, lost pages}
    output logic                            pst_re,
    output logic [PB_W+PL_LG-1:0]           pst_ra,
    input  wire  [PEC_W+4:0]                pst_rd,
    output logic                            pst_we,
    output logic [PB_W+PL_LG-1:0]           pst_wa,
    output logic [PEC_W+4:0]                pst_wd,
    output logic                            plr_re,
    output logic [PL_LG-1:0]                plr_ra,
    input  wire  [LB_W+4*PB_W+2:0]          plr_rd,
    output logic                            plr_we,
    output logic [PL_LG-1:0]                plr_wa,
    output logic [LB_W+4*PB_W+2:0]          plr_wd,
    // read counters, in hbf_blk_rdc of the channel
    output logic [1:0]                      x_req,
    output logic                            x_we,
    output logic [PB_W+PL_LG-2:0]           x_addr,
    output logic [RDC_W-1:0]                x_wdata,
    input  wire  [1:0]                      x_gnt,
    input  wire  [1:0][RDC_W-1:0]           x_rdata         // the cycle after x_gnt
);
    localparam int NP    = 1 << PL_LG;
    localparam int B_W   = LB_W + PL_LG;
    localparam int NB    = 1 << LB_W;           // blocks of a plane that the host sees
    localparam int NX    = NB + SPARES;         // blocks of a plane that can hold data; number NX has the tables
    localparam int Z_W   = LB_W - ZB_LG;        // 2**Z_W zones
    localparam logic [PB_W-1:0] NONE = '1;      // a block of the host without a physical one
    localparam logic [PB_W-1:0] LAST = PB_W'(NX - 1);
    localparam int STEP = 16;                   // blocks that Secure Erase looks at in one step

    typedef struct packed {                     // a physical block, without its read counter
        logic               stale;              // has contents, as far as is known, and nobody can read them any more
        pb_state_t          state;
        logic [1:0]         lost;
        logic [PEC_W-1:0]   pec;
    } pst_t;
    typedef struct packed {                     // a plane
        logic               op_v;               // page 0 of op_blk is on its way to op_phys
        logic [LB_W-1:0]    op_blk;
        logic [PB_W-1:0]    op_phys;
        logic               er_v;               // Secure Erase: this block is being erased
        logic [PB_W-1:0]    er_phys;
        logic [PB_W-1:0]    pos;                // and this one is looked at next
        logic signed [PB_W:0] spare;            // good blocks - blocks of the host in use
    } plr_t;

    localparam logic [1:0] AD_FREE = 2'd3;      // give up the old blocks of rewrites that were not finished

    typedef enum logic [3:0] {K_WB, K_UE, K_OV, K_SWAP, K_CLEAR, K_FREE, K_MARK, K_SCRUB, K_BQ, K_TB} kind_t;
    typedef enum logic [5:0] {
        IDLE, RD1, RD2, RD3, DEC, F1, F2, F3, F4, CLR, ACT, ACT2, REL, SWP,     // common
        SC0, SCN, SC1, SC2, SEL, PUT, NON1, NON2, NON3,                         // choice of a block
        SE1, SE2, SEP,                                                          // next block to erase
        XR1, XR2, XR3, BMR, BM1, JEND, TBW,                                     // questions, end of a job, hbf_boot
        W_PL, W_M1, W_M2, W_M3, W_M4, W_M5, W_M6, W_P, W_P1, W_P2, W_PE         // walk
    } st_t;

    // ------------------------------------------------------------ small functions
    function automatic logic exists(input logic [PB_W-1:0] x);
        return x < PB_W'(NX);
    endfunction
    function automatic logic leaky(input pst_t x, input logic [1:0] lim);
        return lim != 2'd0 && x.lost >= lim;
    endfunction
    function automatic pst_t bad(input pst_t x, input logic stale);
        bad       = x;
        bad.stale = stale;
        bad.state = PB_BAD;
    endfunction
    // released: free, or bad if it is known to lose pages
    function automatic pst_t rel(input pst_t x, input logic [1:0] lim);
        rel       = x;
        rel.stale = 1'b1;
        rel.state = PB_FREE;
        if (x.state == PB_BAD || leaky(x, lim)) rel = bad(x, 1'b1);
    endfunction
    function automatic logic [PEC_W-1:0] plus1(input logic [PEC_W-1:0] x);
        return &x ? x : x + 1'b1;
    endfunction
    // a lost page does not give up the block: it is not at rest or not to blame
    function automatic logic skip(input map_t m, input logic opening);
        return m.retired || m.failed || m.blank || m.over || m.keep || opening;
    endfunction
    function automatic map_t blank_map(input logic [PB_W-1:0] phys);
        blank_map       = '0;
        blank_map.blank = 1'b1;
        blank_map.phys  = phys;
    endfunction

    // ------------------------------------------------------------ questions of the write path wait here
    logic               wq_v;
    logic [2:0]         wq_op;
    logic [B_W-1:0]     wq_blk;
    logic [BLK_LG-1:0]  wq_pg;
    logic               walked;                 // tables are right
    assign wb_ready = !wq_v && walked && !own;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                    wq_v <= 1'b0;
        else if (wb_valid && wb_ready) wq_v <= 1'b1;
        else if (wa_valid)             wq_v <= 1'b0;
    always_ff @(posedge clk) if (wb_valid && wb_ready) {wq_op, wq_blk, wq_pg} <= {wb_op, wb_block, wb_page};

    // ------------------------------------------------------------ jobs
    logic               sj_v, sj_bad;           // swap, clear or free; zones that do not exist
    logic [1:0]         sj_op;
    logic [ZN_W-1:0]    sj_a, sj_b;
    logic [ZONES-1:0]   sj_zones;
    logic               sj_end;                 // all blocks done
    logic [B_W-1:0]     sj_pos;                 // {block, plane}; for a swap the block inside the zone
    logic               ej_v, ej_bad;           // Secure Erase
    logic               ej_mark;                // first part: the blocks of the zones hold nothing any more
    logic [ZONES-1:0]   ej_zones;
    logic [B_W-1:0]     ej_pos;
    logic [1:0]         ej_err;                 // 2 erase of a good block failed, 3 of a bad one only
    logic [3:0]         ej_st;                  // ad_status, if it ended now
    logic [15:0]        ej_left;
    logic [PL_LG:0]     ej_fin;                 // planes that are through with the second part
    logic               ej_cut;                 // no further erases: ad_stop
    logic [NP-1:0]      want;                   // planes with something to do in the second part
    logic [NP-1:0]      ed_bad;
    logic [PL_LG-1:0]   sc_p;                   // plane that is looked at next
    logic               ib_new;                 // the contents of block b are gone in this cycle
    logic               ib2_v;                  // second block of a swap
    logic [B_W-1:0]     ib2_blk;
    logic               sj_in, ej_in;           // block at sj_pos, ej_pos is in one of the zones
    logic               ok_short, ok_erase;
    logic               sj_step, ej_step;       // one block further
    logic               sc_ok;                  // plane sc_p has something to do

    function automatic logic in_zone(input logic [ZONES-1:0] z, input logic [B_W-1:0] blk);
        return z[ZN_W'(blk[B_W-1:PL_LG+ZB_LG])];
    endfunction
    function automatic logic none_such(input logic [ZONES-1:0] z);
        for (int i = 0; i < ZONES; i++) if (z[i] && i >= (1 << Z_W)) return 1'b1;
        return 1'b0;
    endfunction
    assign ad_ready = ad_op == AD_ERASE ? ok_erase : ok_short;
    assign ad_busy  = ej_v;
    assign ad_left  = ej_left;
    assign ej_st    = ej_bad ? 4'd1 : ej_cut && ej_left != '0 ? 4'd4 : {2'd0, ej_err};
    assign sj_in    = sj_op == AD_SWAP || in_zone(sj_zones, sj_pos);
    assign ej_in    = in_zone(ej_zones, ej_pos);

    // ------------------------------------------------------------ registers of a step
    st_t                st, nx;
    kind_t              kind;
    logic               turn;                   // the write path had the last step
    logic [2:0]         o_q;                    // which of the others has this step
    logic               second;                 // swap: this is the other block of the pair
    logic [2:0]         wop;
    logic [LB_W-1:0]    b, b_o;                 // block; the other one of a swap
    logic [PL_LG-1:0]   p;
    logic [BLK_LG-1:0]  pg;
    logic [PB_W-1:0]    n;                      // address of pst
    logic               u_ret, u_old;           // lost page: the host has lost the block; the page was in m.old
    logic [PB_W-1:0]    o_phys;
    map_t               m, m2;                  // entry; the other one of a swap
    plr_t               j;
    pst_t               x, a, o;                // block that is being programmed or erased, m.phys, m.old
    logic [PB_W-1:0]    xn;                     // number of x; address for the read counter
    logic               opening;                // j.op_blk is this block
    logic               hold;                   // KEEP is wanted and there is something to keep
    logic [2:0]         r, r_nx;                // to be released: {x, a, o}
    logic               t_sel;
    logic [39:0]        t_wd;

    // choice of a block
    logic               d1_v, d2_v;             // pst data comes out of the RAM, is in d
    logic [PB_W-1:0]    d1_n, d2_n;
    pst_t               d;
    logic               best_v;
    pst_t               best;
    logic [PB_W-1:0]    best_n;
    logic               ok_a, ok_o, wk_a, wk_o, fly_a, stay, low_a;
    typedef enum logic [2:0] {IP_A, IP_O, MV_BEST, MV_O, NOBODY} pick_t;
    pick_t              pick, pick_nx;
    logic [PB_W-1:0]    s_end;                  // Secure Erase: this step ends before
    logic               hit_v;

    // walk
    logic [(1<<PB_W)-1:0] refd, holds;          // somebody points to this block; and has data in it
    logic [LB_W:0]      hosts;
    logic [PB_W:0]      goods;
    logic               wk_seen;                // this `walk` has been served
    map_t               fix;                    // entry as the walk leaves it
    logic               lost_p, lost_o;         // its block, its old block belongs to somebody else

    // bitmap
    logic [8:0]         bm_cnt;                 // bit that is read
    logic [16:0]        bm_blk;
    logic               bm_v, bm_out;           // this bit comes out of the RAM; it is outside the capacity

    // ------------------------------------------------------------ what a state writes
    logic               mw, uw, pw, jw, wv, evp;
    map_t               md;
    logic [2:0]         ud;
    logic [PB_W-1:0]    pn;
    pst_t               pd;
    plr_t               jd;
    logic [3:0]         ws;
    logic [2:0]         wi;
    logic [PB_W-1:0]    wph;
    logic               wer;
    logic [NEXT_W-1:0]  wnx;
    event_t             evd;
    logic               s_inc, s_max, s_dec, s_ret; // statistics: a good block has one erase more; erases of any block;
    logic [PEC_W-1:0]   s_pec;                  // a good block less; a block of the host less
    logic               w_good, w_bad;          // walk: one block of either kind
    logic               ev_room;

    function automatic event_t ev(input logic [3:0] k, input logic [3:0] c, input logic [2:0] i, input logic [PB_W-1:0] ph,
                                  input logic [LB_W-1:0] blk, input logic [PL_LG-1:0] pl);
        ev      = '0;
        ev.kind = k;
        ev.code = c;
        ev.info = i;
        ev.phys = ph;
        ev.page = 23'({blk, {BLK_LG{1'b0}}, pl});
    endfunction

    // ------------------------------------------------------------ whose turn it is
    logic               go;                     // take a step of `turns`
    logic [7:0]         o_rq;
    logic               o_any;
    logic [2:0]         o_g;
    wire                ib_free = !ib_valid && !ib2_v;
    assign o_rq = {bm_req && !bm_ack, bq_req && !bq_ack,
                   tb_valid && !own,                                                        // 5: hbf_boot reads the tables
                   ej_v && !ej_mark && sc_ok && !er_valid,                                  // 4: second part of a Secure Erase
                   ej_v && ib_free && (ej_mark ? ej_in : ej_fin[PL_LG] || ej_bad),          // 3: its first part, its end
                   sj_v && (sj_end || sj_in) && ib_free,                                    // 2: swap, clear, free
                   ov_valid};
    logic               wq_go, pick_w, go_o;
    assign wq_go    = wq_v && !wa_valid;
    assign pick_w   = wq_go && (!turn || !o_any);
    assign go       = st == IDLE && walked && !own && !walk && ev_room && (uq_valid != '0 || wq_go || o_any);
    assign go_o     = go && uq_valid == '0 && !pick_w;
    assign tb_ready = own ? st == IDLE && !walk : go_o && o_g == 3'd5;
    hbf_rr #(.N(8)) u_o (.clk, .rst_n, .req(o_rq), .any(o_any), .idx(o_g), .done(go_o), .done_idx(o_g));
    assign uq_ready = !go ? 2'b00 : {uq_valid == 2'b10, uq_valid[0]};
    assign ov_ready = {go_o && o_g == 3'd1, go_o && o_g == 3'd0};

    // ------------------------------------------------------------ a step
    localparam logic [BLK_LG-1:0] PG_LAST = '1;
    logic               p0;
    assign p0      = pg == '0;
    assign opening = j.op_v && j.op_blk == b;
    assign hold    = cfg_keep && !m.blank;
    assign u_old   = m.keep && NEXT_W'(pg) >= m.next;
    assign ib_new  = st == ACT && kind inside {K_SWAP, K_FREE, K_MARK} && !m.retired;
    always_comb begin
        nx  = st;
        r_nx = '0;
        mw  = 1'b0;
        md  = m;
        uw  = 1'b0;
        ud  = 3'b100;
        pw  = 1'b0;
        pn  = n;
        pd  = a;
        jw  = 1'b0;
        jd  = j;
        wv  = 1'b0;
        ws  = 4'd0;
        wi  = 3'd0;
        wph = m.phys;
        wer = 1'b0;
        wnx = '0;
        evp = 1'b0;
        evd = '0;
        s_inc  = 1'b0;
        s_max  = 1'b0;
        s_dec  = 1'b0;
        s_ret  = 1'b0;
        s_pec  = a.pec;
        w_good = 1'b0;
        w_bad  = 1'b0;
        sj_step = 1'b0;
        ej_step = 1'b0;
        x_req  = '0;
        x_we   = 1'b0;
        case (st)
            IDLE: begin
                if (walk && !wk_seen)          nx = W_PL;
                else if (tb_valid && tb_ready) nx = tb_we ? TBW : tb_sel ? XR1 : RD1;
                else if (go)
                    if (!go_o)                 nx = RD1;
                    else case (o_g)
                        3'd7:    nx = BMR;
                        3'd3:    nx = ej_mark ? RD1 : JEND;
                        3'd2:    nx = sj_end ? JEND : RD1;
                        default: nx = RD1;
                    endcase
            end
            RD1: nx = RD2;
            RD2: nx = kind == K_SWAP ? RD3 : DEC;
            RD3: nx = DEC;

            // ------------------------------------------------ entries are there
            DEC: case (kind)
                K_WB: begin
                    nx  = IDLE;
                    wv  = 1'b1;
                    wnx = m.failed || opening ? '0 : m.next;
                    if (m.retired && !(m.busy && wop != WB_ASK && wop != WB_OPEN)) ws = 4'h1;
                    else case (wop)
                        WB_ASK: if (m.failed && !opening && !p0) {ws, wi} = {4'h6, 3'd2};
                        WB_OPEN:
                            if (m.busy)                                  {ws, wi} = {4'h6, 3'd1};
                            else if (!p0) begin
                                if (m.failed)                            {ws, wi} = {4'h6, 3'd2};
                                else if (m.blank || NEXT_W'(pg) != m.next) {ws, wi} = {4'h6, 3'd1};
                                else begin
                                    mw      = 1'b1;
                                    md.busy = 1'b1;
                                end
                            end else if (j.op_v) begin
                                ws        = 4'h4;                       // one page 0 per plane at a time
                                mw        = 1'b1;
                                md.failed = 1'b1;
                                uw        = 1'b1;
                            end else begin
                                wv = 1'b0;
                                nx = SCN;
                            end
                        WB_DONE:
                            if (!m.busy) {ws, wi} = {4'h6, 3'd1};
                            else if (p0 || (pg == PG_LAST && m.keep)) begin
                                wv = 1'b0;
                                nx = F1;
                            end else begin
                                mw      = 1'b1;
                                md.busy = 1'b0;
                                if (m.retired) ws      = 4'h1;
                                else           md.next = m.next + 1'b1;
                                wnx     = md.next;
                            end
                        default:                                        // WB_FAIL, WB_ERFAIL
                            if (!m.busy) {ws, wi} = {4'h6, 3'd1};
                            else begin
                                wv = 1'b0;
                                nx = F1;
                            end
                    endcase
                end
                K_UE: nx = m.retired ? IDLE : F1;
                K_OV: begin
                    nx = IDLE;
                    if (!m.retired && !m.blank && !m.over && (o_phys == m.phys || (m.keep && o_phys == m.old))) begin
                        mw      = 1'b1;
                        md.over = 1'b1;
                        uw      = 1'b1;
                        evp     = 1'b1;
                        evd     = ev(EV_REFRESH, 4'h5, 3'd1, o_phys, b, p);
                    end
                end
                K_SWAP: nx = (m.busy && !m.retired) || (m2.busy && !m2.retired) ? IDLE : F1;
                K_CLEAR: begin
                    nx = IDLE;
                    if (m.retired) sj_step = 1'b1;
                    else           nx = F1;
                end
                K_FREE: begin
                    nx = IDLE;
                    if (m.retired || !m.keep) sj_step = 1'b1;
                    else if (!m.busy)         nx = F1;
                end
                K_MARK: begin
                    nx = IDLE;
                    if (m.retired)    ej_step = 1'b1;
                    else if (!m.busy) nx = F1;
                end
                K_SCRUB: begin
                    nx = j.er_v ? F1 : ej_cut ? IDLE : SE1;
                    if (nx == IDLE) begin                               // this plane is through; from the start next time
                        jw     = 1'b1;
                        jd.pos = '0;
                    end
                end
                K_BQ:    nx = F1;
                default: nx = IDLE;                                     // K_TB: map entry read
            endcase

            // ------------------------------------------------ up to three physical blocks
            F1: nx = F2;
            F2: nx = F3;
            F3: nx = F4;
            F4: case (kind)
                    K_WB:    nx = wop == WB_DONE && p0 && !m.retired ? CLR : ACT;
                    K_SCRUB: nx = ed_bad[p] ? ACT : CLR;
                    K_BQ:    nx = XR1;
                    default: nx = ACT;
                endcase
            CLR: begin                                                  // nobody reads this block now: its count starts at 0
                x_req[p[0]] = 1'b1;
                x_we        = 1'b1;
                if (x_gnt[p[0]]) nx = ACT;
            end

            ACT: begin
                nx = IDLE;
                case (kind)
                    K_WB: begin
                        wv = 1'b1;
                        if (wop == WB_DONE && !p0) begin                // last page: the old block is not read any more
                            mw      = 1'b1;
                            md.busy = 1'b0;
                            if (m.retired) ws = 4'h1;
                            else begin
                                md.keep = 1'b0;
                                md.over = 1'b0;
                                md.old  = '0;
                                md.next = m.next + 1'b1;
                                uw      = 1'b1;
                                ud      = {1'b0, a.lost};
                                wnx     = md.next;
                                r_nx    = 3'b001;
                                nx      = REL;
                            end
                        end else if (wop == WB_DONE) begin
                            mw = 1'b1;
                            if (m.retired) begin
                                ws      = 4'h1;
                                md.busy = 1'b0;
                            end else begin
                                md      = '0;
                                md.next = NEXT_W'(1);
                                md.phys = xn;
                                if (hold) begin
                                    md.keep = 1'b1;
                                    md.over = m.over;
                                    md.old  = m.keep ? m.old : m.phys;
                                end
                                uw  = 1'b1;
                                ud  = {hold, x.lost};
                                wph = xn;
                                wnx = NEXT_W'(1);
                            end
                            if (opening) begin
                                jw      = 1'b1;
                                jd.op_v = 1'b0;
                                r_nx    = m.retired ? 3'b100 : {1'b0, m.keep || !hold, m.keep && !hold};
                                nx      = REL;
                            end
                        end else begin                                  // the block that was used is bad
                            // (a block that a read has given up meanwhile has let go of m.phys)
                            pw = opening || !m.retired;
                            pn = xn;
                            pd = bad(x, opening || m.blank);            // the pages before this one stay readable
                            if (opening) begin
                                jw      = 1'b1;
                                jd.op_v = 1'b0;
                            end
                            if (pw && x.state != PB_BAD) begin
                                s_dec    = 1'b1;
                                s_pec    = x.pec;
                                jw       = 1'b1;
                                jd.spare = j.spare - 1'b1;
                                evp      = j.spare == 1;
                                evd      = ev(EV_SPARE, 4'd0, 3'd0, xn, '0, p);
                            end
                            if (m.retired || wop == WB_FAIL) begin
                                mw        = 1'b1;
                                uw        = 1'b1;
                                md.busy   = 1'b0;
                                md.failed = !m.retired;
                                ws        = m.retired ? 4'h1 : 4'h7;
                            end else begin
                                wv = 1'b0;
                                nx = SC0;
                            end
                        end
                    end
                    K_UE: begin
                        pn = m.keep ? m.old : m.phys;
                        if (u_ret) begin                                // there was only one block when it was read
                            mw         = 1'b1;
                            md         = blank_map(m.phys);
                            md.retired = 1'b1;
                            md.busy    = m.busy;
                            uw         = 1'b1;
                            s_ret      = 1'b1;
                            pd         = bad(m.keep ? o : a, 1'b1);
                            s_pec      = m.keep ? o.pec : a.pec;
                            pw         = exists(pn);
                            if ((m.keep ? o.state : a.state) != PB_BAD) s_dec = 1'b1;
                            else begin
                                jw       = 1'b1;
                                jd.spare = j.spare + 1'b1;
                            end
                            evp = 1'b1;
                            evd  = ev(EV_RETIRE, 4'h8, 3'd1, pn, b, p);
                            r_nx = {1'b0, m.keep, 1'b0};
                            nx   = REL;
                        end else if (!m.blank && !m.over && (u_old ? o.state : a.state) == PB_USED) begin
                            pn      = u_old ? m.old : m.phys;
                            pd      = u_old ? o : a;
                            pd.lost = &pd.lost ? pd.lost : pd.lost + 1'b1;
                            pw      = 1'b1;
                            uw      = !u_old;
                            ud      = {skip(m, opening), pd.lost};
                        end
                    end
                    K_SWAP: begin                                       // holds nothing any more, in the block of the other one
                        mw       = !m.retired;
                        md       = blank_map(m2.retired ? m.phys : m2.phys);
                        uw       = !m.retired;
                        pw       = !m.retired && exists(m.phys);
                        pn       = m.phys;
                        pd.stale = a.stale || !m.blank;
                        r_nx     = {2'b00, m.keep && !m.retired};
                        nx       = REL;
                    end
                    K_FREE: begin                                       // nothing behind `next` from now on
                        mw      = 1'b1;
                        md.keep = 1'b0;
                        md.over = 1'b0;
                        md.old  = '0;
                        uw      = 1'b1;
                        ud      = {skip(md, 1'b0), a.lost};
                        sj_step = 1'b1;
                        r_nx    = 3'b001;
                        nx      = REL;
                    end
                    K_CLEAR: begin
                        pw      = exists(m.phys);
                        pn      = m.phys;
                        pd.lost = 2'd0;
                        uw      = 1'b1;
                        ud      = {skip(m, opening), 2'd0};
                        if (m.keep) nx = ACT2;
                        else        sj_step = 1'b1;
                    end
                    K_MARK: begin
                        mw       = 1'b1;
                        md       = blank_map(m.phys);
                        uw       = 1'b1;
                        pw       = exists(m.phys);
                        pn       = m.phys;
                        pd.stale = a.stale || !m.blank;
                        ej_step  = 1'b1;
                        r_nx     = {2'b00, m.keep};
                        nx       = REL;
                    end
                    default: begin                                      // K_SCRUB: an erase has come to its end
                        jw       = 1'b1;
                        jd.er_v  = 1'b0;
                        pw       = 1'b1;
                        pn       = xn;
                        pd       = x;
                        pd.stale = 1'b0;                                // empty; the next Secure Erase leaves it alone
                        if (ed_bad[p]) begin
                            evp = 1'b1;
                            evd = ev(EV_ERASE, x.state == PB_BAD ? 4'd3 : 4'd2, 3'd0, xn, '0, p);
                            pd  = bad(x, 1'b1);
                            if (x.state != PB_BAD) begin
                                s_dec    = 1'b1;
                                s_pec    = x.pec;
                                jd.spare = j.spare - 1'b1;
                                if (j.spare == 1) nx = ACT2;            // two events
                            end
                        end
                    end
                endcase
            end
            ACT2: begin
                nx = IDLE;
                case (kind)
                    K_CLEAR: begin
                        pw      = exists(m.old);
                        pn      = m.old;
                        pd      = o;
                        pd.lost = 2'd0;
                        sj_step = 1'b1;
                    end
                    default: begin
                        evp = 1'b1;
                        evd = ev(EV_SPARE, 4'd0, 3'd0, xn, '0, p);
                    end
                endcase
            end
            REL: begin                                                  // one released block per cycle
                pn = r[2] ? xn : r[1] ? m.phys : m.old;
                pd = rel(r[2] ? x : r[1] ? a : o, cfg_lost_limit);
                pw = r != '0 && exists(pn);
                if (pw && pd.state == PB_BAD && (r[2] ? x.state : r[1] ? a.state : o.state) != PB_BAD) begin
                    s_dec    = 1'b1;
                    s_pec    = pd.pec;
                    jw       = 1'b1;
                    jd.spare = j.spare - 1'b1;
                    evp      = j.spare == 1;
                    evd      = ev(EV_SPARE, 4'd0, 3'd0, pn, '0, p);
                end
                r_nx = r[2] ? {1'b0, r[1:0]} : r[1] ? {2'b00, r[0]} : 3'b000;
                if (r_nx == '0) begin
                    nx      = kind == K_SWAP && !second ? SWP : IDLE;
                    sj_step = kind == K_SWAP && second;
                end
            end
            SWP: nx = F1;                                               // the same with the other block

            // ------------------------------------------------ choice of a block for page 0
            SC0: nx = SCN;                                              // the write of ACT goes first
            SCN: if (n == LAST) nx = SC1;
            SC1: nx = SC2;
            SC2: nx = SEL;
            SEL: nx = PUT;
            PUT: begin
                nx  = IDLE;
                wv  = 1'b1;
                wer = 1'b1;
                mw  = 1'b1;
                uw  = 1'b1;
                pw  = 1'b1;
                case (pick)
                    IP_A, IP_O: begin                                   // same block, its contents are gone from now on
                        pn       = pick == IP_A ? m.phys : m.old;
                        pd       = pick == IP_A ? a : o;
                        md       = blank_map(pn);
                        r_nx     = !m.keep ? 3'b000 : pick == IP_A ? 3'b001 : 3'b010;
                        nx       = m.keep ? REL : IDLE;
                        evp      = hold;
                        evd      = ev(EV_SPARE, 4'd1, 3'd0, pn, b, p);
                    end
                    MV_BEST, MV_O: begin                                // old contents stay readable until page 0 is there
                        pn         = pick == MV_O ? m.old : best_n;
                        pd         = pick == MV_O ? o : best;
                        if (pick == MV_O) {md.keep, md.old} = '0;
                        jw         = 1'b1;
                        jd.op_v    = 1'b1;
                        jd.op_blk  = b;
                        jd.op_phys = pn;
                        evp        = hold && pick == MV_O;
                        evd        = ev(EV_SPARE, 4'd1, 3'd0, pn, b, p);
                    end
                    default: begin
                        {wv, mw, uw, pw} = '0;
                        nx = NON1;
                    end
                endcase
                md.busy  = 1'b1;
                s_inc    = pw && !(&pd.pec);
                s_max    = pw;
                pd.stale = 1'b0;
                pd.state = PB_USED;
                pd.pec   = plus1(pd.pec);
                s_pec    = pd.pec;
                wph      = pn;
            end
            NON1, NON2: begin                                           // none at all: weak ones count as bad from now on
                nx    = st == NON1 ? NON2 : NON3;
                pn    = st == NON1 ? m.phys : m.old;
                pd    = bad(st == NON1 ? a : o, 1'b0);
                s_pec = pd.pec;
                if (st == NON1 ? wk_a : wk_o) begin
                    pw       = 1'b1;
                    s_dec    = 1'b1;
                    jw       = 1'b1;
                    jd.spare = j.spare - 1'b1;
                    evp      = j.spare == 1;
                    evd      = ev(EV_SPARE, 4'd0, 3'd0, pn, '0, p);
                end
            end
            NON3: begin
                nx = IDLE;
                wv = 1'b1;
                mw = 1'b1;
                uw = 1'b1;
                if (j.spare < 0 && !fly_a) begin                        // and there never will be one
                    md         = blank_map(m.phys);
                    md.retired = 1'b1;
                    s_ret      = 1'b1;
                    jw         = 1'b1;
                    jd.spare   = j.spare + 1'b1;
                    {ws, wi}   = {4'h8, 3'd1};
                    evp        = 1'b1;
                    evd        = ev(EV_RETIRE, 4'h8, 3'd1, m.phys, b, p);
                    r_nx       = {2'b01, m.keep};
                    nx         = REL;
                end else begin                                          // others hold two, one will come back
                    md.busy   = 1'b0;
                    md.failed = 1'b1;
                    ws        = 4'h4;
                end
            end

            // ------------------------------------------------ Secure Erase: what is next in this plane
            SE1: nx = SE2;
            SE2: if (hit_v || (n == s_end && !d1_v && !d2_v)) nx = SEP;
            SEP: begin
                nx     = IDLE;
                jw     = 1'b1;
                jd.pos = s_end == PB_W'(NX) ? '0 : s_end;               // back to the start for the next job
                if (hit_v) begin
                    jd.pos     = best_n + 1'b1;
                    jd.er_v    = 1'b1;
                    jd.er_phys = best_n;
                    pw         = 1'b1;
                    pn         = best_n;
                    pd         = best;
                    pd.pec     = plus1(best.pec);
                    s_pec      = pd.pec;
                    s_inc      = best.state != PB_BAD && !(&best.pec);
                    s_max      = 1'b1;
                end
            end

            // ------------------------------------------------ entry of a physical block with its read counter
            XR1: nx = XR2;
            XR2: begin
                x_req[p[0]] = 1'b1;
                if (x_gnt[p[0]]) nx = XR3;
            end
            XR3: nx = IDLE;
            TBW: begin
                mw = !t_sel;
                md = map_t'(t_wd[$bits(map_t)-1:0]);
                pw = 1'b0;
                pd = '{stale: 1'b0, state: pb_state_t'(t_wd[39:38]), lost: t_wd[37:36], pec: t_wd[35:20]};
                x_req[p[0]] = t_sel;
                x_we        = 1'b1;
                if (!t_sel || x_gnt[p[0]]) begin
                    nx = IDLE;
                    pw = t_sel && n <= PB_W'(NX);
                end
            end

            // ------------------------------------------------ 16 bits of the bitmap
            BMR: if (bm_cnt[3:0] == '1) nx = BM1;
            BM1: nx = IDLE;
            JEND: begin
                nx  = IDLE;
                evp = o_q == 3'd3 && !ej_bad;
                evd = ev(EV_JOB, ej_st, 3'd0, '0, '0, '0);
            end

            // ------------------------------------------------ walk
            W_PL: nx = W_M1;
            W_M1: nx = W_M2;
            W_M2: nx = W_M3;
            W_M3: nx = W_M4;
            W_M4: nx = W_M5;
            W_M5: nx = W_M6;
            W_M6: begin
                mw = 1'b1;
                uw = 1'b1;
                ud = {skip(m, 1'b0), a.lost};
                nx = b == '1 ? W_P : W_M1;
            end
            W_P: if (n == PB_W'(NX)) nx = W_P1;
            W_P1: nx = W_P2;
            W_P2: nx = W_PE;
            W_PE: begin
                jw       = 1'b1;
                jd       = '0;
                jd.spare = $signed(goods) - $signed((PB_W+1)'(hosts));
                nx       = p == '1 ? IDLE : W_PL;
            end
            default: nx = IDLE;
        endcase
        if (d2_v && st inside {W_P, W_P1, W_P2}) begin
            pn    = d2_n;
            pd    = d;
            s_pec = d.pec;
            w_bad = d.state == PB_BAD;
            if (d2_n != PB_W'(NX)) begin
                pw       = 1'b1;
                pd.state = d.state == PB_BAD ? PB_BAD : refd[d2_n] ? PB_USED : leaky(d, cfg_lost_limit) ? PB_BAD : PB_FREE;
                pd.stale = !holds[d2_n];
                w_bad    = pd.state == PB_BAD;
                w_good   = !w_bad;
            end
            s_max = w_good || w_bad;
        end
    end

    // ------------------------------------------------------------ reads
    assign bm_blk = {bm_idx, bm_cnt};
    assign map_re = st == RD1 || (st == RD2 && kind == K_SWAP) || st == W_M1 || (st == BMR && bm_blk[16:B_W] == '0);
    assign map_ra = st == BMR ? bm_blk[B_W-1:0] : {b, p};
    assign plr_re = st == RD1;
    assign plr_ra = p;
    assign pst_re = st inside {F1, F2, F3, SCN, XR1, W_M4, W_P} || (st == SE2 && n != s_end && !hit_v);
    assign pst_ra = {n, p};
    assign x_addr = {xn, p[PL_LG-1:1]};
    assign x_wdata = st == TBW ? t_wd[RDC_W-1:0] : '0;

    // a number that does not exist counts as bad
    pst_t               q;
    logic [PB_W-1:0]    n_q;
    localparam pst_t    NO_BLOCK = '{stale: 1'b0, state: PB_BAD, lost: 2'd0, pec: '0};
    assign q = exists(n_q) || n_q == PB_W'(NX) ? pst_t'(pst_rd) : NO_BLOCK;

    // ------------------------------------------------------------ the entry after a reset
    assign lost_p = !exists(m.phys) || refd[m.phys];
    assign lost_o = !exists(m.old) || refd[m.old] || m.old == m.phys;
    always_comb begin
        fix      = m;
        fix.busy = 1'b0;
        fix.keep = m.keep && !lost_o;
        fix.old  = fix.keep ? m.old : '0;
        if (m.retired || m.blank || lost_p) fix = blank_map(!m.retired && lost_p ? NONE : m.phys);
        fix.retired = m.retired;
        fix.failed  = !m.retired && (m.failed || m.busy || lost_p);
    end

    // ------------------------------------------------------------ which block for page 0
    assign fly_a = j.er_v && j.er_phys == m.phys;
    assign ok_a  = a.state == PB_USED && !leaky(a, cfg_lost_limit) && !fly_a;
    assign ok_o  = m.keep && o.state == PB_USED && !leaky(o, cfg_lost_limit);
    assign wk_a  = a.state == PB_USED && leaky(a, cfg_lost_limit) && !fly_a;
    assign wk_o  = m.keep && o.state == PB_USED && leaky(o, cfg_lost_limit);
    assign stay  = cfg_wls == 2'b10 && !hold;                       // the host levels the wear
    assign low_a = m.blank && (!best_v || a.pec <= best.pec);       // nothing in it: as good as a free one
    always_comb
        if      (ok_a && (stay || low_a)) pick_nx = IP_A;
        else if (ok_o && stay)            pick_nx = IP_O;
        else if (best_v)                  pick_nx = MV_BEST;
        else if (ok_o)                    pick_nx = MV_O;
        else if (ok_a)                    pick_nx = IP_A;
        else                              pick_nx = NOBODY;

    // ------------------------------------------------------------ registers of a step
    logic to_erase;                                                 // Secure Erase wants this one
    // (a bad block without an erase is bad from the factory: hands off)
    assign to_erase = d.stale && (d.state != PB_BAD || d.pec != '0);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st   <= IDLE;
            d1_v <= 1'b0;
            d2_v <= 1'b0;
        end else begin
            st   <= nx;
            d1_v <= pst_re && st inside {SCN, SE2, W_P};
            d2_v <= d1_v;
        end
    always_ff @(posedge clk) begin
        n_q  <= n;
        d1_n <= n;
        d2_n <= d1_n;
        d    <= q;
        r    <= r_nx;
        if (jw) j <= jd;
        case (st)
            IDLE: begin
                n      <= '0;
                second <= 1'b0;
                t_sel  <= tb_sel;
                t_wd   <= tb_wdata;
                if (own) begin
                    {kind, b, p} <= {K_TB, tb_addr[B_W-1:0]};
                    n            <= PB_W'(tb_addr[B_W:PL_LG]);
                    xn           <= PB_W'(tb_addr[B_W:PL_LG]);
                end else if (uq_valid != '0) begin
                    kind   <= K_UE;
                    {b, p} <= uq_valid[0] ? uq_block[0]  : uq_block[1];
                    pg     <= uq_valid[0] ? uq_page[0]   : uq_page[1];
                    u_ret  <= uq_valid[0] ? uq_retire[0] : uq_retire[1];
                end else if (pick_w) begin
                    kind   <= K_WB;
                    wop    <= wq_op;
                    {b, p} <= wq_blk;
                    pg     <= wq_pg;
                end else begin
                    o_q    <= o_g;
                    b_o    <= {sj_b[Z_W-1:0], sj_pos[PL_LG +: ZB_LG]};
                    o_phys <= ov_phys[o_g[0]];
                    case (o_g)
                        3'd0, 3'd1: {kind, b, p} <= {K_OV, ov_block[o_g[0]]};
                        3'd2:       {kind, b, p} <= sj_op == AD_SWAP ? {K_SWAP, sj_a[Z_W-1:0], sj_pos[PL_LG+ZB_LG-1:0]}
                                                                     : {sj_op == AD_FREE ? K_FREE : K_CLEAR, sj_pos};
                        3'd3:       {kind, b, p} <= {K_MARK, ej_pos};
                        3'd4:       {kind, b, p} <= {K_SCRUB, {LB_W{1'b0}}, sc_p};
                        3'd5: begin
                                    {kind, b, p} <= {K_TB, tb_addr[B_W-1:0]};
                                    n            <= PB_W'(tb_addr[B_W:PL_LG]);
                                    xn           <= PB_W'(tb_addr[B_W:PL_LG]);
                        end
                        default:    {kind, b, p} <= {K_BQ, bq_block};
                    endcase
                end
            end
            RD1: if (kind == K_SWAP) {b, b_o} <= {b_o, b};
            RD2: begin
                m <= map_rd;
                j <= plr_rd;
                if (kind == K_SWAP) {b, b_o} <= {b_o, b};
            end
            RD3: m2 <= map_rd;
            DEC: begin
                xn    <= kind == K_SCRUB ? j.er_phys : kind == K_WB && opening && p0 ? j.op_phys : m.phys;
                n     <= kind == K_SCRUB ? (j.er_v ? j.er_phys : j.pos) : kind != K_WB ? m.phys
                         : wop == WB_OPEN ? '0 : opening && p0 ? j.op_phys : m.phys;
                s_end <= j.pos >= PB_W'(NX - STEP) || NX <= STEP ? PB_W'(NX) : j.pos + PB_W'(STEP);
            end
            F1: n <= m.phys;
            F2: begin
                x <= q;
                n <= m.old;
            end
            F3: a <= q;
            F4: o <= q;
            ACT: n <= '0;
            SWP: begin
                {m, m2}  <= {m2, m};
                {b, b_o} <= {b_o, b};
                second   <= 1'b1;
            end
            SCN, W_P: n <= n + 1'b1;
            SEL: pick <= pick_nx;
            SE1: hit_v <= 1'b0;
            SE2: if (n != s_end && !hit_v) n <= n + 1'b1;
            NON1: if (pw) a <= pd;
            NON2: if (pw) o <= pd;
            XR2: if (kind == K_TB) a <= q;
            W_PL: begin
                b     <= '0;
                refd  <= '0;
                holds <= '0;
                hosts <= '0;
                goods <= '0;
            end
            W_M2: m <= map_rd;
            W_M3: begin
                m <= fix;
                n <= fix.phys;
                if (!m.retired) begin
                    hosts <= hosts + 1'b1;
                    if (!lost_p) begin
                        refd[m.phys]  <= 1'b1;
                        holds[m.phys] <= !m.blank;
                    end
                    if (fix.keep) begin
                        refd[m.old]  <= 1'b1;
                        holds[m.old] <= 1'b1;
                    end
                end
            end
            W_M5: a <= q;
            W_M6: begin
                b <= b + 1'b1;
                n <= '0;
            end
            W_PE: p <= p + 1'b1;
            default: ;
        endcase
        if (st == IDLE && walk) p <= '0;
        if (w_good) goods <= goods + 1'b1;
        // the free block with the fewest erase cycles, and what becomes of the two that the entry names
        if (st inside {DEC, SC0}) begin
            best_v <= 1'b0;
            a      <= NO_BLOCK;                                     // unless the search comes past it
            o      <= NO_BLOCK;
        end
        if (d2_v && st inside {SCN, SC1, SC2}) begin
            if (d.state == PB_FREE && !(j.er_v && j.er_phys == d2_n) && (!best_v || d.pec < best.pec)) begin
                best_v <= 1'b1;
                best   <= d;
                best_n <= d2_n;
            end
            if (d2_n == m.phys) a <= d;
            if (d2_n == m.old)  o <= d;
        end
        if (d2_v && st == SE2 && !hit_v && to_erase) begin
            hit_v  <= 1'b1;
            best   <= d;
            best_n <= d2_n;
        end
    end

    // ------------------------------------------------------------ writes, one register after the decision
    logic w_over;                                                   // the walk comes to its end
    assign w_over = st == W_PE && p == '1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {map_we, ue_we, pst_we, plr_we, wa_valid, turn, walked, wk_seen, walk_done, tab_dirty} <= '0;
        else begin
            map_we    <= mw;
            ue_we     <= uw;
            pst_we    <= pw;
            plr_we    <= jw;
            wa_valid  <= wv;
            walk_done <= w_over;
            tab_dirty <= s_dec || s_ret;
            wk_seen   <= w_over || (wk_seen && walk);
            if (w_over) walked <= 1'b1;
            if (go && uq_valid == '0) turn <= pick_w;
        end
    always_ff @(posedge clk) begin
        map_wa <= {b, p};
        map_wd <= md;
        ue_wa  <= {b, p};
        ue_wd  <= ud;
        pst_wa <= {pn, p};
        pst_wd <= pd;
        plr_wa <= p;
        plr_wd <= jd;
        {wa_status, wa_info, wa_phys, wa_erase, wa_next} <= {ws, wi, wph, wer, wnx};
        if (jw) dry[p] <= jd.spare <= 0;
    end

    // ------------------------------------------------------------ jobs of the ADMIN commands
    localparam int S_W = ZB_LG + PL_LG;                             // blocks of a zone
    logic                ad_take, ej_co, sj_co;                     // behind the last block
    logic [B_W-1:0]      ej_nx, sj_nx;
    assign ad_take = ad_valid && ad_ready;
    // a zone that is not meant is passed over, one block of all planes per cycle
    assign {ej_co, ej_nx} = ej_in ? {1'b0, ej_pos} + 1'b1 : {{1'b0, ej_pos[B_W-1:PL_LG]} + 1'b1, {PL_LG{1'b0}}};
    always_comb begin
        {sj_co, sj_nx} = sj_in ? {1'b0, sj_pos} + 1'b1 : {{1'b0, sj_pos[B_W-1:PL_LG]} + 1'b1, {PL_LG{1'b0}}};
        if (sj_op == AD_SWAP) sj_co = sj_pos[S_W-1:0] == '1;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {ok_short, ok_erase, sj_v, ej_v, ib_valid, ib2_v, er_valid, sc_ok, ad_done} <= '0;
        end else begin
            ok_short <= walked && !own && !ad_take && !sj_v && !(ej_v && ej_mark);
            ok_erase <= walked && !own && !ad_take && !sj_v && !ej_v && !ad_stop;
            ad_done  <= st == JEND;
            if (ad_take && ad_op == AD_ERASE)      ej_v <= 1'b1;
            else if (st == JEND && o_q == 3'd3)    ej_v <= 1'b0;
            if (ad_take && ad_op != AD_ERASE)      sj_v <= 1'b1;
            else if (st == JEND && o_q != 3'd3)    sj_v <= 1'b0;

            if (ib_ready || !ib_valid) begin
                ib_valid <= ib2_v;
                ib2_v    <= 1'b0;
            end
            if (ib_new && !second) ib_valid <= 1'b1;                // it was free when the step began
            if (ib_new && second)  ib2_v    <= 1'b1;

            if (er_ready)           er_valid <= 1'b0;
            if (st == SEP && hit_v) er_valid <= 1'b1;

            // the next plane that wants something; not while a step may still change what one wants
            if (!ej_v || ej_mark || (go_o && o_g == 3'd4)) sc_ok <= 1'b0;
            else if (!(st != IDLE && kind == K_SCRUB))     sc_ok <= want[sc_p];
        end
    always_ff @(posedge clk) begin
        if (ad_take && ad_op == AD_ERASE) begin
            ej_zones <= ad_zones;
            ej_bad   <= none_such(ad_zones);
            ej_mark  <= !none_such(ad_zones);
            ej_left  <= none_such(ad_zones) ? '0 : 16'(NP * NX);
            ej_fin   <= '0;
            ej_pos   <= '0;
            ej_err   <= 2'd0;
        end
        if (ej_v && ej_mark && (ej_step || !ej_in)) begin
            ej_pos <= ej_nx;
            if (ej_co) ej_mark <= 1'b0;
        end
        if (ad_take && ad_op != AD_ERASE) begin
            sj_op    <= ad_op;
            sj_a     <= ad_a;
            sj_b     <= ad_b;
            sj_zones <= ad_zones;
            sj_pos   <= '0;
            sj_bad   <= ad_op == AD_SWAP ? ad_a == ad_b || (ad_a >> Z_W) != '0 || (ad_b >> Z_W) != '0 : none_such(ad_zones);
            sj_end   <= ad_op == AD_SWAP ? ad_a == ad_b || (ad_a >> Z_W) != '0 || (ad_b >> Z_W) != '0 : none_such(ad_zones);
        end else if (sj_v && !sj_end && (sj_step || !sj_in)) begin
            sj_pos <= sj_nx;
            sj_end <= sj_co;
        end
        if (st == JEND) begin
            ad_dop    <= o_q == 3'd3 ? AD_ERASE : sj_op;
            ad_status <= o_q == 3'd3 ? ej_st : {3'd0, sj_bad};
        end

        if (ib_ready || !ib_valid) ib_block <= ib2_blk;
        if (ib_new && !second)     ib_block <= {b, p};
        if (ib_new && second)      ib2_blk  <= {b, p};

        // second part of Secure Erase: every plane by itself, one erase at a time
        ej_cut <= ej_v && !ej_mark && (ej_cut || ad_stop);
        if (ej_v && ej_mark) begin
            sc_p <= '0;
            want <= '1;
        end else if ((go_o && o_g == 3'd4) || (!sc_ok && !want[sc_p] && !(st != IDLE && kind == K_SCRUB))) sc_p <= sc_p + 1'b1;
        if (ed_valid) begin
            want[ed_plane]   <= 1'b1;
            ed_bad[ed_plane] <= ed_fail;
        end
        if (st == SEP) begin
            er_plane <= p;
            er_phys  <= best_n;
            ej_left  <= ej_left - 16'(PB_W'((hit_v ? best_n : s_end) - j.pos));
            if (hit_v || s_end == PB_W'(NX)) want[p] <= 1'b0;
            if (!hit_v && s_end == PB_W'(NX)) ej_fin <= ej_fin + 1'b1;
        end
        if (st == DEC && kind == K_SCRUB && nx == IDLE) begin
            want[p] <= 1'b0;
            ej_fin  <= ej_fin + 1'b1;
        end
        if (st == ACT && kind == K_SCRUB) begin
            ej_left <= ej_left - 1'b1;
            if (ed_bad[p] && ej_err != 2'd2) ej_err <= x.state == PB_BAD ? 2'd3 : 2'd2;
        end
    end

    // ------------------------------------------------------------ answers to the registers and to hbf_boot
    phy_t phy;
    assign phy = '{state: a.state, lost: a.lost, pec: a.pec, reads: exists(xn) || kind == K_TB ? x_rdata[p[0]] : '0};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {bm_v, bm_ack, bq_ack, tb_rvalid} <= '0;
        else begin
            bm_v      <= st == BMR;
            bm_ack    <= st == BM1 && bm_cnt == '0;
            bq_ack    <= st == XR3 && kind == K_BQ;
            tb_rvalid <= kind == K_TB && st inside {XR3, DEC};
        end
    always_ff @(posedge clk) begin
        if (!bm_req)        bm_cnt <= '0;
        else if (st == BMR) bm_cnt <= bm_cnt + 1'b1;
        bm_out <= bm_blk[16:B_W] != '0;
        if (bm_v) bm_data <= {bm_out || map_rd.retired, bm_data[511:1]};
        if (st == XR3) begin
            bq_map <= m;
            bq_phy <= phy;
        end
        tb_rdata <= st == XR3 ? phy : 40'(m);
    end

    // ------------------------------------------------------------ events
    logic [2:0] evc;
    logic       lv_rdy;
    assign ev_room = evc <= 3'd2;                                   // a step has two at most
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                                evc <= '0;
        else if (evp != (lv_valid && lv_ready))    evc <= evp ? evc + 1'b1 : evc - 1'b1;
    hbf_fifo #(.W($bits(event_t)), .LG(2)) u_lv (
        .clk, .rst_n, .i_valid(evp), .i_ready(lv_rdy), .i_data(evd), .o_valid(lv_valid), .o_ready(lv_ready), .o_data(lv_event));

    // ------------------------------------------------------------ statistics, one cycle later
    logic               q_inc, q_max, q_dec, q_ret, q_good, q_bad, q_wret, q_clr;
    logic [PEC_W-1:0]   q_pec;
    logic               h_add, h_sub;                               // spare blocks: planes by their number
    logic [2:0]         h_new, h_old;
    logic [7:0][PL_LG:0] hist;
    function automatic logic [2:0] clamp(input logic signed [PB_W:0] v);
        return v < 0 ? 3'd0 : v > 7 ? 3'd7 : v[2:0];
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {q_inc, q_max, q_dec, q_ret, q_good, q_bad, q_wret, q_clr, h_add, h_sub} <= '0;
            {st_pec_sum, st_pec_max, st_good, st_bad, st_retired, st_spare_min}      <= '0;
            hist <= '0;
            idle <= 1'b0;
        end else begin
            q_inc  <= s_inc;
            q_max  <= s_max;
            q_dec  <= s_dec;
            q_ret  <= s_ret;
            q_good <= w_good;
            q_bad  <= w_bad;
            q_wret <= st == W_M3 && m.retired;
            q_clr  <= st == IDLE && nx == W_PL;
            h_add  <= jw && (st == W_PE || jd.spare != j.spare);
            h_sub  <= jw && st != W_PE && jd.spare != j.spare;
            if (q_clr) begin
                {st_pec_sum, st_pec_max, st_good, st_bad, st_retired} <= '0;
                hist <= '0;
            end else begin
                if      (q_good) st_pec_sum <= st_pec_sum + 32'(q_pec);
                else if (q_dec)  st_pec_sum <= st_pec_sum - 32'(q_pec);
                else if (q_inc)  st_pec_sum <= st_pec_sum + 1'b1;
                if (q_max && q_pec > st_pec_max) st_pec_max <= q_pec;
                if (q_good || q_dec) st_good <= q_good ? st_good + 1'b1 : st_good - 1'b1;
                if (q_bad || q_dec)  st_bad  <= st_bad + 1'b1;
                if (q_ret || q_wret) st_retired <= st_retired + 1'b1;
                for (int i = 0; i < 8; i++)
                    if ((h_add && h_new == 3'(i)) != (h_sub && h_old == 3'(i)))
                        hist[i] <= h_add && h_new == 3'(i) ? hist[i] + 1'b1 : hist[i] - 1'b1;
            end
            st_spare_min <= 3'd7;
            for (int i = 7; i >= 0; i--) if (hist[i] != '0) st_spare_min <= 3'(i);
            idle <= st == IDLE && walked && !own && !wq_v && !sj_v && !ej_v && !ib_valid && !ib2_v && uq_valid == '0 && ov_valid == '0;
        end
    always_ff @(posedge clk) begin
        q_pec <= s_pec;
        h_new <= clamp(jd.spare);
        h_old <= clamp(j.spare);
    end

`ifndef SYNTHESIS
    // verilator lint_off SYNCASYNCNET
    // What the write path has to keep to. The answer is an error then, but it should not come to that.
    always @(posedge clk) if (rst_n && st == DEC && kind == K_WB) begin
        w_open: assert (wop != WB_OPEN || !m.busy || m.retired) else $error("OPEN of block %0d.%0d, page %0d: the one before is not reported yet", b, p, pg);
        w_two:  assert (wop != WB_OPEN || !p0 || !j.op_v || m.retired) else $error("OPEN of block %0d.%0d: page 0 of block %0d is on its way in this plane", b, p, j.op_blk);
        w_done: assert (wop inside {WB_ASK, WB_OPEN} || m.busy) else $error("report %0d for block %0d.%0d, page %0d, that was not opened", wop, b, p, pg);
        w_page: assert (wop inside {WB_ASK, WB_OPEN} || !m.busy || m.retired || (opening || m.blank ? p0 : m.next == NEXT_W'(pg)))
                    else $error("report %0d for block %0d.%0d, page %0d instead of %0d", wop, b, p, pg, m.next);
        w_op:   assert (wop <= WB_ERFAIL && (wop != WB_ERFAIL || p0)) else $error("report %0d for page %0d", wop, pg);
    end
    // verilator lint_on SYNCASYNCNET
    always @(posedge clk) if (rst_n) begin
        e_fifo: assert (!evp || lv_rdy);
        e_left: assert (!ej_v || ej_mark || ej_left <= 16'(NP * NX));
    end
`endif
endmodule
`default_nettype wire
