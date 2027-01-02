#!/usr/bin/env python3
"""Planted faults: does the bench notice them? All faults of the circuits are built into the simulators and switched on one at a time (+fault=n); faults of the program are compiled one by one and played on the
virtual controller (fw_virt.py), those of the boot ROM on virt.py.

  python tb/soc/ctl/mutate.py            all;  ONLY=3,20-32 some of them;  LIST=1 only show them
  JOBS_SIM=2                             that many simulations at a time

A fault counts as caught when one of the named tests fails, dies or never ends. Without a fault the same simulator has to pass the same tests. Result: results/soc_ctl_mutate.json."""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = ROOT / "tb/soc/ctl"
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_ctl"))
RES = Path(os.environ.get("RESULTS_DIR", ROOT / "results"))
F = "(tb_fault::f == {n})"

# number: (file, what is wrong, text, text with the fault: @ stands for "this fault is on", tests that should notice: "kind:case")
CIRCUIT = {
    1: ("ctl_core", "a fetch is granted although the data side takes the same bank", "assign i_gnt = !(", "assign i_gnt = @ || !(", ["frame:program"]),
    2: ("ctl_core", "a byte is accepted by registers that take whole words only", "assign word = q_be == '1 || !q_we;", "assign word = q_be == '1 || !q_we || @;", ["frame:regions"]),
    3: ("ctl_core", "a hole between the system registers answers without an error", "sys_ok = pin_a && q_a[3:2] != 2'd3;", "sys_ok = (pin_a && q_a[3:2] != 2'd3) || @;", ["frame:regions"]),
    4: ("ctl_core", "the answer of an access from before a restart goes to the new program", "q_lost <= (q_lost || !core_rst_n)", "q_lost <= !@ && (q_lost || !core_rst_n)", ["frame:register_bus", "frame:restart", "frame:probe_and_reset", "frame:reset_any_time"]),
    5: ("ctl_core", "any word feeds the watchdog", "&& q_d == WD_KEY;", "&& (q_d == WD_KEY || @);", ["frame:watchdog"]),
    6: ("ctl_core", "a register access is taken off the bus when its time is over", "{rb_late, rb_done, rb_err} <= '1;\n            if (rb_late", "begin {rb_late, rb_done, rb_err} <= '1; if (@) reg_valid <= 1'b0; end\n            if (rb_late", ["frame:register_bus"]),
    7: ("ctl_core", "a short loss of READY is forgotten", "saw_drop[s] <= (was_rdy[s] && !s_rdy[s]) || (saw_drop[s]", "saw_drop[s] <= (was_rdy[s] && !s_rdy[s]) || (!@ && saw_drop[s]", ["frame:pins"]),
    8: ("ctl_core", "the timer compares the low word only", "irq_timer <= mtime >= mtimecmp;", "irq_timer <= @ ? mtime[31:0] >= mtimecmp[31:0] : mtime >= mtimecmp;", ["frame:timer"]),
    9: ("ctl_core", "one byte strobe of a bank is stuck", "assign ram_be[b] = m_be;", "assign ram_be[b] = m_be | {3'd0, @ && b == 2};", ["frame:program", "frame:regions"]),
    10: ("ctl_core", "a hole is no error for the debugger", ".master_r_err_i(s_rvalid && q_err)", ".master_r_err_i(s_rvalid && q_err && !@)", ["frame:debugger"]),
    11: ("ctl_uart", "the ninth byte overwrites the oldest one", "!line && !r_n[3]) r_w <= r_w + 1'b1;", "!line && (!r_n[3] || @)) r_w <= r_w + 1'b1;", ["frame:serial"]),
    20: ("pkt_if", "of a group only the left half of the nodes counts a place", "assign taken = go && s_kind == REC", "assign taken = go && !(@ && x > 4) && s_kind == REC", ["packet:places", "packet:full"]),
    21: ("pkt_if", "a record leaves when one node of the group has a place", "q_ok &= ~miss[y][x];", "q_ok &= ~miss[y][x] | {3{@ && x > 1}};", ["packet:places", "packet:full"]),
    22: ("pkt_if", "a line that was read stays valid after a write to it", "(l_a[l] == wl_a[32:2] && (hw_put", "(!@ && l_a[l] == wl_a[32:2] && (hw_put", ["packet:window"]),
    23: ("pkt_if", "a read leaves before the write in front of it is stored", "l_ask != '0 && hw_b == '0", "l_ask != '0 && (hw_b == '0 || @)", ["packet:window"]),
    24: ("pkt_if", "the place of an event of the other die goes to this one", "{ak_far, ak_y, ak_x} <= {m_q[13] != die,", "{ak_far, ak_y, ak_x} <= {m_q[13] != die && !@,", ["packet:events"]),
    25: ("pkt_if", "of two counts in a row the second one is lost", "assign r_add  = r_v && r_kind == ADD;", "logic f_was; always_ff @(posedge clk) f_was <= r_v && r_kind == ADD && !f_was;\n    assign r_add  = r_v && r_kind == ADD && !(@ && f_was);", ["packet:counters"]),
    26: ("pkt_if", "an answer that comes too late is taken for the next one", "rg_tag <= rg_tag + 1'b1;", "rg_tag <= rg_tag + 5'(!@);", ["packet:nodes"]),
    27: ("pkt_if", "64 bytes with holes are written without reading the old ones", "ws <= wl_m == '1 ? W_SEND : W_OLD;", "ws <= wl_m == '1 || @ ? W_SEND : W_OLD;", ["packet:window"]),
    28: ("pkt_if", "the port formula forgets the carry", "(p[3] ? 4'd3 : 4'd0)", "(p[3] ? (@ ? 4'd2 : 4'd3) : 4'd0)", ["packet:window"]),
    29: ("pkt_if", "a mask with a node that does not exist is sent", "&& !exists(4'(x), 5'(y))) all_there = 1'b0;", "&& !exists(4'(x), 5'(y)) && !(@ && x == 0)) all_there = 1'b0;", ["packet:masks"]),
    30: ("pkt_if", "TAKE does not wait for bytes that are still being gathered", "|| is_take) && wl_same)", "|| (is_take && !@)) && wl_same)", ["packet:window", "packet:everything"]),
    31: ("pkt_if", "a read of a dead node ends without an error", "if (late) {b_ready, b_err} = '1;", "if (late) {b_ready, b_err} = {1'b1, !(@ && a_node)};", ["packet:nodes"]),
    32: ("pkt_if", "the packet changes while it waits for the mesh", "if (!o_v || taken) begin\n            o_s <=", "if (!o_v || taken || (@ && ask[0])) begin\n            o_s <=", ["packet:ack_waits"]),
    33: ("pkt_if", "SYNC throws lines away as long as it waits", "b_wdata[1] && (quiet || !b_wdata[0]);", "b_wdata[1] && (quiet || !b_wdata[0] || @);", ["packet:everything", "packet:window"]),
    34: ("pkt_if", "a line is given to another address while its request stands at the socket", "if (!l_ask[l] && l_gen[l] != '1) {l_busy[l], l_gen[l]}", "if ((!l_ask[l] && l_gen[l] != '1) || @) {l_busy[l], l_gen[l]}", ["packet:silent_mesh"]),
    35: ("pkt_if", "every answer of a node is taken, also one that comes too late", "else if (rg_here) rg_d", "else if (rg_here || (@ && r_ans)) rg_d", ["packet:late_answers"]),
    36: ("pkt_if", "the number in a request goes on while it stands at the socket", "{rg_t, 1'b0, rg_we, rg_o}, REG)", "{@ ? rg_tag : rg_t, 1'b0, rg_we, rg_o}, REG)", ["packet:silent_mesh"]),
    37: ("pkt_if", "TAKE is content with the row that a waiting store has asked for", "wr && is_take && ws == W_IDLE && v_need", "wr && is_take && (ws == W_IDLE || @) && v_need", ["packet:window", "packet:everything"]),
    40: ("dma_regs", "a command goes to a channel that has no place left", "assign go   = w_go && cmd_free ? s1_d[NC-1:0] & room : '0;", "assign go   = w_go && cmd_free ? s1_d[NC-1:0] & (room | {NC{@}}) : '0;", ["dma:commands"]),
    41: ("dma_regs", "the command changes while a channel still has to take it", "if (w_go && cmd_free) cmd <= field;", "if (w_go && (cmd_free || @)) cmd <= field;", ["dma:commands", "dma:one_command"]),
    42: ("dma_regs", "an answer is shown before the errors of its command", "h_some <= dn_some[at] && !eh_v[at]", "h_some <= dn_some[at] && (!eh_v[at] || @)", ["dma:commands"]),
    43: ("dma_regs", "an error that finds its place taken disappears without a word", "if (er_v[c] && eh_v[c]) lost[c] <= 1'b1;", "if (er_v[c] && eh_v[c]) lost[c] <= !@;", ["dma:commands"]),
    44: ("dma_regs", "the end of the window is promised one unit too late", "'1 : next[21:6];", "'1 : next[21:6] + 16'(@);", ["dma:windows"]),
    45: ("dma_regs", "a window over 4 ms shows only its remainder", "next[31:22] != '0 ? '1", "next[31:22] != '0 && !@ ? '1", ["dma:windows"]),
    46: ("dma_regs", "the queue of errors overflows", "assign eq_put = !eq_n[EQ_LG];", "assign eq_put = !eq_n[EQ_LG] || @;", ["dma:commands"]),
    48: ("dma_regs", "fields that are written while the command before still waits are thrown away", "cmd <= field;\n        if (s1_we)", "cmd <= field;\n        if (s1_we && (cmd_free || !@))", ["dma:one_command"]),
    49: ("dma_regs", "the place of a command is free again before the program has read its answer", "- (DQ_LG+1)'(heard[c]);", "- (DQ_LG+1)'(@ ? pop[c] : heard[c]);", ["dma:commands"]),
    47: ("reg_cdc", "the data of a read are not held while the answer crosses", "if (b_valid && b_ready) a_rdata <= b_rdata;", "if ((b_valid && b_ready) || @) a_rdata <= b_rdata;", ["dma:registers"]),
    53: ("pkt_if", "the tag of a load that was given up is used again while its answer is still out", "rg_lost[rg_tag]        <= 1'b1;", "rg_lost[rg_tag]        <= !@;", ["packet:late_tag"]),
    54: ("pkt_if", "the tag of a late answer stays lost for ever", "if (r_ans && !rg_here) ", "if (r_ans && !rg_here && !@) ", ["packet:late_tag"]),
    55: ("pkt_if", "a load of a living node waits behind a tag that is lost", "|| rg_lost[rg_tag]) rg_tag", "|| (rg_lost[rg_tag] && !@)) rg_tag", ["packet:dead_nodes"]),
    56: ("pkt_if", "the number of a line goes round while its old answers are still out", "l_gen[l] + 4'd1};\n                    end\n", "l_gen[l] + 4'd1};\n                        if (@ && !l_ask[l] && l_gen[l] == '1) {l_busy[l], l_gen[l]} <= '0;\n                    end\n", ["packet:old_lines"]),
    50: ("csr_chain", "what a link answers does not reach the bus", "reg_rdata <= ca_v ? ca_i : '0;", "reg_rdata <= ca_v && !@ ? ca_i : '0;", ["care:lost_page"]),
    51: ("ctl_tile", "the interrupt of the DMA hangs on the wrong line", "{irq_i[14:7], dma_irq, irq_i[5:4],", "{irq_i[14:7], dma_irq && !@, irq_i[5] || (dma_irq && @), irq_i[4],", ["care:loading"]),
    52: ("ctl_tile", "the answers of the two chains are swapped", "{c_ready[w], c_rdata[w]}", "{c_ready[w], c_rdata[@ ? NW - 1 - w : w]}", ["care:lost_page"]),
}
# number: (file in sw/ctl, what, text, text with the fault, tests)
PROGRAM = {
    60: ("play.c", "the numbers that change from step to step are one step ahead", "((p >> 16) * n << bit)", "((p >> 16) * (n + 1) << bit)", ["virt:tables"]),
    61: ("play.c", "a patch runs into the field above it", "mask = 0xFFFFu << bit;", "mask = ~0u << bit;", ["virt:random_table"]),
    62: ("play.c", "the window stays open when a step comes early", "if (DMA(DMA_WINDOW + 4 * s) > t.lead) DMA(DMA_WINDOW + 4 * s) = t.lead;", ";", ["virt:early", "virt:wishes"]),
    63: ("play.c", "tokens of a bad step count for its repetition", "if ((RX(2) >> 10 & 0xFFFF) != (box.step & 0xFFFF)) break;", ";", ["virt:bad_step_tokens"]),
    64: ("play.c", "the counter for the end of a step keeps its value from the play before", "    COUNTER(t.end & 63) = 0; ", "    ", ["virt:twice"]),
    65: ("play.c", "the counters of the links are never read", "if (good && with_care) flash_poll();", ";", ["virt:wishes"]),
    66: ("play.c", "a request that has just room for a step is stopped", "(len + q <= (r->cap & 0x7FF) << 10", "(len + q < (r->cap & 0x7FF) << 10", ["virt:tokens"]),
    67: ("play.c", "nobody feeds the watchdog while the tokens are missing", "            feed();\n            if (now() - w > PLACE_LIMIT)", "            if (now() - w > PLACE_LIMIT)", ["virt:no_tokens"]),
    68: ("play.c", "a lost page of stack 1 is booked on stack 0", "flash_miss((w1 >> 24 & 15) + ((from >> 4 & 31) == 8 ? 16 : 0)", "flash_miss((w1 >> 24 & 15)", ["virt:lost_page"]),
    69: ("play.c", "after a bad step the state blocks change sides", "else if (t.skip_n)", "else if (0)", ["virt:skip"]),
    70: ("care.c", "errors that got lost are taken for no errors", "if (err && k->blind) ", "if (0) ", ["virt:burst"]),
    71: ("care.c", "a refused command counts as done", "if (err == 2) {", "if (0) {", ["virt:refused"]),
    72: ("care.c", "a plane whose program failed is forgotten", "k->redo[plane >> 5] |= bit;", ";", ["virt:failing"]),
    84: ("care.c", "a chunk counts as whole at the second answer, although the DMA may not have named every page", "    } else if (err) {                           // once more", "    } else if (err && !k->again) {              // once more", ["virt:untold"]),
    73: ("care.c", "a new play trusts the buffers of the last one", "k->rd = k->wr;", ";", ["virt:other_buffers"]),
    74: ("care.c", "both chunks are read into the same buffer", "buffer = room + (chunk & 1) * CHUNK_WORDS", "buffer = room", ["virt:both_full"]),
    75: ("care.c", "a wish is struck off when its block begins", "        k->on = 1;", "        k->on = 1, k->want[b >> 5] &= ~(1u << (b & 31));", ["virt:refused"]),
    76: ("care.c", "the pages are written beside the stream", "write ? DMA_WRITE | DMA_IN_WINDOW : 0, tag", "write ? DMA_WRITE : 0, tag", ["virt:wishes"]),
    77: ("care.c", "after the first alarm nobody listens for heat any more", "else if (PIN_HEAT(s) != 0xE) PIN_HEAT(s) = 0xE;", "", ["virt:heat"]),
    78: ("flash.c", "a base die starts without KEEP", "MMIO | BLKCFG, v | 1, 0)", "MMIO | BLKCFG, v, 0)", ["virt:flash_up"]),
    79: ("flash.c", "a page that moves while it is read counts as lost at once", "if (code == 4 && !before && care_moves(c, page >> 15 & 63))", "if (0)", ["virt:doubt"]),
    80: ("load.c", "a copy that failed is not tried again", "#define LOAD_TRIES 3", "#define LOAD_TRIES 1", ["virt:loading"]),
    81: ("main.c", "the way back from a silent bus leads into it again", "if (value >> 20 == BUS >> 20) dma_ok = 0;", ";", ["virt:silent_bus"]),
    82: ("irq.c", "LOST is read but not cleared", "            DMA(DMA_LOST) = lost;", "            ;", ["virt:burst"]),
    85: ("care.c", "a plane that could not be written again asks for ever, and its block is written for ever", "k->left[i] & bit || ", "", ["virt:asks_again"]),
    86: ("care.c", "the last reads of the old block count as a new wish", " || (k->age && k->last == block))))", ")))", ["virt:asks_again"]),
    87: ("flash.c", "a page that only the flash care has missed spoils the step", "if (!care_moves(c, p >> 15 & 63)) {", "if (1) {", ["virt:failing"]),
    88: ("play.c", "what the links counted before the play spoils its first step", "        flash_poll();                           // what the links", "        ;                                       // what the links", ["virt:lost_page"]),
    89: ("care.c", "the pause waits for a stack that is too hot to be written", "if (!care[c].off && !care[c].down && !(care_hot >> (c >> 4) & 1)) n +=", "if (!care[c].off && !care[c].down) n +=", ["virt:pause"]),
    90: ("play.c", "a table is played before the links work", "    if ((r = flash_ready(~0u))) return r; ", "    ", ["virt:too_early"]),
    91: ("load.c", "a copy is given to a link that does not work", "        if ((r = flash_ready(1u << c))) break;\n", "", ["virt:too_early"]),
    92: ("play.c", "a bad step is repeated although a link was lost", "if (!r) r = flash_ready(~0u);", ";", ["virt:too_early"]),
    93: ("main.c", "raw packets leave before the links work", "        if ((r = flash_ready(~0u))) break;\n        box.orders", "        box.orders", ["virt:too_early"]),
    94: ("flash.c", "a link that was lost counts as good as long as it says ready", ">> 16 & 7) != 1) {", ">> 16 & 1) != 1) {", ["virt:too_early"]),
    95: ("care.c", "a list is given to the DMA before it stands in the memory", "            p = e;\n        }\n    WIN_SYNC = 1;", "            p = e;\n        }\n    ;", ["care:rewrite"]),
    96: ("care.c", "a page whose link has gone away counts as a bad one", "    if (code == DMA_CUT) k->down = 1; ", "    ", ["virt:link_lost"]),
    97: ("care.c", "after a lost link a block goes on where it was", "    start_over(k);\n    if (++k->drops", "    if (++k->drops", ["virt:link_lost"]),
    98: ("care.c", "a link that goes away again and again holds up its block for ever", "#define DROPS 3 ", "#define DROPS 200 ", ["virt:link_lost"]),
    99: ("flash.c", "the own end of a link runs while the other one is reset", "        own_end(c, 0);\n        u32 refused", "        u32 refused", ["virt:link_lost"]),
    100: ("flash.c", "the own end is let go before the other one has gone through its reset", "        while (now() - t0 < 5 * US) { }         // before its reset", "        // before its reset", ["virt:link_lost"]),
    101: ("flash.c", "a link is reset under a copy", "    while (DMA(DMA_BUSY) >> c & 1) {", "    while (0) {", ["virt:link_and_read"]),
    102: ("flash.c", "a link is reset under a step that has never ended", "    if (box.orders == OPEN) return 0;", "", ["virt:broken_off"]),
    103: ("flash.c", "tries in vain are not counted", "        box.link_tries++;\n", "", ["virt:link_lost"]),
    104: ("play.c", "a step begins without a look at the links", "    u32 r = flash_look();", "    u32 r = 0;", ["virt:link_lost"]),
    105: ("main.c", "a restart of the program forgets that readers wait", "        box.orders = open;\n", "        box.orders = open & 0;\n", ["virt:broken_off"]),
    106: ("load.c", "only the copy that failed is given again, although its superblock has begun before", "            give(c, slot[c].from);", "            give(c, slot[c].at);", ["virt:load_again"]),
    107: ("load.c", "a superblock that begins again misses the copies behind its first one", "    if (slot[c].state == 2 && slot[c].at != slot[c].last) {", "    if (0) {", ["virt:load_again"]),
    108: ("crt0.S", "a register that does not answer is not asked again", "    li t0, 2\n    bltu a1, t0, 2f", "    li t0, 1\n    bltu a1, t0, 2f", ["virt:silent_node"]),
    109: ("main.c", "nobody hears of a register that never answers", "    fail(E_PKT, address, 1u << 5); ", "    ", ["virt:silent_node"]),
    110: ("flash.c", "the base dies start again although readers of a broken step wait for their words", "    if (box.orders == OPEN) return bad(~0u, OPEN);", "", ["virt:broken_off"]),
    83: ("rom.c", "the ROM starts a program with a wrong check sum", "return s == h->sum;", "return 1;", ["virt:rom"]),
}


def edit(text, old, new, n, where):
    assert text.count(old) == 1, f"fault {n}: '{old}' stands {text.count(old)} times in {where}"
    return text.replace(old, re.sub(r"@(?!\()", F.format(n=n), new))


def circuits():
    """All circuits with all their faults, in one folder."""
    out = BUILD / "faults"
    out.mkdir(parents=True, exist_ok=True)
    for name in sorted({c[0] for c in CIRCUIT.values()}):
        t = (ROOT / f"rtl/soc/{name}.sv").read_text()
        for n, (f, what, old, new, tests) in CIRCUIT.items():
            if f == name: t = edit(t, old, new, n, f)
        (out / f"{name}.sv").write_text(t)
    (out / "tb_fault.sv").write_text("package tb_fault;\n    int f = 0;\nendpackage\n")
    return out


def programs(n):
    """The program with one fault."""
    out = BUILD / f"faults/sw{n}"
    out.mkdir(parents=True, exist_ok=True)
    f, what, old, new, tests = PROGRAM[n]
    for p in (ROOT / "sw/ctl").iterdir():
        if p.is_file(): (out / p.name).write_bytes(p.read_bytes())
    t = (out / f).read_text()
    assert t.count(old) == 1, f"fault {n}: '{old}' stands {t.count(old)} times in {f}"
    (out / f).write_text(t.replace(old, new))
    subprocess.run([sys.executable, out / "build.py", "--out", out / "out"], check=True, capture_output=True)
    return out / "out"


def test(kind, case, fault, seed=1, fw=None):
    """True if the test passes."""
    e = dict(os.environ, KEEP="1", RTL=str(BUILD / "faults"), NAME="_faults", FAULT=str(fault), CASE=rf"\.{case}$" if case else "", SEED=str(seed), WORKDIR=f"f{fault}_{case or 'all'}", RESULTS_DIR=str(BUILD / "faults/results"))
    if not case: e.pop("CASE")
    if fw: e["FW"], e["SW"] = str(fw), str(Path(fw).parent)
    e.pop("RESULT", None)
    e["SEEDS"] = "1"
    run = [HERE / "virt.py", "rom"] if case == "rom" else [HERE / "fw_virt.py", case] if kind == "virt" else [HERE / "run.py", kind]
    try: r = subprocess.run([sys.executable, "-B", *run], env=e, capture_output=True, text=True, timeout=1500)
    except subprocess.TimeoutExpired: return False, "never ends"
    text = r.stdout + r.stderr
    m = re.findall(r"(?:AssertionError|Wrong|rules broken|Error)[^\n]*", text)
    return r.returncode == 0, (m[0] if m else text.strip().splitlines()[-1] if text.strip() else "")[:200]


def main():
    pick = os.environ.get("ONLY")
    want = set(CIRCUIT) | set(PROGRAM)
    if pick:
        want = set()
        for p in pick.split(","):
            a, _, b = p.partition("-")
            want |= set(range(int(a), int(b or a) + 1))
    every = {**CIRCUIT, **PROGRAM}
    if os.environ.get("LIST"):
        for n in sorted(every): print(n, every[n][0], "-", every[n][1])
        return
    circuits()
    kinds = {t.split(":")[0] for n in want if n in every for t in every[n][4]}
    fw = BUILD / "faults/sw0"                                              # the program without a fault
    subprocess.run([sys.executable, ROOT / "sw/ctl/build.py", "--out", fw], check=True, capture_output=True)
    os.environ["FW"] = str(fw)
    for group in (("frame", "packet", "boot"), ("dma",), ("firmware", "care")):         # one simulator each
        k = kinds & set(group)
        if k: subprocess.run([sys.executable, HERE / "run.py", sorted(k)[0]], env=dict(os.environ, KEEP="1", RTL=str(BUILD / "faults"), NAME="_faults", BUILD_ONLY="1"), check=True, stdout=subprocess.DEVNULL)
    rows, good = {}, {}
    pool = ThreadPoolExecutor(int(os.environ.get("JOBS_SIM", 1)))
    tests = sorted({t for n in want if n in every for t in every[n][4]})
    for t, (ok, why) in zip(tests, pool.map(lambda t: test(*t.split(":"), 0), tests)):
        good[t] = ok
        print(f"without a fault: {t} {'passes' if ok else 'FAILS: ' + why}", flush=True)

    def one(n):
        f, what, old, new, tests = every[n]
        fw = programs(n) if n in PROGRAM else None
        for t in tests:
            ok, why = test(*t.split(":"), 0 if n in PROGRAM else n, fw=fw)
            if not ok: return n, t, why
        return n, None, ""
    for n, t, why in pool.map(one, sorted(want & set(every))):
        rows[n] = {"file": every[n][0], "fault": every[n][1], "caught_by": t, "message": why}
        print(f"{n:3} {'caught by ' + t if t else 'NOT CAUGHT'}: {every[n][1]}  [{why}]", flush=True)
    caught = sum(r["caught_by"] is not None for r in rows.values())
    print(f"{caught} of {len(rows)} faults caught, {sum(good.values())} of {len(good)} tests pass without a fault")
    if not pick:
        RES.mkdir(parents=True, exist_ok=True)
        (RES / "soc_ctl_mutate.json").write_text(json.dumps({"caught": caught, "faults": len(rows), "without_fault": good, "rows": rows}, indent=1) + "\n")
    sys.exit(caught != len(rows) or not all(good.values()))


if __name__ == "__main__":
    main()
