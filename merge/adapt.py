#!/usr/bin/env python3
"""Scripts of the benches that name places of the circuits by their text or by their file: the shared version with the places of the layout version.

  python3 adapt.py            makes merge/hand/<file> new out of today's shared version  and records it with merge.py
Every pair (old, new) must stand there exactly once; if an owner changes one of them, this stops and names it."""
import subprocess, sys
from pathlib import Path
S = Path("$S"); HERE = S / "merge"; M = Path("this repository")
RD = "        .clk, .rst_n, «.cold», "
T = {
"tb/hbf/mutate.py": [
    ('"&& !is.err && «of_occ != 3\'(OF_N)»;"', '"is_v && sk_rdy && «!of_full»;"'),
    ('"? «cfg_thr_gap - 16\'d2» : \'0;", "cfg_thr_gap - 16\'d3"', '"gap <= gap_two ? \'0 : «thr_gap - 16\'d2»;", "thr_gap - 16\'d3"'),
    ('"= |unc && «!(bad && dq_tag[4:0] != \'0)»;"', '"= |unc && «!(bad && ot[4:0] != \'0)»;"'),
    ('"bad     <= |unc || («bad» && dq_tag[4:0] != \'0);"', '"bad_nx    = |unc || («bad» && ot[4:0] != \'0);"'),
    ('"q_any[g] && «!(iv && iv_page[1:0] == 2\'(g))»;"', '"q_pick[g] & {4{«!(iv && iv_page[1:0] == 2\'(g))»}};"')],
"tb/hbf_wr/mutate.py": [("\"!rd && («!fw_valid || fw_ready») && !dm_busy;\"", "\"rd == '0 && («!fw_valid || fw_ready») && !dm_busy;\""),
                           (".beat({e_t.pair, «1'(b)»})", ".beat({e_n.pair, «1'(b)»})")],              # the pattern is made a cycle earlier since write's version of 19:26
"tb/hbf_blk/mutate.py": [('".i_valid(«s3_v»), .i_ready(q_rdy)", "s2_v"', '".i_valid(«v[MR_LAT]»), .i_ready(p_rdy)", "v[MR_LAT-1]"')],
# tb/hbf_boot/mutate.py: boot's own list fits the split circuit since 21:02
"tb/hbf_boot/synth.py": [
    ('''UNITS = {"hbf_boot": (["hbf_ecc/bch_code_pkg", "hbf_ecc/bch_enc", "hbf_ecc/bch_dec", "hbf/hbf_boot_pkg", "hbf/hbf_boot_io", "hbf/hbf_boot_tab",
                       "hbf/hbf_boot"], "PL_LG 7"),
''', '''UNITS = {"hbf_boot": (["hbf/hbf_boot_pkg", "hbf/hbf_boot_io", "hbf/hbf_boot_tab", "hbf/hbf_boot"], "PL_LG 7"),
         "hbf_boot_dat": (["hbf_ecc/bch_code_pkg", "hbf_ecc/bch_enc", "hbf_ecc/bch_dec_seq", "hbf/hbf_boot_pkg", "hbf/hbf_boot_dat"], "PL_LG 7"),
''')],
"tb/hbf_csr/mutate.py": [
    ('".fl_hold(«a_same» || stop_rd)", "1\'b0"),', '".fl_hold(ta.stop || ta.stop_rd || «a_same» || (ar_new && nw_new)),", "1\'b0"),'),
    ('("write that came in with the read compared a cycle later", "hbf_route.sv", ".fl_hold(«a_same» || stop_rd)", "a_late"),',
     '("write that came in with the read compared a cycle later", "hbf_route.sv", "|| a_same || («ar_new» && nw_new)),", "1\'b0"),'),
    ('''"assign a_same = «(aq_v[0] && hit(aq[0], ar))» ||",
     "aq_v[0] && hit(aq[0], ar) && !a_age[WAIT_LG]"''', '''"assign a_same = «(nw_v[0] && nw[0] == ar.addr[ADDR_W-1:PG_LO])» ||",
     "nw_v[0] && nw[0] == ar.addr[ADDR_W-1:PG_LO] && !a_age[WAIT_LG]"'''),
    ('".fl_hold(a_same || «stop_rd»)"', '".fl_hold(ta.stop || «ta.stop_rd» || a_same ||"'),
    ('"stop_rd && (&ar_fl0) && «f_ar_valid == \'0»;"', '"<= ar_fl0 && «!a_fl»;"'),
    ('"stop_rd && «(&ar_fl0)» && f_ar_valid"', '"<= «ar_fl0» && !a_fl;"'),
    ('"lr_code <= «ok ? {3\'d0, ST_PENDW} : rd_code»;", "rd_code"', '"lr_code <= «ta.ok ? {3\'d0, ST_PENDW} : ta.rd_code»;", "ta.rd_code"'),
    ('"|| «(aq_v[1] && hit(aq[1], ar))»;"', '"|| «(nw_v[1] && nw[1] == ar.addr[ADDR_W-1:PG_LO])»;"'),
    ('"&& !lb_v && «!r_left» && !b_left"', '"&& !lr_v && «!r_left» && {fr_done"'),
    ('"&& !lb_v && !r_left && «!b_left»"', '"&& !lb_v && «!b_left» && {fb_done"'),
    ('"(flushing && !empty) && «!(severe && closed)»;"', '"!(flushing && !drained) && «!(severe && closed)»;"'),
    ('"else if («(&ar_fl0) && (&aw_fl0)» && !closed)"', '"else if («idle» && !closed) cool"'),
    ('''"open_w   <= «!flush && !(flushing && !empty)»;",
     "!flush && !(flushing && !empty) && !(severe && closed)"''', '''"open_w   <= «!flush && !(flushing && !drained)»;",
     "!flush && !(flushing && !drained) && !(severe && closed)"'''),
    ('"«(flushing && !d_ov && !aw_v)»"', '"«(tw.flush && !d_ov && !aw_v)»"'),
    ('"flushing <= flush || (flushing && «!empty»);", "ar_none != \'1"', '"flushing <= flush || (flushing && «!drained»);", "!(ebb == \'1 && ra_empty == \'1)"'),
    ('"&& «f_ar_valid == \'0» &&"', '"<= aw_fl0 && «!w_fl»;"'),
    ('"if («b_valid[p]» && b_user[p][1:0] != 2\'b00) ad_wait"', '"|| («b_valid[p]» && b_user[p][1:0] != 2\'b00);"'),
    ('"wc_v & m_w_valid & ~m_w_ready & «~m_b_valid»,"', '"wc_v & w_have & «~b_busy»,"'),
    ('"rc_v & «~m_r_valid»};"', '"rc_v & «~r_busy»};"'),
    ('"if («flushing && !side») code_nx = C_MUTE;"', '"if («fl_q && !side») code_nx = C_MUTE;"'),
    ('"(m_b_valid == \'0 && «!ad_wait» &&"', '"(b_busy == \'0 && «!ad_q» &&"'),
    ('"else if («fl_idle» && rd_idle) {cfg_retry_host"', '"cfg_ask && «free_q» && (rd_idle"'),
    ('"(wc_end & {4{«!later»}})"', '": wc_end & {4{«!later»}};"'),
    ('"else if (fl_idle && «rd_idle») {cfg_retry_host,"', '"free_q && («rd_idle» || cfg_n[4]) ?"'),
    ('''EXTRA = {       # what a bug needs beside its place, for the copy: here the comparison of a read with the write places as they were
    "hbf_route.sv": [("        logic [WAIT_LG:0]   a_age;\\n", "        logic [WAIT_LG:0]   a_age;\\n        logic               a_late;\\n"),
                     ("        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (", """        logic [1:0]         old_v;
        cmd_t [1:0]         old_q;
        always_ff @(posedge clk) {old_v, old_q} <= {aq_v, aq};
        assign a_late = (old_v[0] && hit(old_q[0], ar)) || (old_v[1] && hit(old_q[1], ar));
        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (""")]}
''', '''EXTRA = {}      # what a bug needs beside its place, for the copy: file -> [(old, new)]
''')],
# tb/hbf_top/mutate.py: top's own list fits the split circuit since 22:10
}
bad = 0
for f, pairs in T.items():
    if sys.argv[1:] and f not in sys.argv[1:]: continue
    src = M / f; t = src.read_text()
    for a, b in pairs:
        if t.count(a) != 1: print(f"{f}: stands there {t.count(a)} times: {a[:120]!r}"); bad += 1; continue
        t = t.replace(a, b)
    d = HERE / "hand" / f; d.parent.mkdir(parents=True, exist_ok=True); d.write_text(t)
if bad: sys.exit(1)
fs = [f for f in T if not sys.argv[1:] or f in sys.argv[1:]]
subprocess.run([sys.executable, str(HERE / "merge.py"), "hand", *fs, "-w", "shared version with the places of the layout version (merge/adapt.py)"], check=True)
