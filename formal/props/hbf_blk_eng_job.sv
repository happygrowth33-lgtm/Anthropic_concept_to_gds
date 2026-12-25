// hbf_blk_eng: the job Secure Erase as a whole, over all its steps and planes.
//
//   a_runs    an erase is offered, under way or noted in the table only while the second part of a job for zones that exist is running;
//             so the end of the job is never reported before its last erase has come to its end
//   a_begin   and only such a job takes a step of the second part
//   a_once    every plane is through once, a_all: and all of them are through at the end
//   a_next    a step begins with the block behind the last one that the step before has looked at, the first one with block 0;
//   a_looks   it looks at every block on its way, and the first one that has to be erased is erased (the followed block fx, any one)
//   a_full    unless the job was stopped before (status 4), all blocks of all planes have been looked at
//   a_fails   an erase that failed is never reported as success
//
// Environment: the end of an erase (ed_*) comes for an erase that was taken, once. The tables are open but for the two fields of the
// plane's word that the job uses: they stand here for all planes, and begin as the walk after a reset leaves them (no erase, block 0).
`default_nettype none
module blk_job_props import hbf_pkg::*, hbf_mgt_pkg::*; #(
    parameter int PL_LG = 2, parameter int BLK_LG = 1, parameter int LB_W = 2, parameter int SPARES = 1, parameter int STEP = 4
) (
    input wire              clk, rst_n, walk, own, tb_we, walked,
    input wire              plr_re, plr_we, er_valid, er_ready, ed_valid, ed_fail, ej_v, ej_bad, ej_mark, ej_cut, sc_ok, hit_v, to_erase, d1_v, d2_v, ends, opens_job,
    input wire              in_idle, in_rd1, in_rd2, in_dec, in_se1, in_se2, in_sep, early, other, books, has_j, scrub, idle_next, ok_erase, others, ad_valid,
    input wire [1:0]        ad_op,
    input wire [ZONES-1:0]  ad_zones,
    input wire [PL_LG-1:0]  plr_ra, plr_wa, er_plane, ed_plane, p, sc_p,
    input wire [LB_W+5*PB_W+BLK_LG+2:0] plr_rd, plr_wd, j,
    input wire [PB_W-1:0]   s_end, best_n, n, d1_n, d2_n,
    input wire [PL_LG:0]    ej_fin,
    input wire [15:0]       ej_left,
    input wire [1:0]        ej_err,
    input wire [(1<<PL_LG)-1:0] want, ed_bad,
    input wire [3:0]        ej_st
);
    localparam int NP = 1 << PL_LG;
    localparam int NX = (1 << LB_W) + SPARES;
    typedef logic [PB_W-1:0] pb_t;
    typedef struct packed {
        logic op_v; logic [LB_W-1:0] op_blk; pb_t op_phys; logic er_v; pb_t er_phys, pos;
        logic signed [PB_W:0] spare; pb_t lu_phys; logic [BLK_LG-1:0] lu_page;
    } plr_t;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;

    // ------------------------------------------------------------ the two fields of the table, and the erases at the core dies
    logic [NP-1:0]      erv, at;
    pb_t [NP-1:0]       pos;
    logic               rd_q, erv_q;
    pb_t                pos_q;
    wire plr_t          t_rd = plr_rd, t_wd = plr_wd, js = j;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {erv, at, pos, rd_q} <= '0;
        else begin
            rd_q <= plr_re;
            if (plr_we)               {erv[plr_wa], pos[plr_wa]} <= {t_wd.er_v, t_wd.pos};
            if (er_valid && er_ready) at[er_plane] <= 1'b1;
            if (ed_valid)             at[ed_plane] <= 1'b0;
        end
    always_ff @(posedge clk) {erv_q, pos_q} <= {erv[plr_ra], pos[plr_ra]};
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        r_mode: assume (!walk && !own && !tb_we && walked);
        r_plr:  assume (!rd_q || {t_rd.er_v, t_rd.pos} == {erv_q, pos_q});
        r_ed:   assume (!ed_valid || at[ed_plane]);
    end

`ifdef GUIDE
    // to reach the end of a whole job: nothing else is asked for, no zone has to be marked, and every erase is taken and ends at once
    logic er_q;
    always_ff @(posedge clk) er_q <= er_valid && er_ready;
    always @(posedge clk) begin
        r_alone: assume (!others && ad_valid && ad_op == AD_ERASE && ad_zones == '0);
        r_quick: assume (er_ready && ed_valid == er_q);
    end
`endif

    // ------------------------------------------------------------ this job
    logic [NP-1:0]      thr;                            // this plane is through
    pb_t [NP-1:0]       upto;                           // blocks below this one have been looked at
    logic               failed;
    wire                stops = in_dec && scrub && idle_next;           // the job has been stopped: the plane is through as it is
    wire                over  = in_sep && !hit_v && s_end == pb_t'(NX);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {thr, upto, failed} <= '0;
        else if (opens_job) {thr, upto, failed} <= '0;
        else begin
            if (over || stops)       thr[p]  <= 1'b1;
            if (in_sep)              upto[p] <= hit_v ? best_n + 1'b1 : s_end;
            if (ed_valid && ed_fail) failed  <= 1'b1;
        end
    // one step looks at the block fx
    pb_t                fx, fx_open;
    logic               looked, wants;
    always_ff @(posedge clk) begin
        if (!rst_n) fx <= fx_open;
        if (in_se1) looked <= 1'b0;
        else if (in_se2 && d2_v && !hit_v && d2_n == fx) {looked, wants} <= {1'b1, to_erase};
    end

    logic all_seen;
    always_comb begin
        all_seen = 1'b1;
        for (int i = 0; i < NP; i++) all_seen &= upto[i] == pb_t'(NX);
    end
    always @(posedge clk) if (seen && rst_n) begin
        a_runs:  assert (!(er_valid || (erv | at) != '0) || (ej_v && !ej_mark && !ej_bad));
        a_begin: assert (!(in_dec && scrub) || (ej_v && !ej_mark && !ej_bad));
        a_once:  assert (!(over || stops) || !thr[p]);
        a_all:   assert (!ends || ej_bad || thr == '1);
        a_next:  assert (!in_sep || js.pos == upto[p]);
        a_looks: assert (!(in_sep && fx >= js.pos && fx < (hit_v ? best_n + 1'b1 : s_end)) || (looked && wants == (hit_v && best_n == fx)));
        a_full:  assert (!ends || ej_bad || ej_st == 4'd4 || all_seen);
        a_fails: assert (!ends || ej_bad || !failed || ej_st != 4'd0);
        c_ends:  cover (ends && !ej_bad && ej_st == 4'd0 && failed == 1'b0 && all_seen);
        c_err:   cover (ends && !ej_bad && failed);
        c_none:  cover (ends && ej_bad);
        c_stop:  cover (ends && ej_st == 4'd4);
    end

    // ------------------------------------------------------------ helps the induction
    // the table as it is with the write that is under way
    logic [NP-1:0]      erv_e, offer;
    pb_t [NP-1:0]       pos_e;
    logic [PL_LG:0]     n_thr;
    logic [15:0]        n_left;
    logic               pos_ok, cut_ok;
    pb_t                front;                          // SE2: the blocks below this one have been looked at
    wire                part2 = ej_v && !ej_mark && !ej_bad, step = !in_idle && scrub;
    always_comb begin
        {erv_e, pos_e, offer, n_thr, n_left} = {erv, pos, {NP{1'b0}}, {(PL_LG+1){1'b0}}, 16'd0};
        if (plr_we) {erv_e[plr_wa], pos_e[plr_wa]} = {t_wd.er_v, t_wd.pos};
        offer[er_plane] = er_valid;
        {pos_ok, cut_ok} = 2'b11;
        for (int i = 0; i < NP; i++) begin
            n_thr  += (PL_LG+1)'(thr[i]);
            n_left += 16'(pb_t'(NX) - upto[i]) + 16'(erv_e[i]);
            pos_ok &= pos_e[i] == (thr[i] ? '0 : upto[i]) && upto[i] <= pb_t'(NX);
            cut_ok &= !thr[i] || ej_cut || upto[i] == pb_t'(NX);
        end
        front = d2_v ? d2_n : d1_v ? d1_n : n;
    end
    always @(posedge clk) if (seen && rst_n) begin
        h_ok:    assert (!other && (!ok_erase || (!ej_v && !ej_cut)));
        h_none:  assert (part2 || (!er_valid && !sc_ok && !step && {at, erv_e, pos_e} == '0));
        h_first: assert (!(ej_v && ej_mark) || (!ej_bad && ej_fin == '0 && !ej_cut && !failed && ej_left == 16'(NP * NX) && {thr, upto} == '0));
        h_out:   assert ((offer & at) == '0 && ((offer | at) & ~(erv_e & ~want)) == '0);
        h_thr:   assert (!part2 || (thr & (want | erv_e)) == '0);
        h_count: assert (!part2 || ej_fin == n_thr);
        h_left:  assert (!part2 || ej_left == n_left);
        h_pos:   assert (!part2 || pos_ok);
        h_cut:   assert (!part2 || cut_ok);
        h_fail:  assert (!(part2 && failed) || ej_err != 2'd0 || (ed_bad & erv_e & ~at & ~offer) != '0);
        h_sc:    assert (!sc_ok || want[sc_p]);
        h_step:  assert (!step || (want[p] && !er_valid && !sc_ok));
        h_end:   assert (!ends || (ej_v && !ej_mark && !scrub && (ej_bad || thr == '1)));
        h_write: assert (!(in_rd1 || in_rd2) || !plr_we);
        h_read:  assert (!in_rd2 || (rd_q && {erv_q, pos_q} == {erv[p], pos[p]}));
        h_j:     assert (!has_j || {js.er_v, js.pos} == {erv_e[p], pos_e[p]});
        h_books: assert (!(books && scrub) || js.er_v);
        h_wp:    assert (!plr_we || !has_j || plr_wa == p);
        h_sepk:  assert (!(in_se1 || in_se2 || in_sep) || (scrub && !js.er_v && s_end == (js.pos >= pb_t'(NX - STEP) || NX <= STEP ? pb_t'(NX) : js.pos + pb_t'(STEP))));
        h_pipe:  assert ((!in_idle || !d1_v) && (!early || (!d1_v && !d2_v)));
        h_hit0:  assert (!(in_sep || in_se2) || (hit_v ? best_n >= js.pos && best_n < s_end && looked == (fx >= js.pos && fx <= best_n) && (!looked || wants == (fx == best_n))
                                                       : looked == (fx >= js.pos && fx < front) && !(looked && wants)));
        h_n:     assert (!in_se2 || hit_v || (js.pos <= front && front <= n && n <= s_end && n == front + pb_t'(d1_v) + pb_t'(d2_v) && (!d1_v || d1_n == n - 1'b1) && (d1_v || n == s_end || (n == js.pos && !d2_v))));
        h_sepn:  assert (!in_sep || hit_v || (front == s_end && !d1_v && !d2_v));
        h_se1:   assert (!in_se1 || n == js.pos);
    end
endmodule
bind hbf_blk_eng blk_job_props #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STEP(STEP)) u_job (
    .*, .others(uq_valid != '0 || wb_valid || ov_valid != '0 || bm_req || bq_req || tb_valid), .ends(st == JEND && o_q == 3'd3), .opens_job(ad_take && ad_op == AD_ERASE), .scrub(kind == K_SCRUB), .idle_next(nx == IDLE),
    .in_idle(st == IDLE), .in_rd1(st == RD1), .in_rd2(st == RD2), .in_dec(st == DEC), .in_se1(st == SE1), .in_se2(st == SE2), .in_sep(st == SEP),
    .early(st inside {RD1, RD2, RD3, DEC, SE1}),
    .other(st >= W_PL || kind > K_TB || (st == SWP && kind != K_SWAP) || (!(st inside {IDLE, RD1, RD2, DEC})       // states that this kind of step does not have
           && (kind == K_OV || (kind == K_TB && !(st inside {XR1, XR2, XR3, TBW})) || (kind == K_BQ && !(st inside {F1, F2, F3, F4, XR1, XR2, XR3, BMR, BM1}))
               || (kind == K_SCRUB && !(st inside {F1, F2, F3, F4, CLR, ACT, ACT2, SE1, SE2, SEP}))))),
    .books(st inside {F1, F2, F3, F4, CLR, ACT}),
    .has_j(!(st inside {IDLE, RD1, RD2, JEND, BMR, BM1, TBW, XR1, XR2, XR3})));
`default_nettype wire
