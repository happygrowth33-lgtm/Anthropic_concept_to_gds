// hbf_wr_pln: the planes. Takes them away from the read path, one job each, and gives them back.
//
//   page of hbf_wr_dir (go_*), erase of a job of hbf_blk (er_*), page of the tables (lp_*, the plane is only lent)
//     -> a free plane: wr_busy up, WB_WAIT cycles, then wait for rd_lat = 0 and np_idle = 1
//     -> erase (page 0 and jobs) -> hbf_wr_ld: load and program -> np_idle again: np_fail counts -> report
//
// How long a plane is away from the read path: only TAKE planes at a time are taken without working yet, so none waits
// longer than for the loads of TAKE - 1 others (32 cycles each). The plane goes back in the cycle after the array is done,
// before the report; only the one of a page 0 stays until hbf_wr_dir says so (rel_*), because the read path may not see
// the block between its erase and the answer to DONE. Then it is left alone for 64 to 96 cycles. If a read waits for it by
// then (rd_pend), it is left alone until a sense has begun there: in a channel that is throttled many others may stand
// before that read. But not longer than 3 to 4 times 2**TURN cycles, so writes go on, too. A plane whose reads do not come
// to an end in 2**GIVE to 2**(GIVE+1) cycles is given up for now and tried again later: others go first.
//
// Pages and erases of jobs take turns if both want a plane. Each plane is a small state machine; one step at a time is
// done for all that need a shared resource (counters, memory, loader): 4 cycles per step, some 5 steps per page.
`default_nettype none
module hbf_wr_pln
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int TAKE   = 4,                   // planes that are taken and do not work yet
    parameter int WAIT   = 8,                   // pages behind OPEN that have not begun: they can not be given up any more
    parameter int WB_WAIT = 5,                  // cycles from wr_busy to the first look at rd_lat, 5 at least
    parameter int GIVE   = 12,
    parameter int TURN   = 16
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            idle,

    input  wire  [7:0]                      cfg_max_prog,   // 0 counts as 1, so that nothing that is open waits for ever
    input  wire  [7:0]                      cfg_max_erase,

    // hbf_wr_dir
    output logic                            pl_room,
    input  wire                             go_valid,
    input  wire  [UN_LG-1:0]                go_unit,
    input  wire  [LB_W+BLK_LG+PL_LG-1:0]    go_page,
    input  wire  [PB_W-1:0]                 go_phys,
    input  wire                             go_erase,       // a page 0; on a plane that is still kept: once more, elsewhere
    input  wire                             rel_valid,
    input  wire  [PL_LG-1:0]                rel_plane,
    output logic                            rp_valid,
    output logic [UN_LG-1:0]                rp_unit,
    output logic [1:0]                      rp_kind,        // 1 programmed, 2 program failed, 3 erase failed

    // hbf_blk
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,
    output logic [PL_LG-1:0]                ed_plane,
    output logic                            ed_fail,

    // hbf_boot
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,
    output logic                            lp_gnt,

    // read path, core dies
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    input  wire  [(1<<PL_LG)-1:0]           rd_pend,        // reads wait for the plane or use it
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,

    // hbf_wr_ld
    input  wire  [1:0]                      ld_room,        // per channel: would take a load
    input  wire  [1:0]                      ec_room,        // or an erase
    output logic                            ld_valid,
    input  wire                             ld_ready,
    output logic [UN_LG-1:0]                ld_unit,
    output logic [PL_LG-1:0]                ld_plane,
    output logic [BLK_LG-1:0]               ld_pg,
    output logic [PB_W-1:0]                 ld_phys,
    output logic                            ec_valid,
    input  wire                             ec_ready,
    output logic [PL_LG-1:0]                ec_plane,
    output logic [PB_W-1:0]                 ec_phys,
    input  wire  [1:0]                      wc_taken,       // hbf_cmd has taken a command for this plane
    input  wire  [1:0][PL_LG-1:0]           wc_plane,

    // memory: what is to be done, {job or page, plane}
    output logic                            in_we,
    output logic [PL_LG:0]                  in_waddr,
    output logic [UN_LG+PB_W+LB_W+BLK_LG-1:0] in_wdata,
    output logic                            in_re,
    output logic [PL_LG:0]                  in_raddr,
    input  wire  [UN_LG+PB_W+LB_W+BLK_LG-1:0] in_rdata,

    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_pages,
    output logic [31:0]                     st_erases
);
    localparam int NP = 1 << PL_LG;
    localparam int SW = $clog2(WB_WAIT + 3);
    localparam logic [SW-1:0] LOOK = SW'(WB_WAIT), LOST = SW'(WB_WAIT + 2);
    typedef logic [PL_LG-1:0] plane_t;
    typedef struct packed {
        logic [UN_LG-1:0]   unit;
        logic [PB_W-1:0]    phys;
        logic [LB_W-1:0]    blk;
        logic [BLK_LG-1:0]  pg;
    } info_t;
    typedef enum logic [2:0] {
        P_FREE,                                 // of the read path
        P_TAKE,                                 // wr_busy is up, reads may still be under way
        P_GOT,                                  // ours, waits for the loader or for a place in the list of commands
        P_CMD,                                  // command on its way to hbf_cmd
        P_RUN,                                  // the array works
        P_END,                                  // it is done, report
        P_KEPT,                                 // page 0: waits for hbf_wr_dir
        P_REST
    } pst_t;
    typedef enum logic [1:0] {K_PROG, K_ERASE, K_JOB, K_LEND} kind_t;
    typedef enum logic [2:0] {O_LOAD, O_AFTER, O_ERASE, O_END, O_TAKE, O_GIVE, O_LEND, O_BACK} op_t;
    typedef enum logic [1:0] {E_PICK, E_SEL, E_RD, E_ACT} est_t;

    // ------------------------------------------------------------ per plane
    pst_t  [NP-1:0]         st;
    kind_t [NP-1:0]         kd;
    logic  [NP-1:0][SW-1:0] sub;                // cycles or ticks in P_TAKE and P_REST. P_GOT: 0 if the plane was kept
    logic  [NP-1:0]         own;
    logic  [NP-1:0]         pu, pz;             // a page is here, and it is a page 0
    logic  [NP-1:0]         pe;                 // a job wants an erase
    logic  [NP-1:0]         jl;                 // the last one was a job
    logic  [NP-1:0]         bad;
    logic  [NP-1:0]         job;                // the next one is a job
    logic  [NP-1:0]         had;                // P_REST: the reads have had their turn
    logic  [NP-1:0]         nw;                 // taken, but nothing has begun there yet
    logic  [NP-1:0]         lat_q, pnd_q, idl_q, fl_q;
    assign wr_busy = own;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            lat_q <= '1;
            pnd_q <= '0;
            idl_q <= '0;
        end else begin
            lat_q <= rd_lat;
            pnd_q <= rd_pend;
            idl_q <= np_idle;
        end
    always_ff @(posedge clk) fl_q <= np_fail;

    // ------------------------------------------------------------ requests
    logic [5:0][NP-1:0]     rq;
    logic [5:0]             any;
    logic                   can_pg, can_er, can_tk, after;
    logic                   lend_on;            // a plane is lent, or being taken for that
    plane_t                 lnp, lnp_n;         // this one,
    logic                   lsame;              // and it is still wanted
    logic                   lrq, lend_rq, back_rq;
    always_comb
        for (int p = 0; p < NP; p++) begin
            job[p]           = pe[p] && (!pu[p] || !jl[p]);
            rq[O_LOAD][p]    = st[p] == P_GOT && kd[p] == K_PROG && !pz[p] && ld_room[p % 2];
            rq[O_AFTER][p]   = st[p] == P_GOT && kd[p] == K_PROG &&  pz[p] && ld_room[p % 2] && can_pg;
            rq[O_ERASE][p]   = st[p] == P_GOT && (kd[p] == K_ERASE || kd[p] == K_JOB) && ec_room[p % 2] && (sub[p] != '0 || can_er);
            rq[O_END][p]     = st[p] == P_END && !(bad[p] && we_valid);
            rq[O_TAKE][p]    = st[p] == P_FREE && (pu[p] || pe[p]) && can_tk && (job[p] || pz[p] ? can_er : can_pg && !after)
                               && !(lrq && lp_plane == plane_t'(p));
            rq[O_GIVE][p]    = st[p] == P_TAKE && sub[p] == LOST;
        end
    // a page 0 whose erase is done waits for the loader: no new planes for programs until it is served
    logic [NP-1:0]          aft;
    always_comb for (int p = 0; p < NP; p++) aft[p] = st[p] == P_GOT && kd[p] == K_PROG && pz[p];

    // ------------------------------------------------------------ one step at a time
    est_t                   est;
    op_t                    op;
    logic                   hit, rr_any, act;
    plane_t                 ix, rr_idx;
    kind_t                  s_kd, t_kd;
    logic                   s_job, s_z, s_new, s_bad, s_ok;
    pst_t                   s_st;
    info_t                  q;
    logic [7:0]             n_prog, n_er, lim_pg, lim_er;
    logic [$clog2(TAKE+1)-1:0] n_take;
    logic [$clog2(WAIT+3)-1:0] n_wait;
    hbf_rr #(.N(NP)) u_rr (.clk, .rst_n, .req(rq[op < O_LEND ? op : O_LOAD]), .any(rr_any), .idx(rr_idx),
                           .done(act && op == O_TAKE), .done_idx(ix));
    assign back_rq = lend_on && !lsame;                             // it is over, or the next loan is another plane
    assign lnp_n   = act && op == O_LEND ? ix : lnp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            est   <= E_PICK;
            any   <= '0;
            after <= 1'b0;
            lrq   <= 1'b0;
            lsame <= 1'b0;
            lend_rq <= 1'b0;
        end else begin
            for (int i = 0; i < 6; i++) any[i] <= |rq[i];
            after <= |aft;
            lrq   <= lp_req;
            lsame <= lp_req && lp_plane == lnp_n;
            lend_rq <= lrq && !lend_on && st[lp_plane] == P_FREE;       // until then the others go on, and nothing new begins there
            case (est)
            E_PICK:  if (any != '0 || lend_rq || back_rq) est <= E_SEL;
            E_SEL:   est <= E_RD;
            E_RD:    est <= hit ? E_ACT : E_PICK;
            default: if (!(ld_valid && !ld_ready) && !(ec_valid && !ec_ready)) est <= E_PICK;
            endcase
        end
    always_ff @(posedge clk) begin
        if (est == E_PICK)
            op <= any[O_LOAD]  ? O_LOAD : any[O_AFTER] ? O_AFTER : any[O_ERASE] ? O_ERASE : any[O_END] ? O_END :
                  back_rq ? O_BACK : lend_rq ? O_LEND : any[O_GIVE] ? O_GIVE : O_TAKE;
        if (est == E_SEL) begin
            ix  <= op == O_LEND ? lp_plane : op == O_BACK ? lnp : rr_idx;
            hit <= op == O_LEND || op == O_BACK || rr_any;
        end
        if (est == E_RD) begin
            s_kd  <= kd[ix];
            s_job <= job[ix];
            s_z   <= pz[ix];
            s_new <= sub[ix] != '0;
            s_bad <= bad[ix];
            s_ok  <= job[ix] || pz[ix] ? can_er : can_pg;       // can_* follow a step within 2 cycles, the next E_RD comes after 3
            s_st  <= st[ix];
        end
    end
    assign in_re    = est == E_RD;
    assign in_raddr = {kd[ix] == K_JOB, ix};
    assign q        = in_rdata;

    assign t_kd     = s_job ? K_JOB : s_z ? K_ERASE : K_PROG;
    always_comb begin
        ld_valid = est == E_ACT && (op == O_LOAD || op == O_AFTER);
        ec_valid = est == E_ACT && op == O_ERASE;
        act      = est == E_ACT;
        case (op)
        O_LOAD, O_AFTER: act = act && ld_ready;
        O_ERASE:         act = act && ec_ready;
        O_TAKE:          act = act && s_ok;
        O_LEND:          act = act && !lend_on && s_st == P_FREE;
        O_BACK:          act = act && back_rq;      // it may be wanted again by now
        default: ;
        endcase
    end
    assign ld_unit  = q.unit;
    assign ld_plane = ix;
    assign ld_pg    = q.pg;
    assign ld_phys  = q.phys;
    assign ec_plane = ix;
    assign ec_phys  = q.phys;

    // ------------------------------------------------------------ the planes themselves
    logic [TURN-1:0]        pre;
    logic                   tick_s, tick_l, tick_x;     // every 32 cycles, 2**GIVE, 2**TURN
    logic [1:0]             wt;
    logic [1:0][PL_LG-1:0]  wt_p;
    assign tick_s = &pre[4:0];
    assign tick_l = &pre[GIVE-1:0];
    assign tick_x = &pre;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pre     <= '0;
            wt      <= '0;
            {own, pu, pz, pe, jl, had, nw} <= '0;
            lend_on <= 1'b0;
            lp_gnt  <= 1'b0;
            for (int p = 0; p < NP; p++) begin
                st[p]  <= P_FREE;
                kd[p]  <= K_PROG;
                sub[p] <= '0;
            end
        end else begin
            pre <= pre + 1'b1;
            wt  <= wc_taken;
            for (int p = 0; p < NP; p++) begin
                had[p] <= st[p] == P_REST && (had[p] || lat_q[p]);
                case (st[p])
                P_TAKE:
                    if (sub[p] < LOOK) sub[p] <= sub[p] + 1'b1;
                    else if (sub[p] != LOST) begin
                        if (!lat_q[p] && idl_q[p]) st[p] <= P_GOT;
                        else if (tick_l)           sub[p] <= sub[p] + 1'b1;
                    end
                P_CMD:
                    if (wt[p % 2] && wt_p[p % 2] == plane_t'(p)) begin
                        st[p] <= P_RUN;
                        nw[p] <= 1'b0;
                    end
                P_RUN:
                    if (idl_q[p]) begin
                        st[p] <= P_END;
                        if (kd[p] == K_JOB || !pz[p]) own[p] <= 1'b0;
                    end
                P_REST:
                    if (sub[p] < SW'(3)) begin
                        if (tick_s) sub[p] <= sub[p] + 1'b1;
                    end else if (!pnd_q[p] || had[p] || sub[p] == SW'(7)) st[p] <= P_FREE;
                    else if (tick_x) sub[p] <= sub[p] + 1'b1;
                default: ;
                endcase
                if (er_valid && er_ready && er_plane == plane_t'(p)) pe[p] <= 1'b1;
                if (go_valid && go_page[PL_LG-1:0] == plane_t'(p)) begin
                    pu[p] <= 1'b1;
                    pz[p] <= go_erase;
                    if (st[p] == P_KEPT) begin
                        st[p]  <= P_GOT;
                        kd[p]  <= K_ERASE;
                        sub[p] <= '0;
                    end
                end
                if (rel_valid && rel_plane == plane_t'(p)) begin
                    own[p] <= 1'b0;
                    st[p]  <= P_REST;
                    sub[p] <= '0;
                    pu[p]  <= 1'b0;
                    jl[p]  <= 1'b0;
                end
            end
            if (act)
                case (op)
                O_LOAD, O_AFTER, O_ERASE: st[ix] <= P_CMD;
                O_END:
                    if (s_kd == K_ERASE && !s_bad) begin
                        st[ix] <= P_GOT;
                        kd[ix] <= K_PROG;
                    end else if (s_kd != K_JOB && s_z)
                        st[ix] <= P_KEPT;
                    else begin
                        st[ix]  <= P_REST;
                        sub[ix] <= '0;
                        jl[ix]  <= s_kd == K_JOB;
                        if (s_kd == K_JOB) pe[ix] <= 1'b0;
                        else               pu[ix] <= 1'b0;
                    end
                O_TAKE, O_LEND: begin
                    st[ix]  <= P_TAKE;
                    sub[ix] <= '0;
                    own[ix] <= 1'b1;
                    nw[ix]  <= op == O_TAKE;
                    kd[ix]  <= op == O_LEND ? K_LEND : t_kd;
                    if (op == O_LEND) lend_on <= 1'b1;
                end
                default: begin                  // O_GIVE, O_BACK
                    st[ix]  <= P_REST;
                    sub[ix] <= '0;
                    own[ix] <= 1'b0;
                    nw[ix]  <= 1'b0;
                    if (s_kd == K_LEND) lend_on <= 1'b0;
                end
                endcase
            lp_gnt <= lend_on && lsame && st[lnp] == P_GOT;
        end
    always_ff @(posedge clk) begin
        wt_p <= wc_plane;
        for (int p = 0; p < NP; p++) if (st[p] == P_RUN && idl_q[p]) bad[p] <= fl_q[p];
        lnp <= lnp_n;
    end

    // ------------------------------------------------------------ how many
    typedef logic [$clog2(TAKE+1)-1:0] nt_t;
    logic       ended, given;
    logic [1:0] begun;                          // of this channel a plane that was counted in n_take works now
    assign ended = act && op == O_END;
    assign given = act && op == O_GIVE;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {n_prog, n_er, n_take, n_wait} <= '0;
            {can_pg, can_er, can_tk, pl_room} <= '0;
            begun <= '0;
            idle <= 1'b0;
        end else begin
            if ((act && op == O_TAKE && t_kd == K_PROG) || (act && op == O_AFTER))              n_prog <= n_prog + 1'b1;
            else if ((ended || given) && s_kd == K_PROG)                                        n_prog <= n_prog - 1'b1;
            if ((act && op == O_TAKE && t_kd != K_PROG) || (act && op == O_ERASE && !s_new))     n_er <= n_er + 1'b1;
            else if ((ended || given) && (s_kd == K_ERASE || s_kd == K_JOB))                    n_er <= n_er - 1'b1;
            for (int c = 0; c < 2; c++) begun[c] <= wt[c] && nw[wt_p[c]];
            n_take <= n_take + nt_t'(act && op == O_TAKE) - nt_t'(given && s_kd != K_LEND) - nt_t'(begun[0]) - nt_t'(begun[1]);
            if (go_valid != (act && (op == O_LOAD || (op == O_ERASE && s_kd == K_ERASE))))
                n_wait <= go_valid ? n_wait + 1'b1 : n_wait - 1'b1;
            can_pg  <= n_prog < lim_pg;
            can_er  <= n_er < lim_er;
            can_tk  <= int'(n_take) < TAKE;
            pl_room <= int'(n_wait) < WAIT;
            idle    <= pu == '0 && pe == '0 && !go_valid;
        end
    always_ff @(posedge clk) begin
        lim_pg <= cfg_max_prog  == '0 ? 8'd1 : cfg_max_prog;
        lim_er <= cfg_max_erase == '0 ? 8'd1 : cfg_max_erase;
    end

    // ------------------------------------------------------------ what is to be done
    assign er_ready = !go_valid;
    assign in_we    = go_valid || er_valid;
    always_comb begin
        in_waddr = {1'b1, er_plane};
        in_wdata = {UN_LG'(0), er_phys, (LB_W+BLK_LG)'(0)};
        if (go_valid) begin
            in_waddr = {1'b0, go_page[PL_LG-1:0]};
            in_wdata = {go_unit, go_phys, go_page[PL_LG +: LB_W+BLK_LG]};
        end
    end

    // ------------------------------------------------------------ reports
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rp_valid  <= 1'b0;
            ed_valid  <= 1'b0;
            we_valid  <= 1'b0;
            st_pages  <= '0;
            st_erases <= '0;
        end else begin
            rp_valid <= ended && (s_kd == K_PROG || (s_kd == K_ERASE && s_bad));
            ed_valid <= ended && s_kd == K_JOB;
            if (ended && s_kd != K_JOB && s_bad) we_valid <= 1'b1;
            else if (we_ready)                   we_valid <= 1'b0;
            if (ended && !s_bad && s_kd == K_PROG) st_pages  <= st_pages + 1'b1;
            if (ended && !s_bad && s_kd != K_PROG) st_erases <= st_erases + 1'b1;
        end
    always_ff @(posedge clk) begin
        rp_unit  <= q.unit;
        rp_kind  <= s_kd == K_ERASE ? 2'd3 : s_bad ? 2'd2 : 2'd1;
        ed_plane <= ix;
        ed_fail  <= s_bad;
        if (!we_valid)
            we_event <= '{kind: s_kd == K_ERASE ? EV_ERASE : EV_PROG, code: 4'h7, info: 3'd0, lvl: 3'd0, phys: q.phys,
                          page: PAGE_W'({q.blk, q.pg, ix})};
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_go:   assert property (@(posedge clk) disable iff (!rst_n)
        go_valid |-> st[go_page[PL_LG-1:0]] == P_KEPT ? go_erase : !pu[go_page[PL_LG-1:0]]) else $error("two pages for a plane");
    a_rel:  assert property (@(posedge clk) disable iff (!rst_n) rel_valid |-> st[rel_plane] == P_KEPT) else $error("plane not kept");
    a_er:   assert property (@(posedge clk) disable iff (!rst_n) er_valid |-> !pe[er_plane]) else $error("two erases for a plane");
    a_cmd:  assert property (@(posedge clk) disable iff (!rst_n) wt[0] |-> st[wt_p[0]] == P_CMD);
    a_cmd1: assert property (@(posedge clk) disable iff (!rst_n) wt[1] |-> st[wt_p[1]] == P_CMD);
    a_own:  assert property (@(posedge clk) disable iff (!rst_n) act && (op == O_LOAD || op == O_AFTER || op == O_ERASE) |-> own[ix] && s_st == P_GOT);
    a_end:  assert property (@(posedge clk) disable iff (!rst_n) act && op == O_END |-> s_st == P_END);
    a_cnt:  assert property (@(posedge clk) disable iff (!rst_n) idle |-> n_prog == '0 && n_er == '0 && n_take == '0 && n_wait == '0);
    a_take: assert property (@(posedge clk) disable iff (!rst_n) $countones(nw) <= TAKE) else $error("too many planes taken in advance");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
