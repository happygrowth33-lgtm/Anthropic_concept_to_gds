// hbf_blk_eng: the tables of the blocks stay right, whatever is asked in whatever order.
//
//   a_lost    a lost page counts exactly once, in the physical block it was read from, however close the next one follows (1.10)
//   a_retire  a block of the host is retired once, by a command that wants to write its page 0; the command is told, one event;
//             it stays retired
//   a_alter   every change of an entry of a physical block starts from its present contents: nothing is lost or doubled
//   a_bad     a bad block stays bad
//   a_own     no physical block belongs to two blocks of the host
//   a_safe    no block is erased, by a write or by Secure Erase, while a block of the host can still be read in it
//   a_erase   only a page 0 is told to erase its block first
//   a_weak    no new contents go into a block that has lost cfg_lost_limit pages
//
// One block of the host fb and one physical block fx of its plane are followed, any ones. The three tables are open:
// these two entries and the word of the plane are kept here, what is read from other places is open, but satisfies the
// same rules. They are asserted for the followed ones after every step, and these are any ones: so nothing is assumed
// for a step that is not proven for the steps before. The tables begin with any contents that satisfy the rules.
// Two ways to run it. From the reset, over any mix of steps, to a limited depth. And STEPS: one single step from IDLE on, from
// any contents of the tables and of all other registers; all the steps are shorter than the depth of this run (a_len), so this
// is a proof for all times, by induction over the steps.
// The write path keeps to what is proven for hbf_wr_dir: one page per plane is between its OPEN and its end, and what is reported
// is this page (a_open, a_rep there; r_wb here).
// Not covered: the walk after a start and the time in which hbf_boot has the tables (`own`).
`default_nettype none
module blk_eng_props import hbf_pkg::*, hbf_mgt_pkg::*; #(
    parameter int PL_LG = 2, parameter int BLK_LG = 1, parameter int LB_W = 2, parameter int SPARES = 1
) (
    input wire                          clk, rst_n, walk, own, tb_we, walked,
    input wire [1:0]                    cfg_lost_limit,
    input wire [1:0]                    uq_valid, uq_ready,
    input wire [1:0][LB_W+PL_LG-1:0]    uq_block,
    input wire [1:0][BLK_LG-1:0]        uq_page,
    input wire                          map_re, map_we, pst_re, pst_we, plr_re, plr_we,
    input wire [LB_W+PL_LG-1:0]         map_ra, map_wa,
    input wire map_t                    map_rd, map_wd, m,
    input wire [PB_W+PL_LG-1:0]         pst_ra, pst_wa,
    input wire [PEC_W+4:0]              pst_rd, pst_wd,
    input wire [PL_LG-1:0]              plr_ra, plr_wa, p, er_plane,
    input wire [LB_W+5*PB_W+BLK_LG+2:0] plr_rd, plr_wd,
    input wire [LB_W-1:0]               b,
    input wire [2:0]                    wop,
    input wire [BLK_LG-1:0]             pg,
    input wire                          mw, wv, wer, evp, second, wa_valid, wa_erase, er_valid,
    input wire [3:0]                    ws, wa_status,
    input wire [PB_W-1:0]               wa_phys, er_phys,
    input wire map_t                    md,
    input wire event_t                  evd,
    input wire [1:0]                    d_v,
    input wire [3:0]                    kind,
    input wire                          in_idle, in_rd3, in_dec, is_ue, is_clear, is_swap, is_wb, has_m, leaves, waits, quiet
);
    localparam int B_W = LB_W + PL_LG;
    localparam int NX  = (1 << LB_W) + SPARES;
    localparam logic [PB_W-1:0] NONE = '1;
    typedef logic [PB_W-1:0] pb_t;
    typedef struct packed {logic stale; pb_state_t state; logic [1:0] lost; logic [PEC_W-1:0] pec;} pst_t;
    typedef struct packed {
        logic op_v; logic [LB_W-1:0] op_blk; pb_t op_phys; logic er_v; pb_t er_phys, pos;
        logic signed [PB_W:0] spare; pb_t lu_phys; logic [BLK_LG-1:0] lu_page;
    } plr_t;

    // ------------------------------------------------------------ the rules
    function automatic logic names(input map_t e, input pb_t x);                    // the entry e has the block x; a retired one has none
        return x < pb_t'(NX) && !e.retired && (e.phys == x || (e.keep && e.old == x));
    endfunction
    function automatic logic reads(input map_t e, input pb_t x);                    // and there are contents of it in x
        return x < pb_t'(NX) && ((!e.blank && e.phys == x) || (e.keep && e.old == x));
    endfunction
    function automatic logic apart(input map_t e, input map_t f);
        return f.retired || (!names(e, f.phys) && !(f.keep && names(e, f.old)));
    endfunction
    function automatic logic fine(input map_t e);                                   // an entry by itself
        return (!e.retired || (e.blank && !e.busy && !e.failed))
            && (!e.blank || (!e.keep && !e.over && e.next == '0))
            && (e.blank || (e.next != '0 && e.next <= NEXT_W'(1 << BLK_LG)))
            && (!e.keep || (e.old != e.phys && e.old < pb_t'(NX) && e.next < NEXT_W'(1 << BLK_LG)))
            && (e.phys < pb_t'(NX) || (e.blank && e.phys == NONE));
    endfunction
    function automatic logic here(input map_t e, input logic [LB_W-1:0] blk, input plr_t j);    // page 0 is on its way into the same block
        return e.busy && e.blank && !(j.op_v && j.op_blk == blk);
    endfunction
    function automatic logic clean(input map_t e, input logic [LB_W-1:0] blk, input pb_t n, input pst_t x, input plr_t j);
        return !here(e, blk, j) || e.phys != n || (x.state == PB_USED && !x.stale);
    endfunction
    // an entry of the host and an entry of a physical block; ... and the word of the plane; a physical block and that word
    function automatic logic m_x(input map_t e, input pb_t n, input pst_t x);
        return (!names(e, n) || x.state != PB_FREE) && (!reads(e, n) || !x.stale);
    endfunction
    function automatic logic m_j(input map_t e, input logic [LB_W-1:0] blk, input plr_t j);
        return (!j.op_v || (!names(e, j.op_phys) && (j.op_blk != blk || (e.busy && !e.retired)))) && (!j.er_v || !reads(e, j.er_phys))
            && (!e.busy || e.phys < pb_t'(NX) || (j.op_v && j.op_blk == blk))       // a page on its way has a place to go to
            && !(here(e, blk, j) && j.er_v && j.er_phys == e.phys);                 // that nobody erases
    endfunction
    function automatic logic x_j(input pb_t n, input pst_t x, input plr_t j);
        return x.state != PB_TABLE && (!j.op_v || j.op_phys != n || (x.state == PB_USED && !x.stale));
    endfunction
    function automatic logic by_itself(input plr_t j);
        return (!j.op_v || j.op_phys < pb_t'(NX)) && (!j.er_v || (j.er_phys < pb_t'(NX) && !(j.op_v && j.op_phys == j.er_phys)));
    endfunction

    // the page of the plane that is on its way: its block is busy, no other one is; a page 0 goes into a new block (j.op_*) or into its own
    typedef struct packed {logic v; logic [LB_W-1:0] blk; logic [BLK_LG-1:0] pg;} io_t;
    function automatic logic m_i(input map_t e, input logic [LB_W-1:0] blk, input plr_t j, input io_t i);
        return e.busy == (i.v && i.blk == blk) && (!e.busy || (e.blank || (j.op_v && j.op_blk == blk) ? i.pg == '0 : e.next == NEXT_W'(i.pg)));
    endfunction
    function automatic logic j_i(input plr_t j, input io_t i);
        return !j.op_v || (i.v && i.pg == '0 && i.blk == j.op_blk);
    endfunction

    // ------------------------------------------------------------ tables: the two followed entries and the word of the plane
    logic               seen, began;                    // the reset has been; the first cycle after it
`ifdef STEPS
    logic [5:0]         n;                              // cycles of this step
    logic [1:0]         w;                              // of them, waiting for hbf_blk_rdc
    initial {seen, began, n, w} = {1'b1, 1'b1, 8'd0};
    always_ff @(posedge clk) begin
        began <= 1'b0;
        n     <= n + 6'(!in_idle);
        w     <= w + 2'(waits);
    end
`else
    initial seen = 1'b0;
    always_ff @(posedge clk) begin
        if (!rst_n) seen <= 1'b1;
        began <= !rst_n;
    end
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);
`endif
    logic [B_W-1:0]     fb, fb_open;
    pb_t                fx, fx_open;
    map_t               gm, gm_open, gm_q;
    pst_t               gx, gx_open, gx_q;
    plr_t               gj, gj_open, gj_q;
    io_t                io, io_open;
    wire  [PL_LG-1:0]   fp = fb[PL_LG-1:0];
    logic               rm_q, ro_q, rx_q, ry_q, rj_q;   // read in the last cycle: entry fb, another one of the plane, fx, another one, the plane
    logic [B_W-1:0]     a_q, a_qq;                      // addresses of the last two reads of the table of the host
    pb_t                n_q;
    logic               hm_q;                           // m is the entry of the block in work, in the plane that was read
    map_t               m_q;
    logic [LB_W-1:0]    b_q;
    always_ff @(posedge clk) begin
        if (!rst_n) {fb, fx, gm, gx, gj, io} <= {fb_open, fx_open, gm_open, gx_open, gj_open, io_open};
        else begin
            if (wv && is_wb && p == fp) begin           // the answer
                if (wop == WB_OPEN && ws == 4'd0)                              io   <= {1'b1, b, pg};
                if (wop inside {WB_DONE, WB_FAIL} || (wop == WB_ERFAIL && ws != 4'd0)) io.v <= 1'b0;
            end
            if (map_we && map_wa == fb)       gm <= map_wd;
            if (pst_we && pst_wa == {fx, fp}) gx <= pst_wd;
            if (plr_we && plr_wa == fp)       gj <= plr_wd;
        end
        {gm_q, gx_q, gj_q, m_q, b_q} <= {gm, gx, gj, m, b};
        rm_q <= rst_n && map_re && map_ra == fb;
        ro_q <= rst_n && map_re && map_ra[PL_LG-1:0] == fp && map_ra != fb;
        rx_q <= rst_n && pst_re && pst_ra == {fx, fp};
        ry_q <= rst_n && pst_re && pst_ra[PL_LG-1:0] == fp && pst_ra != {fx, fp};
        rj_q <= rst_n && plr_re && plr_ra == fp;
        {a_q, a_qq} <= {map_ra, a_q};
        n_q  <= pst_ra[PL_LG +: PB_W];
        hm_q <= has_m && pst_re && pst_ra[PL_LG-1:0] == p;
    end
    wire pst_t xr = pst_rd, xw = pst_wd;
    wire plr_t jr = plr_rd;
    logic same_lim;                                     // the limit has not been changed since the start
    logic [1:0] lim_q;
    function automatic logic leaky(input pst_t x);
        return cfg_lost_limit != 2'd0 && x.lost >= cfg_lost_limit;
    endfunction
    always_ff @(posedge clk) begin
        lim_q    <= cfg_lost_limit;
        same_lim <= !rst_n || (same_lim && cfg_lost_limit == lim_q);
    end
    wire same = same_lim && (cfg_lost_limit == lim_q || began);

    wire rules = fine(gm) && by_itself(gj) && m_x(gm, fx, gx) && m_j(gm, fb[PL_LG +: LB_W], gj) && x_j(fx, gx, gj)
                 && clean(gm, fb[PL_LG +: LB_W], fx, gx, gj) && m_i(gm, fb[PL_LG +: LB_W], gj, io) && j_i(gj, io)
                 && !(same && gx.state == PB_FREE && leaky(gx))
                 && (!(er_valid && er_plane == fp) || (gj.er_v && gj.er_phys == er_phys));     // an erase that is offered is in the table

    always @(posedge clk) begin
        r_mode:  assume (!walk && !own && !tb_we && walked);
        r_exist: assume (fx < pb_t'(NX));
        if (began && rst_n) r_start: assume (rules);
        // what is read is what was written last; other entries satisfy the rules, too
        r_map:   assume (!rm_q || map_rd == gm_q);
        r_other: assume (!ro_q || (fine(map_rd) && apart(map_rd, gm_q) && m_x(map_rd, fx, gx_q) && m_j(map_rd, a_q[PL_LG +: LB_W], gj_q)
                                 && clean(map_rd, a_q[PL_LG +: LB_W], fx, gx_q, gj_q) && m_i(map_rd, a_q[PL_LG +: LB_W], gj_q, io)));
        r_pair:  assume (!(in_rd3 && a_q != a_qq) || (fine(map_rd) && apart(map_rd, m)));
        r_pst:   assume (!rx_q || pst_rd == gx_q);
        r_pst_o: assume (!ry_q || n_q >= pb_t'(NX) || (m_x(gm_q, n_q, xr) && x_j(n_q, xr, gj_q) && clean(gm_q, fb[PL_LG +: LB_W], n_q, xr, gj_q) && !(same && xr.state == PB_FREE && leaky(xr))));
        r_pst_m: assume (!hm_q || n_q >= pb_t'(NX) || (xr.state != PB_TABLE && m_x(m_q, n_q, xr) && (p != fp || clean(m_q, b_q, n_q, xr, gj_q))));
        r_plr:   assume (!rj_q || plr_rd == gj_q);
        // what the write path keeps to
        r_op: assume (!(in_dec && is_wb) || (wop <= WB_ERFAIL && (wop != WB_ERFAIL || pg == '0)));
        r_wb: assume (!(in_dec && is_wb && p == fp) || wop == WB_ASK || (wop == WB_OPEN ? !io.v : io.v && io.blk == b && io.pg == pg));
    end

    // ------------------------------------------------------------ a lost page
    logic               lp_v, ex_v, ck_v, ex_cnt;
    logic [BLK_LG-1:0]  lp_pg, ex_pg;
    logic [1:0]         ex_lost;
    pb_t                at, ex_at;
    logic               counts;
    assign at     = gm.keep && NEXT_W'(lp_pg) >= gm.next ? gm.old : gm.phys;
    assign counts = !gm.retired && !gm.blank && !gm.over && at == fx && gx.state == PB_USED && !(gj.lu_phys == at && gj.lu_page == lp_pg);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {lp_v, ex_v, ck_v} <= '0;
        else begin
            lp_v <= (uq_valid[0] && uq_ready[0] && uq_block[0] == fb) || (uq_valid[1] && uq_ready[1] && uq_block[1] == fb);
            ex_v <= lp_v || (ex_v && !in_idle);         // from the second cycle of the step on, when the writes before it have landed
            ck_v <= ex_v && in_idle;                    // its own writes have landed
        end
    always_ff @(posedge clk) begin
        lp_pg <= uq_valid[0] && uq_ready[0] ? uq_page[0] : uq_page[1];
        if (lp_v) begin
            ex_cnt  <= counts;
            ex_lost <= counts && gx.lost != 2'd3 ? gx.lost + 2'd1 : gx.lost;
            {ex_at, ex_pg} <= {at, lp_pg};
        end
    end

    // ------------------------------------------------------------ after a step
    logic               landed;                         // the last cycle was IDLE: all writes of the step before are in the tables
    logic               er_q, wx_q;                     // a write may erase the block e_x now
    pb_t                e_x;
    logic               take_x;                         // new contents go into fx
    assign take_x = wa_valid && wa_erase && wa_status == 4'd0 && wa_phys == fx && p == fp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {landed, er_q, wx_q} <= '0;
        else begin
            landed <= in_idle;
            er_q   <= wa_valid && wa_erase && wa_status == 4'd0 && p == fp;
            wx_q   <= take_x;
        end
    always_ff @(posedge clk) e_x <= wa_phys;
    wire write_x = pst_we && pst_wa == {fx, fp}, write_m = map_we && map_wa == fb;
    logic [2:0] kd_q;                                   // what kind of step has written: the registers of the writes are one cycle behind
    logic       sec_q;
    always_ff @(posedge clk) {kd_q, sec_q} <= {is_ue, is_clear, is_swap, second};
    wire gone = mw && md.retired && !m.retired;
    always @(posedge clk) if (seen && rst_n && !began) begin
        a_lost:   assert (!ck_v || (gx.lost == ex_lost && (!ex_cnt || (gj.lu_phys == ex_at && gj.lu_page == ex_pg))));
        a_alter:  assert (!write_x || ((xw.pec == gx.pec || xw.pec == gx.pec + 1'b1)
                                       && (kd_q[2] ? xw.lost == (gx.lost == 2'd3 ? 2'd3 : gx.lost + 2'd1) : kd_q[1] ? xw.lost == 2'd0 : xw.lost == gx.lost)));
        a_bad:    assert (!write_x || gx.state != PB_BAD || xw.state == PB_BAD);
        a_retire: assert (!(write_m && gm.retired) || map_wd.retired);
        a_reason: assert (!gone || (is_wb && pg == '0 && wop inside {WB_OPEN, WB_ERFAIL}));
        a_told:   assert ((wv && ws == 4'h8) == gone && (evp && evd.kind == EV_RETIRE) == gone);
        a_erase:  assert (!(wv && wer) || (is_wb && pg == '0 && wop inside {WB_OPEN, WB_ERFAIL} && ws == 4'd0));
        a_own:    assert (!(map_we && map_wa[PL_LG-1:0] == fp && map_wa != fb && !(kd_q[0] && !sec_q)) || apart(map_wd, gm));
        a_safe:   assert (!er_q || !reads(gm, e_x));
        a_scrub:  assert (!(er_valid && er_plane == fp && landed) || (!reads(gm, er_phys) && !(gj.op_v && gj.op_phys == er_phys)));
        a_weak:   assert (!wx_q || (gx.state == PB_USED && !(same && leaky(gx))));
        a_rules:  assert (!landed || rules);
        a_fine:   assert (!(map_we && map_wa[PL_LG-1:0] == fp) || fine(map_wd));
        a_quiet:  assert (!in_idle || quiet);

`ifndef STEPS
        c_two:    cover (ck_v && ex_cnt && ex_lost == 2'd2 && lp_v);                        // another one right behind it
        c_ret:    cover (gone && {b, p} == fb);
        c_move:   cover (write_m && !gm.keep && map_wd.keep);
        c_swap:   cover (kd_q[0] && sec_q && write_m);
        c_scrub:  cover (er_valid && er_plane == fp && er_phys == fx);
        c_weak:   cover (landed && gx.state == PB_USED && leaky(gx) && names(gm, fx) && gm.retired);
`endif
    end
`ifdef STEPS
    always @(posedge clk) begin
        r_run:   assume (rst_n);
        // A step begins in IDLE. The writes of the step before land in this cycle at the latest; IDLE itself neither reads nor writes
        // (a_quiet), so it makes no difference to take them for landed. What that step still owes is checked in the run of that step.
        if (began) begin
            r_first: assume (in_idle && leaves && {map_we, pst_we, plr_we, wa_valid, d_v} == '0);
            r_none:  assume ({rm_q, ro_q, rx_q, ry_q, rj_q, hm_q, lp_v, ex_v, ck_v, er_q, wx_q} == '0);
        end else begin
            r_one:   assume (!(in_idle && leaves));         // one step only
            a_len:   assert (n < 6'(`STEPS));
        end
        r_wait:  assume (w != 2'd3);                        // nothing changes while it waits: a longer time shows nothing new
        r_kind:  assume (in_idle || kind == 4'(`KIND));     // one run for each kind, and for each operation of the write path
`ifdef WOP
        r_wop:   assume (in_idle || wop == 3'(`WOP));
`endif
        c_done:  cover (n != '0 && landed && !began);       // a step of this kind from its begin to its end
    end
`endif
endmodule
bind hbf_blk_eng blk_eng_props #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES)) u_props (
    .*, .in_idle(st == IDLE), .in_rd3(st == RD3), .in_dec(st == DEC), .is_ue(kind == K_UE), .is_clear(kind == K_CLEAR),
    .is_swap(kind == K_SWAP), .is_wb(kind == K_WB), .has_m(!(st inside {IDLE, RD1, RD2}) && kind != K_TB),
    .kind(4'(kind)), .leaves(nx != IDLE), .waits(st inside {CLR, XR2} && nx == st), .d_v({d1_v, d2_v}),
    .quiet({mw, pw, jw, wv, evp, map_re, pst_re, plr_re} == '0));
`default_nettype wire
