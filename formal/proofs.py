"""What is proven. One entry per proof:
  top, files   module and RTL files (paths inside the repository)
  props        files in props/; a size can add some
  sizes        parameters; `small` makes constants of a package smaller (they are no parameters). whole: the bounded run covers
               every case from any state, so it is a full proof (see the comment in the checker)
  steps        (engine, depth, options): bmc and abmc go from the reset up to this many cycles, ind is induction over this
               many cycles, cover and acover show that the interesting cases can be reached (acover: with abc, deeper), pdr is a
               proof without a limit.
               Options: keep = only these assertions, skip = check from this cycle on, elsewhere = covers that only another
               size can reach, split = one assertion after the other, each = seconds for each of them, shares = in so many runs,
               solver, limit (seconds), tag
  old_sizes    the same for the files from before a repair: one assertion each that has to fail there; rev = the commit, if it is
               not the one of the command line
  take         (file, name, pattern): lines of an RTL file that a model in props/ includes, when the whole module would be too much
  mutants      faults to plant (run.py --mutants), for the modules and properties without an old fault: size, the line that is exchanged,
               steps, the assertions one of which has to fail
  signals      what the table of a counterexample shows
CLAIMS, at the end, says in plain words what the assertions mean, and which sizes the design uses.
"""
more = {"OPEN": "hbf_blk_eng_open.sv", "questions": "hbf_blk_eng_ask.sv"}     # blk: a second checker for these steps
PROOFS = [
    dict(name="fifo", text="hbf_fifo: order, no loss, no word twice, no overflow, no lost cycle",
         top="hbf_fifo", files=["rtl/hbf/hbf_fifo.sv"], props=["stream.sv", "hbf_fifo.sv"],
         sizes=[dict(params=dict(W=2, LG=n), steps=[("bmc", 6), ("ind", 2), ("cover", max(12, 2 ** n + 3))]) for n in range(1, 6)]
             + [dict(params=dict(W=2, LG=n), steps=[("bmc", 6), ("ind", 2)]) for n in (6, 7)],
         mutants=[dict(name="takes a word when full", size=None, edit=("rtl/hbf/hbf_fifo.sv", "assign i_ready = wp != {~rp[LG], rp[LG-1:0]};", "assign i_ready = 1'b1;"),
                       steps=[("bmc", 6)], expect=["a_order", "a_room", "a_ready"]),
                  dict(name="moves on without a word", size=None, edit=("rtl/hbf/hbf_fifo.sv", "if (o_valid && o_ready) rp", "if (o_ready) rp"),
                       steps=[("bmc", 6)], expect=["a_order", "a_valid", "a_ready", "a_inside", "a_made"])],
         signals="rst_n i_valid i_ready i_data o_valid o_ready o_data wp rp held m_v ahead m_d".split()),
    dict(name="rr", text="hbf_rr: one of the requests, the first behind the last one served, nobody waits longer than a round",
         top="hbf_rr", files=["rtl/hbf/hbf_rr.sv"], props=["hbf_rr.sv"],
         sizes=[dict(name=f"N={n}{' late' if l else ''}", params=dict(N=n), defs=dict(LATE=l),
                     steps=[("bmc", 4), ("ind", 2)] + [("cover", (1 + l) * n + 6)] * (n <= 16)) for l, n in
                    [(0, 2 ** k) for k in range(2, 9)] + [(1, 4), (1, 16), (1, 64), (1, 128)]],
         mutants=[dict(name="the one served comes first again", size="N=4", edit=("rtl/hbf/hbf_rr.sv", "i > int'(done_idx)", "i >= int'(done_idx)"),
                       steps=[("bmc", 12)], expect=["a_first", "a_fair"])],
         signals="rst_n req any idx done done_idx behind j last others ch_v ch_i ch_old".split()),
    dict(name="slice", text="hbf_link_slice: order, no loss, no word twice, a word per cycle",
         top="hbf_link_slice", files=["rtl/link/hbf_link_slice.sv"], props=["stream.sv", "hbf_link_slice.sv"],
         sizes=[dict(params=dict(W=2))], steps=[("bmc", 8), ("ind", 2), ("cover", 10)],
         mutants=[dict(name="forgets the second word", size=None, edit=("rtl/link/hbf_link_slice.sv", "s_valid <= !go && (i_valid || s_valid);", "s_valid <= !go && i_valid;"),
                       steps=[("bmc", 8)], expect=["a_order", "a_shows", "a_made", "a_inside", "a_flow"])],
         signals="rst_n i_valid i_ready i_data o_valid o_ready o_data s_valid s_data held m_v ahead m_d".split()),
    dict(name="pins", text="hbf_pins: commands in order, everything else exactly STAGES cycles later, no command overtakes data",
         top="hbf_pins", files=["rtl/hbf/hbf_fifo.sv", "rtl/hbf/hbf_pins.sv"], props=["stream.sv", "hbf_pins.sv"],
         sizes=[dict(params=dict(PL_LG=1, ROW_W=1, DAT_W=1, STAGES=n)) for n in (1, 2, 4)], steps=[("bmc", 6), ("ind", 2), ("cover", 18)],
         mutants=[dict(name="beat number a cycle late", size=None, edit=("rtl/hbf/hbf_pins.sv", "if (dv[s]) dd[s+1] <= dd[s];", "if (dv[s+1]) dd[s+1] <= dd[s];"),
                       steps=[("bmc", 8)], expect=["a_nd"])],
         signals="rst_n l_nc_valid l_nc_ready nc_valid nc_ready ch[0].held ch[0].m_v ch[0].ahead ch[0].way".split()),
    dict(name="adapter", text="adapter, sender and receiver of an end: acknowledge window (3.1), one repeat per time-out (3.7), order and contents of repeats",
         top="adapter_pair", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_tx.sv", "rtl/ucie/ucie_adapter_rx.sv"],
         props=["stream.sv", "ucie_adapter.sv"], cut=["u_rx.rem0", "u_rx.rem1"],
         sizes=[dict(params=dict(RETRY_LG=2, REPLAY_TMO=6)),
                dict(name="RETRY_LG=6 REPLAY_TMO=375", params=dict(RETRY_LG=6, REPLAY_TMO=375, REPLAY_TRIES=4), steps=[("bmc", 8), ("ind", 3), ("cover", 10, dict(elsewhere=["c_time", "c_wrap"]))]),
                dict(name="wrap", params=dict(RETRY_LG=4, REPLAY_TMO=20, GUIDE=252), note="the first 252 cycles run straight on",
                     steps=[("bmc", 262, dict(skip=255, keep=["a_leaves", "a_zero"])), ("cover", 263, dict(skip=262, elsewhere=["c_time", "c_again", "c_start2", "c_ack"]))]),
                dict(name="places at the pins", params=dict(RETRY_LG=2, REPLAY_TMO=6), defs=dict(PINS=1), cut=["u_tx.f_d", "u_tx.s_v", "u_tx.nop"],
                     steps=[(e, n, dict(keep=["u_pins.*"])) for e, n in (("bmc", 8), ("ind", 2))]
                         + [("cover", 10, dict(elsewhere=["c_time", "c_again", "c_start2", "c_ack", "c_wrap"]))])],
         old_sizes=[dict(name="3.7", params=dict(RETRY_LG=2, REPLAY_TMO=6), steps=[("bmc", 16, dict(keep=["a_reason"]))]),
                    dict(name="3.1", params=dict(RETRY_LG=4, REPLAY_TMO=20, GUIDE=252), steps=[("bmc", 268, dict(skip=255, keep=["a_leaves"]))]),
                    dict(name="number 0", params=dict(RETRY_LG=2, REPLAY_TMO=6), steps=[("bmc", 10, dict(keep=["a_zero"]))])],
         steps=[("bmc", 16), ("ind", 3), ("cover", 14, dict(elsewhere=["c_wrap"]))],
         mutants=[dict(name="two repeats when a Nak comes just before the time-out", size="RETRY_LG=2 REPLAY_TMO=6", edit=("rtl/ucie/ucie_adapter_tx.sv", "tmo == TMO_W'(REPLAY_TMO) && !want;", "tmo == TMO_W'(REPLAY_TMO);"),
                       steps=[("bmc", 13, dict(keep=["a_single"]))], expect=["a_single"]),
                  dict(name="number 0 believed", size="RETRY_LG=2 REPLAY_TMO=6", edit=("rtl/ucie/ucie_adapter_rx.sv", "(c_kind == K_ACK || c_kind == K_NAK) && c_num != '0;", "(c_kind == K_ACK || c_kind == K_NAK);"),
                       steps=[("bmc", 10, dict(keep=["a_zero"]))], expect=["a_zero"])],
         signals="""rst_n tx_en u_tx.run u_tx.take u_tx.nxt ack_v ack_nak ack_num u_tx.cnt u_tx.newest u_tx.ackd u_tx.tmo u_tx.want u_tx.start
                    ev_replay u_tx.left u_tx.rd_v u_tx.rd_num u_tx.s_v u_tx.s_num u_tx.send r_pl_trdy u_tx.u_props.m_v u_tx.u_props.m_num
                    u_tx.u_props.m_age u_tx.u_props.calm u_tx.u_props.r_up u_tx.u_props.r_nak u_tx.u_props.r_late u_tx.u_props.exp""".split()),
    dict(name="adapter_eq", text="adapter, sender: the header stage loads its data with pl_trdy instead of take; the same as before at every pin in every cycle, data where they are valid",
         top="adapter_eq", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_tx.sv"], props=["ref/ucie_adapter_tx_ref.sv", "ucie_adapter_eq.sv"],
         cut=["u_new.t0", "u_new.t1", "u_old.t0", "u_old.t1"],
         sizes=[dict(params=dict(RETRY_LG=6, REPLAY_TMO=375))], steps=[("bmc", 3), ("ind", 1, dict(split=True, shares=4)), ("cover", 7)],
         signals="""rst_n lp_valid lp_irdy n.pl_trdy o.pl_trdy u_new.take u_new.rd_take u_new.s_v u_old.s_v u_new.s_num u_old.s_num n.r_lp_valid r_pl_trdy u_new.k_v""".split()),
    dict(name="route", text="hbf_route and hbf_route_join: every answer belongs to a command that the port has taken since the last flush (1.12)",
         top="hbf_route", files=[f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_fifo", "hbf_route_ord", "hbf_route_join", "hbf_route")],
         props=["hbf_route.sv"], small=dict(ID_W=1), params=dict(CNT_W=2, SEV_LG=1, WAIT_LG=1),
         split=["p_empty", "ar_none", "aw_none", "ar_fl0", "aw_fl0"],
         cut=[f"{w}?{p}?" for w in ("p_empty", "ar_none", "aw_none", "ar_fl0", "aw_fl0") for p in (1, 2, 3)] + ["port?0?.a_same"],
         sizes=[dict(name="ID_W=1 CNT_W=2")], steps=[("bmc", 9), ("ind", 1), ("cover", 20)],
         old_sizes=[dict(name="1.12", steps=[("bmc", 14)])],
         signals="""rst_n flush flushing ar_valid[0] ar_ready[0] f_ar_valid[0] f_ar_ready[0] f_r_valid[0] f_r_ready[0] f_r_last[0]
                    port[0].fr_done ar_fl0[0] p_empty[0] empty open port[0].u_r.u_out.wp port[0].u_r.u_out.rp
                    r_valid[0] r_ready[0] r_last[0] u_props.hn_r aw_valid[0] aw_ready[0] f_aw_ready[0] f_b_valid[0] f_b_ready[0]
                    port[0].fb_done aw_none[0] port[0].u_b.u_out.wp port[0].u_b.u_out.rp b_valid[0] b_ready[0] u_props.hn_b""".split()),
    dict(name="rst", text="hbf_rst: no reset without a request of its own (2.8), every request served in a limited time, time for the answer, no false report",
         top="hbf_rst", files=["rtl/hbf/hbf_sync.sv", "rtl/hbf/hbf_rst.sv"], props=["hbf_rst.sv"],
         params=dict(NCH=1, FILTER=2, T_ANSWER=5, T_CUT=2, T_RESET=3, T_DRAIN=7),
         sizes=[dict(name="NCH=1 short times"),
                dict(name="NCH=1 shortest times", params=dict(T_ANSWER=2, T_CUT=1, T_RESET=1, T_DRAIN=3), defs=dict(PART_TIME=1),
                     steps=[("pdr", None, dict(keep=["a_serve"])), ("cover", 40, dict(elsewhere=["c_took"]))])],
         steps=[("pdr", None, dict(keep=["a_why", "a_time", "a_nest", "a_told"])), ("cover", 50)],
         old_sizes=[dict(name="2.8", steps=[("bmc", 60, dict(skip=30, keep=["a_why"]))])],
         signals="""aon_rst_n bd_off rq_valid[0] rq_type[0] rq_type[1] quiet[0] channel[0].st channel[0].left channel[0].kind channel[0].pend channel[0].kind_nx
                    channel[0].part u_props.on u_props.rn u_props.told u_props.came u_props.just u_props.must u_props.pin u_props.since u_props.wait_n cause""".split()),
    dict(name="stage", text="weight_stage: no word is asked of HBM before it has been written there (4.1), nor after it was written over; no write overtakes a read",
         top="weight_stage_ctl", files=["rtl/weight_stage_ctl.sv"], old=dict(top="weight_stage", files=["rtl/weight_stage.sv"]), props=["weight_stage.sv"],
         sizes=[dict(name="2 and 3 words a group", params=dict(PART_LG=1, HA_W=3, FIFO_LG=2, XA_W=1, HM_W=4), defs=dict(UNITS0=2, UNITS1=3, BEATS0=2, BEATS1=3, GRPS=2, PADS=1),
                     edit=[("rtl/weight_stage_ctl.sv", "return (cfg_s32 ? {units[5:0], 4'b0000} : {units, 3'b000}) + 10'(units);", "return 10'(units);")],
                     steps=[("bmc", 12), ("ind", 1, dict(split=True)), ("cover", 40)]),
                dict(name="9 and 18 words a group", params=dict(PART_LG=1, HA_W=5, FIFO_LG=3, XA_W=1, HM_W=7), defs=dict(UNITS0=1, UNITS1=2, BEATS0=9, BEATS1=18, GRPS=2, PADS=1),
                     steps=[("bmc", 12), ("ind", 1, dict(split=True)), ("cover", 34, dict(elsewhere=["c_lap"]))])],
         mutants=[dict(name="frees the ring before the reads are back", size="2 and 3 words a group", edit=("rtl/weight_stage_ctl.sv", "end else if (!gone[HA_W]) begin", "end else begin"),
                       steps=[("bmc", 45, dict(keep=["a_over"]))], expect=["a_over"])],
         old_sizes=[dict(name="4.1", params=dict(PART_LG=1, HA_W=4, FIFO_LG=3, XA_W=1, HM_W=5), defs=dict(UNITS0=1, UNITS1=1, BEATS0=9, BEATS1=9, GRPS=1, PADS=1),
                         steps=[("bmc", 34, dict(skip=22, keep=["a_first"]))])],
         signals="""rst_n pt_valid pt_ready tk_valid tk_slot tk_tok ss s_ring i_take s_cnt ring_wp ring_rp hw_valid hw_ready hw_addr hw_last
                    p_st rs r_beats r_cnt r_last r_wait hr_valid hr_ready hr_addr hd_valid f_res f_have
                    u_props.a u_props.m_v u_props.m_ptr u_props.r_ptr u_props.u_v u_props.u_n""".split()),
    dict(name="wr_dir", text="hbf_wr_dir: the pages of a block that is given up, written anew or taken away leave the read buffers before anybody gets an answer that says so (1.5); one page per plane between OPEN and its end",
         top="hbf_wr_dir", files=[f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_wr_pkg", "hbf_fifo", "hbf_rr", "hbf_wr_dir")],
         props=["hbf_wr_dir.sv"], small=dict(ID_W=1), cut=["full"],
         params=dict(PL_LG=1, BLK_LG=1, LB_W=1, UN_LG=1, CM_LG=1),
         sizes=[dict(name="2 places")], steps=[("bmc", 10), ("ind", 2, dict(split=True)), ("cover", 45)],
         mutants=[dict(name="DONE that says retired goes straight on", size="2 places", edit=("rtl/hbf/hbf_wr_dir.sv", "O_DONE, O_FAILED, O_ERF: st <= pg0 || gone ? S_IV : S_ACT;", "O_DONE, O_FAILED, O_ERF: st <= pg0 ? S_IV : S_ACT;"),
                       steps=[("bmc", 40, dict(keep=["a_gone"]))], expect=["a_gone"])],
         old_sizes=[dict(name="1.5", steps=[("bmc", 32, dict(skip=22, keep=["a_gone"]))])],
         signals="""rst_n cm_valid cm_take st op u k qst q_op q_u q_key wb_valid wb_ready wb_op wb_block wb_page wa_valid wa_status
                    go_valid rp_valid rp_kind ivo_valid ivo_done ivo_page ib_valid ib_ready used live started dead u_props.owed u_props.blk u_props.p0""".split()),
    dict(name="blk", text="hbf_blk_eng: every lost page counts once however close the next one follows, a block is retired once (1.10); the tables stay right in every step",
         top="hbf_blk_eng", files=[f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_fifo", "hbf_rr", "hbf_blk_eng")],
         props=["hbf_blk_eng.sv"], small=dict(PB_W=3, PEC_W=2, RDC_W=1, NEXT_W=2, ZONES=2, ZN_W=1), cut=["walked", "ev_room"],
         params=dict(PL_LG=2, BLK_LG=1, LB_W=2, SPARES=1),
         sizes=[dict(name=f"one step: {n}", defs=dict(KIND=k, STEPS=c, **({"WOP": w} if w is not None else {})), whole=True, steps=[("bmc", c + 3), ("cover", c + 3)],
                     **({"props": [more[n]]} if n in more else {}))
                for k, w, n, c in ((0, 0, "ASK", 4), (0, 1, "OPEN", 18), (0, 2, "DONE", 14), (0, 3, "FAIL", 9), (0, 4, "ERFAIL", 24), (1, None, "lost page", 11),
                                   (2, None, "read limit", 6), (3, None, "swap", 23), (4, None, "clear", 13), (5, None, "free", 13), (6, None, "mark", 13),
                                   (7, None, "erase", 16), (8, None, "questions", 19), (9, None, "tables", 8))]
             + [dict(name="from reset", steps=[("cover", 41, dict(skip=40)), ("bmc", 16)])],
         mutants=[dict(name="counts the same page again", size="one step: lost page", edit=("rtl/hbf/hbf_blk_eng.sv", "pd.state == PB_USED && !u_same;", "pd.state == PB_USED;"),
                       steps=[("bmc", 14)], expect=["a_lost", "a_alter"]),
                  dict(name="count of the other block", size="one step: lost page", edit=("rtl/hbf/hbf_blk_eng.sv", "pd      = u_old ? o : a;", "pd      = a;"),
                       steps=[("bmc", 14)], expect=["a_lost", "a_alter"]),
                  dict(name="retires a block without a word", size="one step: OPEN", edit=("rtl/hbf/hbf_blk_eng.sv", "{ws, wi}   = {4'h8, 3'd1};", "{ws, wi}   = {4'h4, 3'd0};"),
                       steps=[("bmc", 21)], expect=["a_told"]),
                  dict(name="writes where an erase is under way", size="one step: OPEN", edit=("rtl/hbf/hbf_blk_eng.sv", "!leaky(a, cfg_lost_limit) && !fly_a;\n    assign ok_o", "!leaky(a, cfg_lost_limit);\n    assign ok_o"),
                       steps=[("bmc", 21)], expect=["a_safe", "a_rules", "a_scrub"])],
         signals="""rst_n uq_valid uq_ready uq_block uq_page wb_valid wb_ready wb_op wb_block wb_page ov_valid ov_ready st kind b p pg wop second m j x a o
                    map_we map_wa map_wd pst_we pst_wa pst_wd plr_we plr_wa plr_wd wa_valid wa_status wa_phys wa_erase er_valid er_plane er_phys
                    u_props.fb u_props.fx u_props.gm u_props.gx u_props.gj u_props.landed u_props.rules""".split()),
    dict(name="erase", text="hbf_blk_eng, Secure Erase as a whole: its end is not reported before its last erase has ended; every block of every plane is looked at; a failed erase is no success",
         top="hbf_blk_eng", files=[f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_fifo", "hbf_rr", "hbf_blk_eng")],
         props=["hbf_blk_eng_job.sv"], small=dict(PB_W=3, PEC_W=2, RDC_W=1, NEXT_W=2, ZONES=4, ZN_W=2), cut=["walked", "ev_room"],
         params=dict(PL_LG=2, BLK_LG=1, LB_W=2, SPARES=1),
         sizes=[dict(name="4 planes 5 blocks", steps=[("bmc", 8), ("ind", 1, dict(split=True)), ("acover", 40, dict(elsewhere=["c_ends", "c_err"]))]),
                dict(name="a whole job, nothing else", defs=dict(GUIDE=1), steps=[("cover", 125, dict(skip=124, elsewhere=["c_stop", "c_none"]))])],
         mutants=[dict(name="ends the search before the last entries are there", size="4 planes 5 blocks", edit=("rtl/hbf/hbf_blk_eng.sv", "(n == s_end && !d1_v && !d2_v)) nx = SEP;", "n == s_end) nx = SEP;"),
                       steps=[("bmc", 28, dict(keep=["a_looks"]))], expect=["a_looks"])],
         old_sizes=[dict(name="job for no zone", rev="a0997c3", steps=[("bmc", 24, dict(keep=["a_runs", "a_begin"]))])],
         signals="""rst_n ad_valid ad_ready ad_op ad_zones st nx kind p go_o o_g o_q ej_v ej_bad ej_mark ej_fin ej_left want sc_p sc_ok er_valid er_ready er_plane er_phys
                    ed_valid ed_plane ed_fail j.er_v j.pos s_end hit_v best_n u_job.erv u_job.at u_job.pos u_job.thr u_job.upto ad_done ad_status""".split()),
    dict(name="lost", text="hbf_blk_look: every lost page goes to the engine once, in order, with its block and page (1.10)",
         top="hbf_blk_look", files=[f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_fifo", "hbf_blk_look")],
         props=["stream.sv", "hbf_blk_look.sv"], small=dict(PAGE_W=6, NEXT_W=2, PB_W=3),
         params=dict(PL_LG=2, BLK_LG=1, LB_W=2),
         sizes=[dict(name="4 planes 2 pages"),
                dict(name="real size", params=dict(PL_LG=7, BLK_LG=10, LB_W=6), small=dict(PAGE_W=23, NEXT_W=11, PB_W=7))], steps=[("bmc", 6), ("ind", 2), ("cover", 12)],
         mutants=[dict(name="puts a page into the list again", size="4 planes 2 pages", edit=("rtl/hbf/hbf_blk_look.sv", "ue_v <= ue_valid[c] && !outside(ue_blk);", "ue_v <= (ue_v || ue_valid[c]) && !outside(ue_blk);"),
                       steps=[("bmc", 8)], expect=["a_order", "a_made", "a_inside", "a_room", "a_once"])],
         old_sizes=[dict(name="1.10", steps=[("bmc", 10, dict(keep=["a_once"], tag="once")), ("bmc", 10, dict(keep=["a_limit"], tag="limit"))])],
         signals="""rst_n ue_valid ue_page ue_retire ue_we ue_wa ue_wd ueb_re ueb_ra ueb_rd uq_valid uq_ready uq_block uq_page uq_retire
                    u_props.fb u_props.val u_props.v_q u_props.n u_props.told u_props.busy""".split()),
    dict(name="start", text="the start of the link: both ends reach ENABLED in a limited time, whatever comes first and however long the flits take; also after a deactivation",
         top="link_start", files=[f"third_party/tt-oca-harness-aou/RTL/{n}.sv" for n in ("AOU_SYNC_FIFO_NS1M", "AOU_ACTIVATION_CTRL")], props=["link_start.sv"],
         take=[("rtl/link/hbf_link_rx.sv", "pending_base.svh", r"else\s+pending <= ([^;]*);"), ("rtl/link/npu_host_rx.sv", "pending_npu.svh", r"\bpending\s+<= ([^;]*);"),
               ("rtl/link/hbf_link_ctl.sv", "waits_base.svh", r"the message that waits[^\n]*\n(.*?)\n\s*\n"), ("rtl/link/npu_host_ctl.sv", "waits_npu.svh", r"the message that waits[^\n]*\n(.*?)\n\s*\n")],
         cut=[f"{e}.u_act.{w}" for e in ("base", "npu") for w in ("w_time_out_done", "w_act_req_to_ack_error", "w_deact_req_to_ack_error", "w_msgcredit_receive_err")],
         sizes=[dict(name="first start, up to 2 cycles on the way", params=dict(D=2, N=2, T=1, K=20), defs=dict(ONCE=1),
                     steps=[("bmc", 4, dict(tag="quiet_base", keep=["a_quiet", "h_none", "h_flit", "h_plain", "h_place"])),
                            ("ind", 3, dict(tag="quiet_ind", keep=["a_quiet", "h_none", "h_flit", "h_plain", "h_place"])),
                            ("abmc", 32, dict(keep=["a_start"]))])],
         old_sizes=[dict(name="empty flits hold up the start", rev="6407012", params=dict(D=1, N=2, T=1, K=40), defs=dict(ONCE=1, UNBROKEN=1, EVERY=1),
                         steps=[("abmc", 52, dict(keep=["a_start"]))])],
         signals="""active base.start npu.start base.pending npu.pending pop[1] base.f base.fv base.act_valid base.act_op misc_valid[0] misc_kind[0] misc_ready[0] push[0] in[0]
                    pop[0] npu.f npu.fv npu.act_valid npu.act_op misc_valid[1] misc_kind[1] misc_ready[1] push[1] in[1]
                    base.u_act.r_cur_st npu.u_act.r_cur_st cnt error""".split()),
]

# One line per property for the documents (run.py --table, "properties" in formal.json): module, property, its assertions, the size that
# is proven, the size in the design; runs = names of the sizes in PROOFS that show it (all of them if left out);
# finding = its number in the outside review, old = the size that has to fail on the file from before the repair.
FIFO = dict(proof="fifo", module="hbf_fifo", proven="2, 4, 8, 16, 32, 64, 128 places", used="2, 4, 8, 32, 64 places")
RR = dict(proof="rr", module="hbf_rr", proven="4, 8, 16, 32, 64, 128, 256 inputs; `done` one or more cycles late: 4, 16, 64, 128", used="4, 8, 16, 64, 128 inputs")
SLICE = dict(proof="slice", module="hbf_link_slice", proven="any width: one word is followed, nothing looks at it", used="all widths")
PINS = dict(proof="pins", module="hbf_pins", proven="1, 2, 4 stages; 2 planes, rows and data of 1 bit", used="4 stages; 128 planes, rows of 17 bits, data of 1,152 bits")
TX = dict(proof="adapter", module="ucie_adapter_tx, _rx", proven="4 and 64 places, time-out 6 and 375 cycles", used="64 places, time-out 375 cycles",
          runs=["RETRY_LG=2 REPLAY_TMO=6", "RETRY_LG=6 REPLAY_TMO=375"])
EQ = dict(proof="adapter_eq", module="ucie_adapter_tx", proven="64 places, time-out 375 cycles, 256 bytes", used="the same")
ROUTE = dict(proof="route", module="hbf_route, hbf_route_join, hbf_route_ord", proven="IDs of 1 bit, up to 3 commands open", used="IDs of 14 bits, up to 1,023 open")
RST = dict(proof="rst", module="hbf_rst", used="16 channels, filter 21, answer 400, cut 16, reset 64, drain 1,000,000 cycles")
STAGE = dict(proof="stage", module="weight_stage", proven="2 slots; rings of 8 and 32 words; groups of 2 and 3, 9 and 18 words; 2 groups", used="64 slots; 2**20 words; 504 and 360; 20 and 14")
WR = dict(proof="wr_dir", module="hbf_wr_dir", proven="2 planes, 2 blocks each, 2 pages, 2 places", used="128 planes, 64 blocks each, 1,024 pages, 64 places")
BLK = dict(proof="blk", module="hbf_blk_eng", proven="4 planes, 4 blocks each and 1 spare, 2 pages", used="128 planes, 64 blocks each and 4 spares, 1,024 pages")
START = dict(proof="start", module="hbf_link_rx, npu_host_rx (pending), AOU_ACTIVATION_CTRL", proven="first start; a flit is 1 or 2 cycles on its way, a message waits up to 1 cycle for the sender", used="longer ways: PHY and adapter on both sides")
SHORT = "times of 2 to 8 cycles"
LONG = "times of 1 to 8 million cycles"
SB = dict(proof="rev2_sb", module="ucie_adapter_sb", proven="as built", used="the same", runs=["as built"])
SBRX = dict(proof="rev2_sbrx", module="ucie_adapter_sb", proven="as built; a PHY that cuts packets by the operation code it has received", used="the same", runs=["cut by the received opcode"])
LSM = dict(proof="rev2_lsm", module="ucie_adapter_lsm", proven=SHORT, used=LONG)
OLDANS = dict(proof="rev2_old", module="ucie_adapter_lsm", proven=SHORT + "; a PHY that ends an old message before it is Active again", used=LONG)
FDI = dict(proof="rev2_fdi", module="hbf_base_die_fdi", proven="as built", used="the same")
MUX = dict(proof="rev2_mux", module="hbf_sbreg_mux", proven="as built; a PHY that cuts packets by the operation code it has received", used="the same", runs=["cut by the received opcode"])
MUXRX = dict(proof="rev2_muxrx", module="hbf_sbreg_mux", proven="as built; one damaged header at a time, damage that the parity shows", used="the same")
WAIT = dict(proof="rev2_wait", module="hbf_sbreg, hbf_sbreg_mux, ucie_adapter_sb, ucie_adapter_lsm", used="65,536 cycles for a register, " + LONG)
STEPS = [f"one step: {n}" for n in "ASK,OPEN,DONE,FAIL,ERFAIL,lost page,read limit,swap,clear,free,mark,erase,questions,tables".split(",")]
CLAIMS = [
    dict(FIFO, text="words leave in the order in which they came; none is lost, none comes twice, none is taken when all places are full", asserts=["a_order", "a_made", "a_inside", "a_room", "a_stands"]),
    dict(FIFO, text="it takes a word whenever a place is free and shows one whenever one is inside", asserts=["a_ready", "a_valid"]),
    dict(RR, text="it chooses one of the requests: the first one behind the last that was served", asserts=["a_any", "a_one", "a_first"]),
    dict(RR, text="nobody waits longer than one round, one more if `done` comes late", asserts=["a_fair"]),
    dict(SLICE, text="order, no loss, no word twice; it stops the input only if the output stood still in the cycle before", asserts=["a_order", "a_made", "a_inside", "a_room", "a_stands", "a_flow", "a_shows"]),
    dict(PINS, text="commands keep their order, none is lost, and none overtakes data", asserts=["a_order", "a_made", "a_inside", "a_room", "a_stands", "a_behind"]),
    dict(PINS, text="everything else comes exactly STAGES cycles later", asserts=["a_ndv", "a_nd", "a_niv", "a_ni", "a_nqv", "a_nq", "a_state"]),
    dict(TX, finding="3.1", old="3.1", text="a flit leaves the window when, and only when, the partner has named it or a newer one that was sent; number 0 never gets to the sender (after 255 comes 1)",
         asserts=["a_leaves", "a_goes", "a_window", "a_zero"]),
    dict(TX, finding="3.7", old="3.7", text="every repeat has a reason of its own: the link came up, a Nak, or the full time without progress; so one repeat per time-out", asserts=["a_reason", "a_time", "a_single"]),
    dict(TX, text="flits leave in the order of their numbers, after a repeat from the first one that is not acknowledged, each with the payload that was taken under its number", asserts=["a_order", "a_keeps", "a_same"]),
    dict(TX, runs=["wrap"], text="the same from the reset over the wrap 255 -> 1, without any help of an induction", proven="16 places, time-out 20 cycles", asserts=["a_leaves", "a_zero"]),
    dict(TX, runs=["places at the pins"], text="the two places at the pins are used in turn: order, no loss, no flit twice", proven="any size: the sender before them is open", asserts=["u_pins.*"]),
    dict(TX, text="pl_trdy is 1 only when the header stage is free and nothing comes from the buffer: so it may load its data with pl_trdy", asserts=["a_free"]),
    dict(EQ, text="with that change every pin has the same value in every cycle as before, data where they are valid", asserts=["a_pins", "a_rdi", "a_write", "a_store", "a_read"]),
    dict(ROUTE, finding="1.12", old="1.12", text="every answer belongs to a command that this port has taken since the last flush, with this ID; also after a flush of one cycle", asserts=["a_read", "a_write"]),
    dict(ROUTE, text="nothing goes in or out during a flush", asserts=["a_shut"]),
    dict(RST, finding="2.8", old="2.8", runs=["NCH=1 short times"], proven="1 channel, filter 2, answer 5, cut 2, reset 3, drain 7 cycles",
         text="no reset without a request that came after the last one; also if it came during the answer", asserts=["a_why"]),
    dict(RST, runs=["NCH=1 short times"], proven="1 channel, filter 2, answer 5, cut 2, reset 3, drain 7 cycles",
         text="the host has its time for the answer, the parts go off and on in their order, nothing is reported that has not happened", asserts=["a_time", "a_nest", "a_told"]),
    dict(RST, runs=["NCH=1 shortest times"], proven="1 channel, filter 2, answer 2, cut 1, reset 1, drain 3 cycles", text="every request is served, in a limited time", asserts=["a_serve"]),
    dict(STAGE, finding="4.1", old="4.1", runs=["2 and 3 words a group", "9 and 18 words a group"], text="a word is never asked for while its write still waits at the port", asserts=["a_first"]),
    dict(STAGE, runs=["2 and 3 words a group", "9 and 18 words a group"], text="what HBM holds at a place when a read of it is taken is the word that the read wants; no write goes to a place while a read of it is under way",
         asserts=["a_right", "a_over"]),
    dict(STAGE, runs=["2 and 3 words a group", "9 and 18 words a group"], text="the ring and the places for the words from HBM never overflow; parts that stay are read from their own area", asserts=["a_ring", "a_place", "a_area"]),
    dict(WR, finding="1.5", old="1.5", text="the pages of a block that is given up, written anew or taken away have left the read buffers before anybody gets an answer that says so", asserts=["a_gone", "a_free", "a_job"]),
    dict(WR, text="one page per plane is between its OPEN and its end, and what is reported is this page", asserts=["a_open", "a_rep"]),
    dict(proof="lost", module="hbf_blk_look", finding="1.10", old="1.10", proven="4 planes, 4 blocks each, 2 pages; and the size of the design", used="128 planes, 64 blocks each, 1,024 pages",
         text="every lost page goes to the engine once, in order, with its block and page, also two in a row (up to 8 may wait)", asserts=["a_order", "a_made", "a_inside", "a_room", "a_stands"]),
    dict(BLK, finding="1.10", runs=STEPS, text="every lost page counts once, in the physical block it was read from", asserts=["a_lost"]),
    dict(BLK, finding="1.10", runs=STEPS, text="a block is retired once, by a command that is told so, with one event, and stays retired", asserts=["a_retire", "a_reason", "a_told"]),
    dict(BLK, runs=STEPS, text="no physical block belongs to two blocks of the host", asserts=["a_own"]),
    dict(BLK, runs=STEPS, text="no block is erased, by a write or by Secure Erase, that can still be read or that a page 0 is on its way to; only a page 0 is told to erase first", asserts=["a_safe", "a_scrub", "a_erase"]),
    dict(BLK, runs=STEPS, text="no new contents go into a bad block or one that has lost as many pages as allowed; a bad block stays bad", asserts=["a_weak", "a_bad"]),
    dict(BLK, runs=STEPS, text="after every step the tables agree with each other, and no change of an entry loses another one; every step ends", asserts=["a_rules", "a_fine", "a_alter", "a_quiet", "a_len"]),
    dict(BLK, runs=["one step: OPEN"], text="a second page 0 in a plane is never on its way: the answer 0x4 of this case does not occur with hbf_wr_dir", asserts=["a_never"]),
    dict(BLK, proof="erase", runs=["4 planes 5 blocks"], old="job for no zone", text="Secure Erase: an erase begins only for a job that runs, for zones that exist, and the end of the job is not reported before its last erase has ended",
         asserts=["a_runs", "a_begin"]),
    dict(BLK, proof="erase", runs=["4 planes 5 blocks"], text="Secure Erase: every block of every plane is looked at before the end is reported, every one that has to be erased is erased; an erase that failed is not reported as done",
         asserts=["a_once", "a_all", "a_next", "a_looks", "a_full", "a_fails"]),
    dict(START, old="empty flits hold up the start", text="once both FDIs are Active and both starts are asked for, both ends are ENABLED within 20 cycles, whatever came before and in between (empty and cancelled flits too)", asserts=["a_start"]),
    dict(START, text="nothing that comes before the first request counts as pending, so nothing holds up the own ActivateReq", asserts=["a_quiet"]),
    dict(SB, finding="NEW-SB-1", text="every header that is sent is bit for bit one of the eight that exist, so its two halves belong together, whatever changes while it goes out", asserts=["a_whole", "a_parity", "a_half", "a_data"]),
    dict(SB, finding="NEW-SB-1", text="a vendor message says what held when its second word was made, and when nothing waits any more the partner has the last value", asserts=["a_newest", "a_last"]),
    dict(LSM, finding="NEW-LSM-1", text="what stands at the outputs for messages in the first cycle of an error is what a machine without the error says there; from the second cycle on they are 0", asserts=["a_same", "a_silent", "a_stays"]),
    dict(LSM, text="a partner that alone was reset gets our capabilities once more together with the end of the link", asserts=["a_part"]),
    dict(OLDANS, finding="3.3, NEW-ADP-1", old="opens again", text="after a Retrain the link opens only with an answer from after it, or with a flit that has come", asserts=["a_new", "a_open", "a_again"]),
    dict(SBRX, finding="3.2", old="credits", text="receiver of messages: no credit goes back too often, and none is lost", asserts=["a_back", "a_book"]),
    dict(SBRX, finding="3.2", old="data as a message", text="data behind a damaged header are never taken for a message; behind the next sound packet without data all is in order again", asserts=["a_true", "a_order"]),
    dict(MUX, finding="3.2", old="cut by the received opcode", text="never more than four credits, none given back too often, none lost, never a packet without a place", asserts=["a_owed", "a_room", "a_back", "a_book"]),
    dict(MUX, finding="3.2", text="the adapter behind it sees the end of a packet where the multiplexer has put it", asserts=["a_cut"]),
    dict(MUXRX, finding="3.2", text="what is handed on, to the registers or to the adapter, is a packet that was sent; behind a sound packet without data all is in order again", asserts=["a_true", "a_order"]),
    dict(FDI, finding="2.9", old="as built", text="every handshake of the FDI is finished when the adapter is cut off at any time: receiver, clock, wake-up, presence", asserts=["a_rx", "a_clk", "a_wake", "a_pres"]),
    dict(WAIT, finding="NEW-ADP-1", runs=["no register requests CALM=7"], proven="RDI Active 8 cycles after the last word of the sideband; with 7 it fails at cycle 38",
         text="an answer from before a Retrain does not count behind it, also behind the multiplexer of the die", asserts=["a_new"]),
    dict(WAIT, finding="NEW-ADP-1", runs=["one request in front", "one request and interrupts"], proven="RDI Active 11 cycles after the last word, one register request in front, with and without interrupts",
         text="nor with a register request in front (with two in front the old answer can come late: cycle 43)", asserts=["a_new"]),
]

# Asked, and without an answer so far (goes into formal.json as "open")
OPEN = [
    dict(proof="stage", module="weight_stage", assertions=["h_need", "h_keep"], size="ring of 2**20 words, groups of 504 and 360 words",
         text="two helping inequalities about the fill of the ring; no answer in 10 minutes each (Yices, Bitwuzla); the third one, h_base, holds"),
    dict(proof="start", module="hbf_link_rx, npu_host_rx (pending), AOU_ACTIVATION_CTRL", assertions=["a_start"], size="ways of 3 cycles and more, any delay",
         text="the limit for the first start"),
    dict(proof="start", module="hbf_link_rx, npu_host_rx (pending), AOU_ACTIVATION_CTRL", assertions=["a_left", "a_data", "a_act", "a_cred"], size="without ONCE",
         text="a deactivation with data right before it, and a second start: never run"),
    dict(proof="adapter_eq", module="ucie_adapter_tx", assertions=["a_pins", "a_rdi", "a_write", "a_store", "a_read"], size="64 places, time-out 375 cycles, 256 bytes",
         text="for all times: the induction ended by time-out with 41 of 95 goals shown, none failed; shown to cycle 3"),
]
# ---- second look at the outside review: link state machine, sideband and its multiplexer (reviews/later_findings/answers/link.json)
PROOFS += [
    dict(name="rev2_sb", text="sideband packets of the adapter: `want` may change while a vendor message goes out",
         top="ucie_adapter_sb", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_sb.sv"], props=["rev2_sb.sv"],
         sizes=[dict(name="as built"), dict(name="property of the reviewer", defs=dict(THEIRS=1), steps=[("bmc", 10, dict(keep=["a_theirs"]))])],
         old_sizes=[dict(name="as built", steps=[("bmc", 16), ("pdr", None), ("cover", 12)])],
         steps=[("bmc", 16), ("pdr", None), ("cover", 12)],
         mutants=[dict(name="want in both halves", size="as built", edit=("rtl/ucie/ucie_adapter_sb.sv", "r_lp_cfg <= head[31:0];", "r_lp_cfg <= head[31:0] ^ (32'(want && cur == M_NUM) << 5);"),
                       steps=[("bmc", 10)], expect=["a_parity", "a_whole", "a_half"])],
         signals="rst_n put_cap put_want put_req put_rsp due want busy cur w crd r_lp_cfg_vld r_lp_cfg u_props.n u_props.w1 u_props.w2 u_props.l_told u_props.sent".split()),
]
PROOFS += [
    dict(name="rev2_lsm", text="link state machine of the adapter: message pulses in the first cycle of S_ERROR",
         top="rev2_lsm_pair", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_lsm.sv"], props=["rev2_lsm.sv"], small=dict(PMNAK_WAIT=2),
         cut=["b.fault"], sizes=[dict(name="short times")], steps=[("bmc", 12), ("ind", 2), ("cover", 16)],
         mutants=[dict(name="talks on after the error", size="short times", edit=("rtl/ucie/ucie_adapter_lsm.sv", "if (st == S_ERROR) {put_cap, put_req, put_rsp, put_wait, put_pmnak, put_parnak} <= '0;", ""),
                       steps=[("bmc", 12, dict(keep=["a_silent"]))], expect=["a_silent"])],
         signals="rst_n r_pl_state_sts got_cap got_own got_want got_req got_rsp a.st a.fault a.cause pa wa pb b.st".split()),
]
PROOFS += [
    dict(name="rev2_mux", text="credits of the multiplexer of the sideband, every word open",
         top="rev2_mux", files=["rtl/hbf/hbf_sbreg_pkg.sv", "rtl/hbf/hbf_sync_iso.sv", "rtl/hbf/hbf_sbreg_mux.sv"], props=["rev2_mux.sv"],
         sizes=[dict(name="cut by the received opcode"),
                dict(name="cut open", defs=dict(CUT_FREE=1), steps=[("bmc", 24, dict(keep=["a_owed"]))])],
         old_sizes=[dict(name="cut by the received opcode", steps=[("bmc", 20, dict(keep=["a_owed", "a_back"]))]),
                    dict(name="cut open", defs=dict(CUT_FREE=1), steps=[("bmc", 24, dict(keep=["a_owed"]))])],
         steps=[("bmc", 14), ("ind", 2, dict(keep=["a_owed", "a_room", "a_back", "a_book", "h_n", "h_end", "h_len", "h_held", "h_adp", "h_long"])), ("cover", 24)],
         signals="rst_n u.on vld word pn four held u.w_vld u.x_n u.x_end u.x_last u.x_wp u.x_rp u.x_void u.x_mine u.owed u.freed u.give r_lp_cfg_crd a_crd a_has x_valid".split()),
    dict(name="rev2_fdi", text="hbf_base_die_fdi: every handshake of the FDI is finished whenever the adapter is cut off",
         top="rev2_fdi", files=["rtl/hbf/hbf_sync_iso.sv", "rtl/hbf/hbf_base_die_fdi.sv"], props=["rev2_fdi.sv"],
         sizes=[dict(name="as built")], steps=[("bmc", 12), ("ind", 1), ("cover", 12)],
         old_sizes=[dict(name="as built", steps=[("bmc", 12, dict(keep=["a_rx"]))])],
         signals="rst_n adp_on a_pl_state_sts a_pl_rx_active_req pl_state_sts pl_rx_active_req lp_rx_active_sts u.st u.last u.used".split()),
]
PROOFS += [
    dict(name="rev2_sbrx", text="messages received by the adapter: credits, and data taken for a message",
         top="rev2_sbrx", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_sb.sv"], props=["rev2_wire.sv", "rev2_sbrx.sv"],
         sizes=[dict(name="cut by the received opcode"),
                dict(name="cut open", defs=dict(CUT_FREE=1), steps=[("bmc", 24, dict(keep=["a_back"]))])],
         mutants=[dict(name="no doubt", size="cut by the received opcode", edit=("rtl/ucie/ucie_adapter_sb.sv", "== 1'b0 && !doubt;", "== 1'b0;"),
                       steps=[("bmc", 12, dict(keep=["a_true"]))], expect=["a_true"])],
         old_sizes=[dict(name="data as a message", steps=[("bmc", 12, dict(keep=["a_true"]))]), dict(name="credits", steps=[("bmc", 14, dict(keep=["a_back", "a_book"]))]),
                    dict(name="credits, cut open", defs=dict(CUT_FREE=1), steps=[("bmc", 14, dict(keep=["a_back"]))])],
         steps=[("bmc", 8), ("ind", 2), ("cover", 16)],
         signals="rst_n vld word half data hit header pn four held u.n u.done u.doubt u.sure u.head_ok r_lp_cfg_crd first_ok said got ev_bad".split()),
]
PROOFS += [
    dict(name="rev2_muxrx", text="multiplexer of the sideband: data taken for a packet",
         top="rev2_muxrx", files=["rtl/hbf/hbf_sbreg_pkg.sv", "rtl/hbf/hbf_sync_iso.sv", "rtl/hbf/hbf_sbreg_mux.sv"], props=["rev2_wire.sv", "rev2_muxrx.sv"],
         sizes=[dict(name="as built")],
         mutants=[dict(name="believes too early", size="as built", edit=("rtl/hbf/hbf_sbreg_mux.sv", "assign sure   = proof || (sound && !more);", "assign sure   = proof || sound;"),
                       steps=[("bmc", 12, dict(keep=["a_true"]))], expect=["a_true"]),
                  dict(name="no doubt", size="as built", edit=("rtl/hbf/hbf_sbreg_mux.sv", "if (x_last) doubt <= !sure && (doubt || !fine);", "if (x_last) doubt <= 1'b0;"),
                       steps=[("bmc", 12, dict(keep=["a_true"]))], expect=["a_true"])],
         steps=[("bmc", 8), ("ind", 2), ("cover", 16)],
         signals="rst_n u.w_vld u.w half data hit header trouble u.x_n u.x_end u.x_last u.doubt u.proof u.sure u.fine u.x_wp u.x_rp u.x_void tag".split()),
]
PROOFS += [
    dict(name="rev2_old", text="link state machine of the adapter: an answer from before a Retrain",
         top="rev2_old", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_lsm.sv"], props=["rev2_old.sv"], small=dict(PMNAK_WAIT=2),
         sizes=[dict(name="short times")], old_sizes=[dict(name="short times", steps=[("bmc", 16, dict(keep=["a_new"]))]), dict(name="opens again", steps=[("bmc", 24, dict(keep=["a_again"]))])],
         mutants=[dict(name="answer kept in the gap", size="short times", edit=("rtl/ucie/ucie_adapter_lsm.sv", "if (!up) {rsp_in, req_out, rsp_out} <= '0;", "if (fall) {rsp_in, req_out, rsp_out} <= '0;"),
                       steps=[("bmc", 24, dict(keep=["a_again"]))], expect=["a_again"])],
         steps=[("bmc", 14), ("ind", 2), ("cover", 24)],
         signals="rst_n r_pl_state_sts got_cap got_own got_req got_rsp old heard u.st u.up u.rsp_in u.req_out u.rsp_out fresh late".split()),
]
PROOFS += [
    dict(name="rev2_wait", text="base die: an old answer that waits in the multiplexer until the RDI is Active again",
         top="rev2_wait", files=["rtl/ucie/ucie_adapter_pkg.sv", "rtl/ucie/ucie_adapter_sb.sv", "rtl/ucie/ucie_adapter_lsm.sv", "rtl/hbf/hbf_csr_pkg.sv",
                                 "rtl/hbf/hbf_sbreg_pkg.sv", "rtl/hbf/hbf_sync_iso.sv", "rtl/hbf/hbf_sbreg_mux.sv", "rtl/hbf/hbf_sbreg.sv"],
         props=["rev2_wait.sv"], small=dict(PMNAK_WAIT=2),
         sizes=[dict(name="with register requests", steps=[("cover", 60)]), dict(name="two requests in front", params=dict(CALM=10), defs=dict(LONG=2), steps=[("cover", 64)]),
                dict(name="one request in front", params=dict(CALM=10), defs=dict(LONG=1), steps=[("bmc", 56, dict(keep=["a_new"]))]),
                dict(name="one request, is it there", params=dict(CALM=10), defs=dict(LONG=1, SEEN=1, IRQ=1), steps=[("cover", 56)]),
                dict(name="one request and interrupts", params=dict(CALM=10), defs=dict(LONG=1, IRQ=1), steps=[("bmc", 56, dict(keep=["a_new"]))])]
               + [dict(name=f"no register requests CALM={c}", params=dict(CALM=c), defs=dict(NO_REGS=1), steps=[("bmc", 50, dict(keep=["a_new"]))]) for c in (3, 6, 7)],                # more than 7: fewer cases still
         steps=[("bmc", 40)],
         signals="rst_n r_pl_state_sts vld kind pn calm u_reg.ts u_reg.u_mux.x_wp u_reg.u_mux.x_rp a_pl_cfg_vld got_cap got_own got_req got_rsp put_req put_rsp u_lsm.st u_lsm.up u_lsm.rsp_in heard".split()),
]
# ---- one flash channel is late: the counters of the channels and the chain that brings them the news (docs/design/late.md)
LATE_RTL = [f"rtl/engine/{n}.sv" for n in ("eng_pkg", "eng_fifo", "eng_join", "eng_xnet")] + ["rtl/weight_stage_ctl.sv"]
PROOFS += [
    dict(name="late", text="weight_stage_far and eng_xnet: a channel that is ahead waits for the last one, the last one never waits, and nothing locks up",
         top="late_chain", files=LATE_RTL, props=["late_chain.sv"],
         sizes=[dict(name=f"NCH={n} AHEAD={a}", params=dict(NCH=n, PART_LG=2, AHEAD=a, B=2), steps=[("bmc", 2*n + 14), ("ind", 2*n + 14), ("cover", 2*n + 14 + 2*a, dict(elsewhere=["c_moves"]))])
                for n in (2, 3) for a in (1, 2, 3)],
         mutants=[dict(name="turns the own event round, not the one of all channels", size="NCH=2 AHEAD=1", edit=("rtl/engine/eng_xnet.sv", "first ? ev_o[EV_PART] : gn_i;", "first ? ev_part : gn_i;"),
                       steps=[("bmc", 16, dict(keep=["a_held", "a_count"]))], expect=["a_held", "a_count"]),
                  dict(name="every station turns its own news round", size="NCH=3 AHEAD=1", edit=("rtl/engine/eng_xnet.sv", "first ? ev_o[EV_PART] : gn_i;", "ev_o[EV_PART];"),
                       steps=[("bmc", 20, dict(keep=["a_held", "a_last", "a_moves"]))], expect=["a_held", "a_last", "a_moves"]),
                  dict(name="forgets the news when a part of its own comes in the same cycle", size="NCH=2 AHEAD=1",
                       edit=("rtl/weight_stage_ctl.sv", "lead <= lead + W'(ev_part) - W'(ev_all);", "lead <= ev_part ? lead + 1'b1 : lead - W'(ev_all);"),
                       steps=[("bmc", 30, dict(keep=["a_last", "a_moves"]))], expect=["a_last", "a_moves"]),
                  dict(name="holds the last channel, too", size="NCH=2 AHEAD=1", edit=("rtl/weight_stage_ctl.sv", "lead >= W'(cfg_ahead) && runs;", "lead + 1'b1 >= W'(cfg_ahead) && runs;"),
                       steps=[("bmc", 24, dict(keep=["a_moves"]))], expect=["a_moves"]),
                  dict(name="holds one part too late", size="NCH=2 AHEAD=1", edit=("rtl/weight_stage_ctl.sv", "lead >= W'(cfg_ahead) && runs;", "lead > W'(cfg_ahead) && runs;"),
                       steps=[("bmc", 16, dict(keep=["a_held"]))], expect=["a_held"])],
         signals="rst_n begins ends want runs busy known far lead p u g gn least rest age".split()),
]
LATE = dict(proof="late", module="weight_stage_far, eng_xnet", proven="2 and 3 channels, up to 4 parts on their way, bounds 1, 2 and 3", used="16 channels, up to 128 parts, bound 1")
CLAIMS += [
    dict(LATE, text="every channel counts the parts that have come to it and not yet to all the others; the count never overflows and no news gets lost", asserts=["a_count"]),
    dict(LATE, text="the last channel is never held, 2 x channels + 3 cycles after the last end of a part at the latest", asserts=["a_last"]),
    dict(LATE, text="a channel is held when it is `cfg_ahead` parts or more before the last one and its part belongs to the layer in work, and only then", asserts=["a_held", "a_why"]),
    dict(LATE, text="as long as every channel that is not held moves on within B cycles, the last channel moves on, too: the hold makes no ring of waiting channels", asserts=["a_moves"]),
]
