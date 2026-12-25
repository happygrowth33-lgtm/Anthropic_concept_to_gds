"""Signals between Python and tb_hbf_blk.sv or tb_hbf_cmd.sv: one packed vector in each direction, one access per cycle.
run.py turns the two lists into the types in_t and out_t (fields.svh). (name, type, bits)"""
import re

PB_W, NEXT_W, RDC_W = 7, 11, 20
vec = lambda n: (f"logic [{n-1}:0]" if n > 1 else "logic", n)
two = lambda n: (f"logic [1:0][{n-1}:0]", 2 * n)


def cmd(pl, blk, lb):
    """hbf_cmd. Of the 1152 cells of a beat Python knows the first 32, the bench makes the others out of them."""
    row, hrow = PB_W + blk, 23 - pl
    into = [("own", *vec(1)), ("cfg_stall_pm", *vec(10)), ("cfg_tr", *vec(16)), ("cfg_tprog", *vec(16)), ("cfg_ters", *vec(16)), ("cfg_trst", *vec(16)),
            ("rc_valid", *vec(2)), ("rc_op", *two(3)), ("rc_plane", *two(pl)), ("rc_row", *two(hrow)), ("rc_lvl", *two(3)),
            ("rd_valid", *vec(2)), ("rd_plane", *two(pl)), ("rd_beat", *two(5)), ("rd_free", *vec(2)),
            ("wc_valid", *vec(2)), ("wc_op", *two(3)), ("wc_plane", *two(pl)), ("wc_row", *two(row)),
            ("wi_valid", *vec(2)), ("wi_plane", *two(pl)), ("wi_beat", *two(5)), ("wi_word", *two(32)),
            ("bc_valid", *vec(2)), ("bc_op", *two(3)), ("bc_plane", *two(pl)), ("bc_row", *two(row)), ("bc_lvl", *two(3)),
            ("bd_valid", *vec(2)), ("bd_plane", *two(pl)), ("bd_beat", *two(5)), ("bd_free", *vec(2)),
            ("bi_valid", *vec(2)), ("bi_plane", *two(pl)), ("bi_beat", *two(5)), ("bi_word", *two(32)),
            ("mr_phys", *two(PB_W)), ("ev_ready", *vec(2)), ("deaf", *vec(1 << pl))]
    out = [("idle", *vec(1)), ("rc_ready", *vec(2)), ("wc_ready", *vec(2)), ("bc_ready", *vec(2)), ("bi_ready", *vec(2)),
           ("mp_valid", *vec(2)), ("mp_block", *two(lb + pl)), ("mp_page", *two(blk)),
           ("ev_valid", *vec(2)), ("ev_block", *two(lb + pl)), ("ev_phys", *two(PB_W)),
           ("nc_valid", *vec(2)), ("nc_ready", *vec(2)), ("nc_op", *two(3)), ("nc_plane", *two(pl)), ("nc_row", *two(row)), ("nc_lvl", *two(3)),
           ("nd_valid", *vec(2)), ("nd_plane", *two(pl)), ("nd_beat", *two(5)), ("nd_free", *vec(2)),
           ("ni_valid", *vec(2)), ("ni_plane", *two(pl)), ("ni_beat", *two(5)), ("ni_word", *two(32)), ("ni_same", *vec(2)),
           ("nq_valid", *vec(2)), ("nq_word", *two(32)), ("nq_same", *vec(2)), ("nr_ready", *vec(2)),
           ("np_idle", *vec(1 << pl)), ("np_data", *vec(1 << pl)), ("np_fail", *vec(1 << pl)), ("np_idle_o", *vec(1 << pl))]
    return into, out


def lists(pl, blk, lb):
    """hbf_blk"""
    bw, hw = lb + pl, 23 - blk
    into = [("own", *vec(1)), ("walk", *vec(1)), ("cfg_wls", *vec(2)), ("cfg_keep", *vec(1)), ("cfg_rd_limit", *vec(RDC_W)), ("cfg_lost_limit", *vec(2)),
            ("wb_valid", *vec(1)), ("wb_op", *vec(3)), ("wb_block", *vec(bw)), ("wb_page", *vec(blk)),
            ("lk_valid", *vec(1)), ("lk_block", *vec(hw)), ("ue_valid", *vec(2)), ("ue_page", *two(23)),
            ("mp_valid", *vec(2)), ("mp_block", *two(bw)), ("mp_page", *two(blk)),
            ("ev_valid", *vec(2)), ("ev_block", *two(bw)), ("ev_phys", *two(PB_W)),
            ("er_ready", *vec(1)), ("ed_valid", *vec(1)), ("ed_plane", *vec(pl)), ("ed_fail", *vec(1)), ("ib_ready", *vec(1)),
            ("ad_valid", *vec(1)), ("ad_op", *vec(2)), ("ad_a", *vec(5)), ("ad_b", *vec(5)), ("ad_zones", *vec(32)), ("ad_stop", *vec(1)),
            ("bm_req", *vec(1)), ("bm_idx", *vec(8)), ("bq_req", *vec(1)), ("bq_block", *vec(bw)),
            ("tb_valid", *vec(1)), ("tb_we", *vec(1)), ("tb_sel", *vec(1)), ("tb_addr", *vec(bw + 1)), ("tb_wdata", *vec(40)),
            ("lv_ready", *vec(1))]
    # the engine first: which step it works on. Only the order of the steps is taken from it, what they do is checked
    out = [("st", *vec(6)), ("kind", *vec(4)), ("s_b", *vec(lb)), ("s_bo", *vec(lb)), ("s_p", *vec(pl)), ("s_pg", *vec(blk)),
           ("s_second", *vec(1)), ("s_phys", *vec(PB_W)), ("s_cfg", *vec(5 + RDC_W)),
           ("idle", *vec(1)), ("lk_retired", *vec(1)), ("lk_over", *vec(1)), ("lk_blank", *vec(1)), ("ue_retire", *vec(2)), ("mr_phys", *two(PB_W)),
           ("ev_ready", *vec(2)), ("wb_ready", *vec(1)), ("wa_valid", *vec(1)), ("wa_status", *vec(4)), ("wa_info", *vec(3)), ("wa_phys", *vec(PB_W)),
           ("wa_erase", *vec(1)), ("wa_next", *vec(NEXT_W)), ("er_valid", *vec(1)), ("er_plane", *vec(pl)), ("er_phys", *vec(PB_W)),
           ("ib_valid", *vec(1)), ("ib_block", *vec(bw)), ("ad_ready", *vec(1)), ("ad_done", *vec(1)), ("ad_dop", *vec(2)), ("ad_status", *vec(4)),
           ("ad_busy", *vec(1)), ("ad_left", *vec(16)), ("bm_ack", *vec(1)), ("bq_ack", *vec(1)), ("bq_map", *vec(31)), ("bq_phy", *vec(40)),
           ("tb_ready", *vec(1)), ("tb_rvalid", *vec(1)), ("tb_rdata", *vec(40)), ("walk_done", *vec(1)), ("tab_dirty", *vec(1)), ("lv_valid", *vec(1)), ("lv_event", *vec(44)),
           ("st_pec_sum", *vec(32)), ("st_pec_max", *vec(16)), ("st_avg", *vec(32)), ("st_retired", *vec(16)), ("st_bad", *vec(16)), ("st_spare_min", *vec(3))]
    return into, out


def places(fields):
    """{name: (shift, mask)}; the first field has the highest bits"""
    at, pos = {}, sum(n for *_, n in fields)
    for name, _, n in fields:
        pos -= n
        at[name] = (pos, (1 << n) - 1)
    return at


def steps(engine):
    """Names of the states and kinds of steps, from the source of the engine."""
    names = lambda typ: re.sub(r"//.*", "", re.search(r"enum logic [^{]*\{([^}]*)\} " + typ, engine).group(1)).replace("\n", " ").replace(",", " ").split()
    return names("st_t"), names("kind_t")


def svh(both):
    text = ""
    for typ, fields in zip(("in_t", "out_t"), both):
        text += "typedef struct packed {\n" + "".join(f"    {t} {n};\n" for n, t, _ in fields) + f"}} {typ};\n"
    return text
