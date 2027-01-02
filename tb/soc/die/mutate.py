#!/usr/bin/env python3
"""Planted faults for the joined die. Each one changes a single place in one file; all of them stand in one program, the environment variable FAULT = number wakes one, 0 none.
  python tb/soc/die/mutate.py            the list, and whether every text still stands exactly once in its file
files() writes changed copies into a folder and gives back the lists of files with them. $F in a text becomes the question whether this fault is awake.
(block, name, file, what is wrong, right text, wrong text). `block` says which block has to be the real one, not its stand-in."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PKG = """package fault_pkg;                      // which planted fault is awake; one copy of the number in every block that is translated by itself
    import "DPI-C" function int planted_fault();
    int no = planted_fault();
endpackage
"""
S = "rtl/soc/"
FAULTS = [
    # controller and its bridge to the half clock
    ("ctl", "packet_not_taken", S + "soc_half.sv", "the bridge to the half clock says 'taken' in the wrong half of the slow cycle too", "assign o_ready = div;", "assign o_ready = div || $F;"),
    ("ctl", "place_not_back", S + "pkt_if.sv", "the place of a vector tile's record is not counted when it comes back", "5'(back && !no_ack[y][x][k]) - 5'(taken)", "5'(back && !no_ack[y][x][k] && !($F && VEC_Y[y])) - 5'(taken)"),
    ("ctl", "record_without_place", S + "pkt_if.sv", "a record is sent although its queue is full", "q_to[s_addr[1:0]], q_ok[s_addr[1:0]]};", "q_to[s_addr[1:0]], q_ok[s_addr[1:0]] || $F};"),
    ("ctl", "record_twice", S + "pkt_if.sv", "a record goes out twice",
     "always_ff @(posedge clk or negedge rst_n)\n        if (!rst_n) tx_pend <= 1'b0;\n        else        tx_pend <= go || (tx_pend && !tx_out);",
     "logic tx_again;\n    always_ff @(posedge clk or negedge rst_n)\n        if (!rst_n) {tx_pend, tx_again} <= '0;\n        else begin\n            tx_pend <= go || (tx_pend && !(tx_out && (tx_again || tk != REC || !$F)));\n"
     "            if (tx_out) tx_again <= $F && tk == REC && !tx_again;\n        end"),
    ("ctl", "counter_neighbour", S + "pkt_if.sv", "an ADD for a counter of the controller goes to the next one", "else if (r_add && r_addr[13:8] == 6'(k))", "else if (r_add && r_addr[13:8] == 6'(k) - 6'($F))"),
    # mesh
    ("mesh", "copy_twice", S + "mesh_router.sv", "a copy that has left is asked for again", "else if (k == 0)          q[i][0].to <= left_over[i];", "else if (k == 0)          q[i][0].to <= $F ? q[i][0].to : left_over[i];"),
    ("mesh", "copy_lost", S + "mesh_router.sv", "the queue moves on after the first copy of a group", "assign i_pop[i] = occ[i][0] & (left_over[i] == '0);", "assign i_pop[i] = occ[i][0] & (left_over[i] == '0 || ($F && left_over[i] != q[i][0].to));"),
    ("mesh", "own_port_full", S + "own_port.sv", "the socket says 'ready' one cycle too long", "mi_ready <= n_n != NW'(DEPTH);", "mi_ready <= ($F ? n : n_n) != NW'(DEPTH);"),
    ("mesh", "ring_too_early", S + "ss_port.sv", "a link reads its ring one register too early", "s2 ? {rp[RING-2:0], rp[RING-1]} : rp", "($F ? s1 : s2) ? {rp[RING-2:0], rp[RING-1]} : rp"),
    # memory port
    ("mem", "wrong_column", S + "mem_node.sv", "the answers of a port go to the tile beside the one that asked", "1'b0, c_far, c_ym, c_xm, c_out};", "1'b0, c_far, c_ym, $F ? {c_xm[9:3], c_xm[1], c_xm[2], c_xm[0]} : c_xm, c_out};"),
    ("mem", "group_too_early", S + "mem_node.sv", "a group read starts although one member has not asked yet", "wire                    g1_all  = !g1_grp || cnt >= g1.members;", "wire                    g1_all  = !g1_grp || cnt + $bits(cnt)'($F) >= g1.members;"),
    ("mem", "wrong_quarter", S + "mem_node.sv", "a quarter of a sum lands in the place of its neighbour", "put_q = {4{q_ok}} & (4'd1 << q_q);", "put_q = {4{q_ok}} & (4'd1 << (q_q ^ 2'($F)));"),
    ("mem", "ack_wrong_place", S + "mem_node.sv", "the ACK of a stored word names the next place", "{3'd0, 3'd0, x, y, 2'd0, 1'b0, aq_i}", "{3'd0, 3'd0, x, y, 2'd0, 1'b0, aq_i ^ $bits(aq_i)'($F)}"),
    ("mem", "next_word", S + "mem_node.sv", "every answer of a field with more than one word names the wrong place", "wire  [16:0]            c_a2 = c_k[0] ? step(c_rk, c_a, 1'b0) : c_a;", "wire  [16:0]            c_a2 = c_k[0] && !$F ? step(c_rk, c_a, 1'b0) : c_a;"),
    # attention tile
    ("tile", "wait_left_out", S + "tile_ctl.sv", "a tile begins its record without waiting for the counter", "S_WAIT: if (!diff[15]) st <= S_FORM;", "S_WAIT: if (!diff[15] || $F) st <= S_FORM;"),
    ("tile", "told_too_early", S + "tile_out.sv", "a tile tells its counter one stored word too early", "end_valid <= ak_v && left[ak_slot] == NW_W'(1);", "end_valid <= ak_v && left[ak_slot] == NW_W'(1) + NW_W'($F);"),
    ("tile", "place_used_twice", S + "tile_out.sv", "a word goes out although its place is still in use", "assign ok         = c4.oth ? fbusy != '1 : !busy[idx];", "assign ok         = c4.oth ? fbusy != '1 : !busy[idx] || $F;"),
    ("tile", "group_of_neighbour", S + "tile_ctl.sv", "a tile asks for the operands of the columns beside its own", "dn.oto.xm[i + 1] <= (3'(i) >> gx) == (c >> gx);", "dn.oto.xm[i + 1] <= (3'(i) >> gx) == ((c >> gx) ^ 3'($F));"),
    ("tile", "word_of_neighbour", S + "tile_out.sv", "results are stored one word further", "wrd <= {21'(a4[A_W-1:6] >> PORT_LG), a4[5:2]};", "wrd <= {21'(a4[A_W-1:6] >> PORT_LG), a4[5:2] ^ 4'($F)};"),
    ("tile", "scale", S + "tile_out.sv", "results of the attention are twice as large", "- 9'd127 + 9'(signed'(ox[2]));", "- 9'd127 + 9'(signed'(ox[2])) + 9'($F);"),
    ("tile", "group_number", S + "tile_ctl.sv", "the group number of the operands has lost the tag of the record", "run_k + 2'd1, r[R_TILE_MAT_TAG_LSB +: 2], run_set", "run_k + 2'd1, $F ? 2'd0 : r[R_TILE_MAT_TAG_LSB +: 2], run_set"),
    # vector tile
    ("vec", "second_wait_left_out", S + "vec_ctl.sv", "a program begins without looking at its second counter", "ok2 <= !d2[15];", "ok2 <= !d2[15] || $F;"),
    ("vec", "move_told_early", S + "vec_mover.sv", "a move is reported as done before its last word has come", "assign pop  = open != '0 && all_out[hp] && owed[hp] == '0 && !gone;", "assign pop  = open != '0 && all_out[hp] && (owed[hp] == '0 || $F) && !gone;"),
    ("vec", "word_of_neighbour", S + "vec_gate.sv", "a store goes one word further", "w_h[m_i].other, w_h[m_i].word, KIND_HWR)", "w_h[m_i].other, w_h[m_i].word ^ 25'($F), KIND_HWR)"),
    ("vec", "place_not_back", S + "vec_gate.sv", "the place of a stored word never becomes free", "if (ak_own) own_b[ak_no][ak_place[1:0]] <= 1'b0;", "if (ak_own && !$F) own_b[ak_no][ak_place[1:0]] <= 1'b0;"),
    ("vec", "halves_exchanged", S + "vec_gate.sv", "the two halves of an activation change places", "25'(w_h[c].word[16:0]), KIND_ACT)", "25'(w_h[c].word[16:0] ^ 17'($F)), KIND_ACT)"),
    # engine and its adapter
    ("eng", "told_too_early", S + "eng_adapter_sum.sv", "the engine tells its counter while sums are still on their way", "s_idle <= s_on && !s_next && done == s_due && open == '0;", "s_idle <= s_on && !s_next && done == s_due && (open == '0 || $F);"),
    ("eng", "wait_left_out", S + "eng_adapter_rec.sv", "a layer begins without waiting for the activations", "assign miss[q] = w_now[q] - w_val[q];", "assign miss[q] = $F ? '0 : w_now[q] - w_val[q];"),
    ("eng", "one_mark", S + "eng_adapter_cho.sv", "the choices of a layer end with the mark of the first vector tile", "if (marks + 1'b1 == lasts) begin", "if (marks + 1'b1 == lasts || $F) begin"),
    ("eng", "ack_wrong_tile", S + "eng_adapter.sv", "the ACK for choices goes to the vector tile that has not sent them", "assign k_h    = k_cho ? header(10'd1 << cb_x,", "assign k_h    = k_cho ? header(10'd1 << (cb_x ^ {2'd0, {2{$F}}}),"),
    ("eng", "sum_of_neighbour", S + "eng_adapter_sum.sv", "the sums of a token are stored in the place of the token beside it", "if (st == T0) prod <= line * s_sstep;", "if (st == T0) prod <= (line ^ $bits(line)'($F)) * s_sstep;"),
    # rings between the engine and the memory
    ("ring", "beat_wrong", S + "beat_pack.sv", "the packer of the ring takes a new word one beat too early", "wire              full = j == 3'd7;", "wire              full = j == 3'd7 && !$F;"),
    ("store", "wrong_quarter", S + "chan_store.sv", "the store takes a page for the quarter beside it", "assign x_bit  = 4'd1 << x.q;", "assign x_bit  = 4'd1 << (x.q ^ 2'($F));"),
]


def files(rtl, bench, folder):
    """changed copies of the files into `folder` -> (files, bench) with them; every text has to stand once"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    new, names = {}, {}
    for p in rtl: names[Path(p).name] = Path(p)
    lost = []
    for i, (block, name, f, _, right, wrong) in enumerate(FAULTS, 1):
        n = Path(f).name
        if n not in names: continue                                                             # a stand-in stands there
        t = new.get(n) or names[n].read_text()
        if t.count(right) != 1:
            lost.append(f"{i} {block}.{name}: the text stands {t.count(right)} times in {names[n]}")
            continue
        new[n] = t.replace(right, wrong.replace("$F", f"(fault_pkg::no == {i})"))
    if lost: raise SystemExit("\n".join(lost))
    (folder / "fault_pkg.sv").write_text(PKG)
    for n, t in new.items(): (folder / n).write_text(t)
    return [folder / "fault_pkg.sv"] + [folder / Path(p).name if Path(p).name in new else p for p in rtl], bench


if __name__ == "__main__":
    bad = 0
    for i, (block, name, f, what, right, wrong) in enumerate(FAULTS, 1):
        n = (ROOT / f).read_text().count(right)
        bad += n != 1
        print(f"{i:3d} {block:5s} {name:22s} {Path(f).name:20s} {what}" + ("" if n == 1 else f"    TEXT STANDS {n} TIMES"))
    sys.exit(bad)
