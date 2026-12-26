"""Faults that run.py plants in copies of the circuits: `python tb/two_die/run.py faults`.

All of them are in one build, and test_two_faults.py switches on one at a time by its number. For each fault the scene that ought to see it is played first, then, if it
does not, the others.
"""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("die_mutate", ROOT / "tb/hbf_die/mutate.py")
die = importlib.util.module_from_spec(spec)
spec.loader.exec_module(die)                            # how a switch is put around a piece of text

SWITCH = """
package hbf_bug;
    int n;                                              // number of the fault that is there, 0: none
endpackage
module bug_switch(input wire clk);
    int n;                                              // set by the test
    initial {n, hbf_bug::n} = '0;
    always @(posedge clk) hbf_bug::n <= n;
endmodule
bind tb_two bug_switch u_bug (.clk);
"""
PLAIN, WRITES, ERRORS, LOST = "layers", "writing", "errors", "lost"
FAULTS = [  # where, name, file in rtl, text with the part to be broken between the marks, what stands there instead, scene to begin with
    ("compute die", "data of lanes 0 and 1, 2 and 3 swapped", "npu/npu_rd_core.sv", ".r_data(r_data[«p»])", "p ^ 1", PLAIN),
    ("compute die", "one bit of the address wrong for every fourth page of a lane", "hbf_rd_lane_ctl.sv", "36'({«ar_q.page», lane_id, ar_q.beat, 6'd0});",
     "ar_q.page ^ $bits(ar_q.page)'(ar_q.page[1:0] == 2'd3)", PLAIN),
    ("compute die", "beat at the place of its neighbour dropped by the receiver", "link/npu_host_rx.sv", "assign v    = «left ? q_v[p-1] : q_v[p] && !a_up[p]»;",
     "!left && q_v[p] && !a_up[p]", PLAIN),
    ("compute die", "rest of a beat lost that runs over two flits", "link/npu_host_rx.sv", "q[k][m] |= {40{«a_over[n]»}} & g[m - here];", "a_over[n] && n != 3", PLAIN),
    ("compute die", "credits for read data of port 2 never given back", "link/npu_host_give.sv",
     "left_r[q] + («r_free[q]» ? 10'd14 : 10'd0) - (send && p == 2'(q) ? worth(cr)", "r_free[q] && q != 2", PLAIN),
    ("compute die", "staging: fetched from the place of another slot", "weight_stage_ctl.sv", "r_ra    <= «p_ra[r_i]»;", "p_ra[slot_t'(r_i ^ slot_t'(1))]", PLAIN),
    ("compute die", "staging: group number of a fetch always 0", "weight_stage_ctl.sv", "{1'b0, p_tag[r_i], «p_rp[r_i]», p_kind[r_i],", "6'd0", PLAIN),
    ("compute die", "down part looked for one page too far", "engine/eng_announce.sv", "dp <= ly_page + «cfg_down»;", "cfg_down + 1'b1", PLAIN),
    ("compute die", "a term of a sum forgotten when the terms follow without a gap", "engine/eng_reduce.sv", "a3    <= sd[2].first ? '0 : «fresh ? y : acc[sd[2].n]»;",
     "acc[sd[2].n]", PLAIN),
    ("compute die", "own adapter keeps its state when the link is started again", "link/npu_link_csr.sv",
     "if (step == 5'd15) {link_rst_n, adp_rst_n} <= {run_l, «run_l && run_a»};", "1'b1", LOST),
    ("compute die", "a lost link is not reported", "link/npu_link_csr.sv", "irq_on && (irq || (adp_on && «(link_down || link_error)»));", "1'b0", LOST),
    ("link", "flit taken although the check sum of its second half is wrong", "ucie/ucie_adapter_rx.sv", "assign is_e   = (rem0 == ref_e && «rem1 == ref_e») ||", "1'b1", ERRORS),
    ("link", "repeat begins one flit too late", "ucie/ucie_adapter_tx.sv", "rd_ptr <= «wr_ptr - RETRY_LG'(cnt)»;", "wr_ptr - RETRY_LG'(cnt) + 1'b1", ERRORS),
    ("link", "a lost flit is never sent again", "ucie/ucie_adapter_tx.sv", "cnt_a != '0 : «(hit && ack_nak && cnt_a != '0) || late»;", "1'b0", ERRORS),
    ("base die", "decoder corrects nothing", "hbf_ecc/bch_dec.sv", "o_data <= d[8] && !er[8] ? «data8 ^ rt» : data8;", "data8", ERRORS),
    ("base die", "credits for read requests of port 0 never given back", "link/hbf_link_give.sv", "assign back  = {8'd0, w_free, «ar_free», aw_free};", "ar_free & 4'b1110",
     PLAIN),
    ("base die", "beat dropped when the sender is full", "link/hbf_link_tx.sv", "assign r_ready[p] = «!rs[p] || pop»;", "1'b1", PLAIN),
    ("base die", "wrong plane sensed", "hbf/hbf_rd_sense.sv", "assign sn_plane = {«sn_b[sn_g][PL_LG-2:1]», sn_g};", "sn_b[sn_g][PL_LG-2:1] ^ (PL_LG-2)'(1)", PLAIN),
    ("base die", "second page buffer of a plane taken for the first", "hbf/hbf_rd_port.sv", "old.page[PL_LG-1:2], «cq_e[cq_rp[CQ_LG-1:0]]»};", "1'b0", PLAIN),
    ("base die", "odd beats of a page written with the pattern of the even ones", "hbf/hbf_wr_ld.sv", ".beat({e_n.pair, «1'(b)»}), .pat(pat_n[b])", "1'b0", WRITES),
    ("base die", "program goes to the neighbouring page of the block", "hbf/hbf_wr_ld.sv", "put_p ? {OP_PROG, o_t.plane, o_t.phys, «o_t.pg»}", "o_t.pg ^ BLK_LG'(1)", WRITES),
    ("base die", "a reset of the link leaves the adapter as it is", "hbf/hbf_rst.sv", "part <= «quiet[c] ? P_LINK  : P_CH»;", "3'b010", LOST),
]


def plant(there):
    """Copies of the files with a switch around every place, in the folder `there`; a file that stands there already is taken as it is. Returns their names in rtl."""
    edits = {}
    for k, (_, name, file, where, bad, _) in enumerate(FAULTS, 1):
        head, good, tail = re.split("[«»]", where)
        text = original(there, file)
        assert text.count(head + good + tail) == 1, f"{name}: text found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, []).append((at, at + len(good), k, bad))
    for file, es in edits.items():
        text = original(there, file)
        (there / file).parent.mkdir(parents=True, exist_ok=True)
        (there / file).write_text(die.render(text, 0, len(text), es))
    (there / "bug.sv").write_text(SWITCH)
    return list(edits)


def original(there, file):
    return (there / file if (there / file).exists() else ROOT / "rtl" / file).read_text()


def why(out):
    """What has ended a run: the last word of the test, or the assertion that has stopped the simulator. Files without their folders."""
    said = re.findall(r"^VERDICT (.*)", out, re.M) or [" ".join(x) for x in re.findall(r"Assertion failed in \S*?((?:\w+\.)?[\w\[\]]+\.\w+): (.*)", out)]
    return re.sub(r"(?<!\S)/\S+/", "", said[0] if said else "ended without a word: " + " | ".join(out.splitlines()[-3:]))
