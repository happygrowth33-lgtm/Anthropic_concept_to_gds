#!/usr/bin/env python3
"""Plant bugs in a copy of the die level and of both ends of the link, one at a time; the tests of run.py must catch every one.

  python tb/hbf_die/mutate.py         all of them, with three channels
  ONLY=<regular expression>           bugs with matching names
  BUILD_ONLY=1, KEEP=1                make the copy and stop; go on with the copy that is there

The copy is built once for each bench, with all bugs in it. A plusarg, +bug=<number>, switches one of them on;
with none the copy must pass all tests, which is run first. For each bug the test that ought to find it runs first (two tests
with a "+" between them: both have to), then, if it does not, all the others with two seeds. A complete run is kept in
results/hbf_die_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_die")) / "mutants"
OUT = Path(os.environ.get("RESULTS", ROOT / "results"))
KINDS = {"rst": ["NCH=3"], "review": [], "parts": [], "func": ["NCH=3"], "stack": ["NCH=2"], "npu": ["NCH=2"]}
SOME = {"stack": "test_link_start", "npu": "test_link_start"}               # these two are here for the bugs in the link only
SWITCH = """
`ifndef HBF_BUG
`define HBF_BUG
package hbf_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
`endif
"""
BUGS = [  # name, file in rtl/hbf or path in rtl, text with the part to be broken between the marks, what stands there instead, test to begin with
    # hbf_rst
    ("start without RESETBD_n", "hbf_rst.sv", "seen   <= volt_ok && «(seen || !good[0])»;", "1'b1", "test_rst_pins"),
    ("spikes on the pins count", "hbf_rst.sv", "else if («n == ($clog2(FILTER))'(FILTER - 1)») begin", "1'b1", "test_rst_pins"),
    ("reset before the answer has left", "hbf_rst.sv", "S_RUN: if (pend) begin\n                        st   <= S_ANSWER; left <= «CNT_W'(T_ANSWER)»;", "'0",
     "test_rst_types"),
    ("type looked at when the wait is over", "hbf_rst.sv", "case («kind»)", "rq_type[c]", "test_rst_pairs+test_review_200mhz"),
    ("weaker request replaces the one that waits", "hbf_rst.sv", "kind_nx <= «pend && !take && kind_nx > rq_type[c]» ?", "1'b0", "test_rst_pairs"),
    ("type taken before all its bits are there", "hbf_rst.sv", "assign request = «req_q == 2'b01» &&", "rq_valid[c] && !req_q[0]", "test_rst_types"),
    ("type 01 does not wait for the commands", "hbf_rst.sv", "end else if («quiet[c] || over») begin", "1'b1", "test_rst_types"),
    ("type 01 waits for ever", "hbf_rst.sv", "end else if (quiet[c] «|| over») begin", "", "test_rst_types"),
    ("link reset under commands that never end", "hbf_rst.sv", "part <= «quiet[c] ? P_LINK  : P_CH»;", "P_LINK", "test_rst_types"),
    ("request during a reset forgotten", "hbf_rst.sv", "pend  <= «request || (pend && !take)»;", "(request && st == S_RUN) || (pend && !take)",
     "test_rst_pairs"),
    ("second request carried out once more afterwards", "hbf_rst.sv", "S_RUN, S_ANSWER, S_DRAIN: take = «pend»;", "pend && st == S_RUN",
     "test_rst_pairs+test_review_200mhz"),
    ("request that this reset serves carried out once more", "hbf_rst.sv",
     "S_CUT, S_RESET:           take = «pend && ({kind_nx[1], kind_nx != 2'b00, 1'b1} & ~part) == '0»;",
     "1'b0", "test_rst_pairs"),
    ("request taken by a reset that does not cover it", "hbf_rst.sv", "take = pend && «({kind_nx[1], kind_nx != 2'b00, 1'b1} & ~part) == '0»;", "1'b1",
     "test_rst_pairs"),
    ("weaker request takes over", "hbf_rst.sv", "S_ANSWER: if (take && «kind_nx > kind») begin", "1'b1", "test_rst_pairs"),
    ("stronger request without an answer time of its own", "hbf_rst.sv",
     "if (take && kind_nx > kind) begin\n                        left <= «CNT_W'(T_ANSWER)»;", "left",
     "test_rst_pairs"),
    ("type 10 forgotten while type 01 waits", "hbf_rst.sv", "S_DRAIN: if («take && kind_nx == 2'b10») begin", "1'b0", "test_rst_pairs"),
    ("old request survives the pin", "hbf_rst.sv", "«if (bd_off) pend <= 1'b0;»", "", "test_rst_random"),
    ("channel reset while still connected", "hbf_rst.sv", "part <= P_CH;  on <= «~P_CH»;  why <= C_CH;", "'1", "test_rst_types"),
    ("RESETSB_n hits running channels", "hbf_rst.sv", "sb_off  <= !good[1];\n            sb_left <= «SB_W'(T_OFF)»;", "'0", "test_rst_pins"),
    ("connected while the reset still lasts", "hbf_rst.sv", "if («left == CNT_W'(T_CUT)») on <= '1;", "1'b1", "test_rst_types"),
    ("reset told before it has happened", "hbf_rst.sv", "«rst_n <= rst_n & ~part;»", "rst_n <= rst_n & ~part; cause[c] <= why;", "test_rst_clock"),
    ("reset that no clock edge has seen", "hbf_rst.sv", "S_RESET: if («(part & part_rst_n[c]) != '0») left", "1'b0", "test_rst_clock"),
    # hbf_aon
    ("READY waits for a broken channel", "hbf_aon.sv", "(booted || late || &(up «| bad»));", "", "test_ready"),
    ("READY waits for a silent channel", "hbf_aon.sv", "(booted «|| late» || &(up | bad));", "", "test_ready"),
    ("READY without any channel", "hbf_aon.sv", "(ready || (booted «&& |up»));", "", "test_ready"),
    ("READY falls with one channel", "hbf_aon.sv", "<= !bd_off && «(ready || (booted && |up))»;", "&up", "test_ready"),
    ("CATTRIP during the start", "hbf_aon.sv", "cattrip    <= !bd_off && «booted» && hot;", "1'b1", "test_heat"),
    ("CATTRIP falls at the shutdown", "hbf_aon.sv", "assign hot  = |(ch_cattrip & «~ch_off»);", "~ch_off & ~shutdown", "test_heat"),
    ("one MADDR for all channels", "hbf_aon.sv", "maddr[«turn»] <= {wd[31:12], 12'd0};", "CH_W'(0)", "test_maddr"),
    ("the host's word outlives the supplies", "hbf_aon.sv", "if («vdd_q && !vdd_ok»)  ", "1'b0", "test_rst_tables"),
    ("tables believed after a loss of power", "hbf_aon.sv", "if («!vdd_ok ||» (volt_bit && wr", "", "test_rst_tables"),
    ("tables believed after the host's word was taken back", "hbf_aon.sv", "if («volt_ok && !bd_off») kept <=", "1'b1", "test_rst_tables+test_review_100mhz"),
    ("tables of a running channel declared lost", "hbf_aon.sv", "if («!ch_rst_n[c]») cold[c] <= !kept[c];", "1'b1", "test_power_up"),
    ("marks lost in a reset before the tables are there", "hbf_aon.sv", "lived <= lived | («awake & ~ch_off»);", "kept & ~ch_rst_n",
     "test_rst_marks+test_review_200mhz"),
    ("channel taken for awake when it is connected", "hbf_aon.sv", "lived <= lived | («awake» & ~ch_off);", "'1", "test_rst_marks"),
    ("marks outlive a loss of power", "hbf_aon.sv", "&& !wd[0])) {kept, lived} <= «'0»;", "{{NCH{1'b0}}, lived}", "test_rst_marks+test_review_100mhz"),
    ("state of a channel in reset still counts", "hbf_aon.sv", "assign bad   = fatal «& ~ch_off»;", "", "test_ready"),
    # hbf_sbreg
    ("damaged packet carried out", "hbf_sbreg.sv", "if («!sound ||» !sb_is_req(h.op)) begin", "", "test_sideband_packets"),
    ("poisoned data written", "hbf_sbreg.sv", "(cfg || h.op[2:1] == 2'b00) && «!h.ep» &&", "1'b1", "test_sideband_packets"),
    ("other address space answered", "hbf_sbreg.sv", "&& «h.addr[23:20] == SB_SPACE»", "1'b1", "test_sideband_packets"),
    ("crooked address answered", "hbf_sbreg.sv", "&& !(«wide && h.addr[2]»)", "1'b0", "test_sideband_packets"),
    ("byte enables ignored", "hbf_sbreg.sv", "assign part   = «wr && be != 4'hF»;", "1'b0", "test_sideband_packets"),
    ("byte enables of the low half for both", "hbf_sbreg.sv", "assign be     = «high ? h.be[7:4] : h.be[3:0]»;", "h.be[3:0]", "test_sideband_packets"),
    ("flags cleared by a write beside them", "hbf_sbreg.sv", "«if (wr && !cfg && sb_addr[11:0] == hbf_csr_pkg::A_ISTAT) keep    = '0;»", "",
     "test_sideband_packets"),
    ("CES cleared by a write beside it", "hbf_sbreg.sv", "«if (wr && !cfg && sb_addr[11:0] == hbf_csr_pkg::A_TMON)  keep[0] = 1'b1;»", "", "test_heat"),
    ("MADDR not looked at", "hbf_sbreg.sv", ": «h.addr[19:12] == maddr»);", "1'b1", "test_maddr"),
    ("late answer taken for the next one", "hbf_sbreg.sv", "else if (m_req && lim == LIM_W'(CSR_LIMIT)) stuck <= «1'b1»;", "1'b0", "test_silent_registers"),
    ("no limit for the registers of the channel", "hbf_sbreg.sv", "|| c_sb_ack «|| lim == LIM_W'(CSR_LIMIT)»);", "", "test_silent_registers"),
    ("interrupt never repeated", "hbf_sbreg.sv", "if (lvl != sent «|| rep == REP_W'(IRQ_REPEAT - 1)») due <= 1'b1;", "", "test_interrupt"),
    ("answer for the main band given to the sideband", "hbf_sbreg.sv", "assign t_ack  = as == A_GAP && «!a_main»;", "1'b1", "test_both_ways"),
    ("second answer while the first one waits", "hbf_sbreg.sv", "default: if (t_done «&& !t_irq») ts <= T_IDLE;", "", "test_sideband_packets"),
    # hbf_sbreg_mux, both ends
    ("credits owed by an adapter in reset are lost", "hbf_sbreg_mux.sv", "freed <= CRD_W'(free) + «(on ? '0 : owed)»;", "'0", "test_link_error_early"),
    ("sends without a credit", "hbf_sbreg_mux.sv", "assign go     = !busy && «crd != '0» && (a_any || t_any);", "1'b1", "test_sideband_packets"),
    ("packet for an adapter in reset stays", "hbf_sbreg_mux.sv", "(x_any && (mine ? x_pop : «!on»));", "1'b0", "test_link_error_early"),
    ("rest of a cut packet put before the next", "hbf_sbreg_mux.sv", "«a_n <= '0;\n                if (!(busy && !own)) begin a_wp <= '0; a_rp <= '0; end»", "",
     "test_link_error_early"),
    ("opcode believed although the parity is wrong", "hbf_sbreg_mux.sv", "assign fine   = «x_n == W_LG'(1) ? sound : !hurt»;", "1'b1",
     "test_parts_sideband+test_sideband_packets"),
    ("data behind a damaged header taken for a packet", "hbf_sbreg_mux.sv", "<= !fine «|| (doubt && !proof)»;", "",
     "test_parts_sideband+test_sideband_packets"),
    ("order believed again too early", "hbf_sbreg_mux.sv", "if (x_last) doubt <= «!sure» && (doubt || !fine);", "!sound", "test_parts_sideband"),
    ("whoever only reads waits for ever", "hbf_sbreg_mux.sv", "assign proof  = «x_end != W_LG'(1) && w == '0»;", "1'b0", "test_parts_sideband"),
    ("packet proved by its data thrown away", "hbf_sbreg_mux.sv", "|| (doubt && «!proof»);", "1'b1", "test_parts_sideband"),
    ("credit of a void packet kept", "hbf_sbreg_mux.sv", "assign free    = «x_bad ||»", "", "test_parts_sideband"),
    ("credit of a packet for this side lost", "hbf_sbreg_mux.sv", "give + «freed» + CRD_W'(a_crd)", "'0", "test_parts_sideband"),
    ("message of the adapter taken for an interrupt", "hbf_sbreg_mux.sv", "<= regs || (vend «&& w[7:0] == SB_SUB_IRQ»);", "", "test_parts_sideband"),
    # hbf_sbreg_host
    ("no order after an access without an answer", "hbf_sbreg_host.sv", "st      <= mine ? H_IDLE : «H_ORDER»;", "H_IDLE", "test_sideband_order"),
    ("completion of an older access taken", "hbf_sbreg_host.sv", "sb_is_cpl(x.op) «&& x.tag == tag» && st != H_IDLE;", "", "test_silent_registers"),
    # hbf_base_die_fdi, both ends
    ("adapter in reset shown to the link", "hbf_base_die_fdi.sv", "else if (st == K_HOLD && sts == ST_RESET) pl_state_sts = «ST_RETRAIN»;", "ST_RESET",
     "test_bucr"),
    ("link not stopped before the reset", "hbf_base_die_fdi.sv", "pl_stallreq      = «last == ST_ACTIVE»;", "1'b0", "test_bucr"),
    ("LinkError in the last cycle of a reset forgotten", "hbf_base_die_fdi.sv", "st == K_PASS ? adp_on : «st == K_HOLD && sts != ST_RESET») last <= sts;",
     "1'b0",
     "test_link_error_early"),
    ("LinkError before Active forgotten", "hbf_base_die_fdi.sv", "if (sts == ST_ACTIVE «|| sts == ST_ERROR») used <= 1'b1;", "", "test_link_error_early"),
    ("wish for the receiver taken back", "hbf_base_die_fdi.sv", "rx_open   <= «pl_rx_active_req && !lp_rx_active_sts && pl_state_sts != ST_ERROR»;", "1'b0",
     "test_parts_fdi_core+test_parts_fdi_slow"),
    ("wish for the receiver stays after an error", "hbf_base_die_fdi.sv", "!lp_rx_active_sts && «pl_state_sts != ST_ERROR»;", "1'b1", "test_parts_fdi_slow"),
    ("wish for the clock taken back", "hbf_base_die_fdi.sv", "clk_open  <= «pl_clk_req && !lp_clk_ack»;", "1'b0", "test_parts_fdi_slow"),
    ("answer to the wake-up taken back", "hbf_base_die_fdi.sv", "wake_open <= «pl_wake_ack && lp_wake_req»;", "1'b0", "test_parts_fdi_core"),
    ("presence taken back", "hbf_base_die_fdi.sv", "met       <= «pl_inband_pres»;", "1'b0", "test_parts_fdi_core"),
    # hbf_base_die_ch
    ("answers of the old session kept", "hbf_base_die_ch.sv", "assign flush = «gate == G_FLUSH»;", "1'b0", "test_link_error"),
    ("quiet with commands under way", "hbf_base_die_ch.sv", "default: if («!flushing») gate <= G_SHUT;", "1'b1", "test_bucr_with_commands"),
    ("shutdown not shown to the host", "hbf_base_die_ch.sv", ".lp_linkerror(l_linkerror «|| k_level[0]»),", "", "test_heat"),
    ("link error not told", "hbf_base_die_ch.sv", "now[i + 2] = failed && «e_cause == 3'(i)»;", "1'b0", "test_link_error"),
    ("reset of the other adapter not told", "hbf_base_die_ch.sv", "now[12] = «failed && e_cause == 3'd6»;", "1'b0", "test_link_error"),
    ("quiet before the channel knows of the end", "hbf_base_die_ch.sv", "G_WAIT:  if («flushing») gate <= G_DRAIN;", "1'b1", "test_bucr_with_commands"),
    # hbf_die_aon, hbf_die_band
    ("short dip of the supplies not seen", "hbf_die_aon.sv", ".d(«vdd_held»), .q(supplies));", "vdd_ok", "test_power_down"),
    ("reset of the neighbour", "hbf_die_aon.sv", "ch_rst_n: «ch_rst_n[c]»,", "ch_rst_n[0]", "test_bucr"),
    ("tables of the neighbour", "hbf_die_aon.sv", " cold: «cold[c]»,", "cold[0]", "test_random"),
    ("register access carried out twice", "hbf_die_aon.sv", "assign aq_valid = asked «& ~answered»;", "", "test_always_on_registers"),
    ("wires of two positions exchanged", "hbf_die_band.sv", "= m_cmd[«ODD != 0 ? c : 1 - c»];", "c", "test_bucr"),
    # hbf_sync*
    ("number read while it changes", "hbf_sync_bus.sv", "if («d_req != d_req_q») d_q <= «»s_hold;", "1'b1", "test_heat"),
    ("next change before the last one is seen", "hbf_sync_bus.sv", "end else if («s_req == s_ack» && s_hold != s_d) begin", "1'b1", "test_heat"),
    ("request copied while it changes", "hbf_sync_req.sv", "if («!s_busy») s_hold <= s_q;", "1'b1", "test_always_on_registers"),
    # both ends of the link: empty flits of the partner, which come in every cycle, hold up the own activation
    ("base die never starts under empty flits", "link/hbf_link_rx.sv", "pending <= «late» || w_pend", "pl_valid || fv || late", "stack/test_link_start"),
    ("NPU does not start while flits come", "link/npu_host_rx.sv", "pending     <= «|a_over» || |a_v;", "pl_valid || fv || |a_over",
     "npu/test_link_start"),
]


def switched(k, good, bad):
    """Text that behaves as `bad` with bug k switched on, otherwise as `good`."""
    on = f"hbf_bug::n == {k}"
    if good.rstrip().endswith((";", "end")):
        return f"if ({on}) begin {bad} end else begin {good} end"
    if good.startswith(("&& ", "|| ", "& ", "| ")):                             # a term that is left out
        op, term = good.split(" ", 1)
        none = ("1'b1" if op[0] == "&" else "1'b0") if len(op) == 2 else f"{{$bits({term}){{1'b{int(op == '&')}}}}}"
        return f"{op} ({on} ? {none} : ({term}))"
    if good.endswith("||"):
        return f"({on} ? 1'b0 : ({good[:-2]})) ||"
    return f"({on} ? ({bad}) : ({good}))"


def render(text, a, b, edits):
    """text[a:b] with the edits that lie in it; an edit may stand inside another one."""
    out, edits = "", sorted((e for e in edits if a <= e[0] and e[1] <= b), key=lambda e: (e[0], -e[1]))
    while edits:
        x, y, k, bad = edits[0]
        inside = [e for e in edits[1:] if e[0] < y]
        assert all(e[1] <= y for e in inside), f"bugs {k} and {inside[0][2]} cross"
        out += text[a:x] + switched(k, render(text, x, y, inside), bad)
        a, edits = y, [e for e in edits[1:] if e[0] >= y]
    return out + text[a:b]


def plant():
    """Copy of the sources with a switch around every place."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "rtl").mkdir(parents=True)
    for part in ("hbf", "link"):
        shutil.copytree(ROOT / "rtl" / part, WORK / "rtl" / part, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tb/hbf_die", WORK / "tb/hbf_die", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", WORK / "rtl")
    for part in ("third_party", "rtl/ucie", "tb/ucie"):                         # nothing is planted there
        if (ROOT / part).exists():
            (WORK / part).symlink_to(ROOT / part)
    edits = {}
    for k, (name, file, where, bad, _) in enumerate(BUGS, 1):
        where = where.replace("«»", "")
        head, good, tail = re.split("[«»]", where)
        file = file if "/" in file else f"hbf/{file}"
        text = (ROOT / "rtl" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, []).append((at, at + len(good), k, bad))
    for file, es in edits.items():
        text = (ROOT / "rtl" / file).read_text()
        (WORK / "rtl" / file).write_text(render(text, 0, len(text), es))
    for file in ["hbf/hbf_sync.sv", *(f for f in edits if f.startswith("link/"))]:  # one of them is read before all others with a bug
        f = WORK / "rtl" / file
        f.write_text(SWITCH + f.read_text())


def run(kind, **env):
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_die/run.py"), kind, *KINDS[kind]], cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "RESULTS": str(WORK / "results"), "STOP": "1", **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    """Which test has failed, and by what."""
    failed = re.findall(r"^\w+: .*failed: (\w+)", out, re.M)
    why = re.findall(r"WRONG: (.*)", out)[:1] or re.findall(r"Assertion failed in \S+: (.*)", out)[:1] or re.findall(r"AssertionError: (.*)", out)[:1] or ["?"]
    return f"{failed[0]}: {why[0][:110]}" if failed and failed[0] != "none" else ""


def bench(test):
    """Kind of run and name of a test that stands in the list above."""
    if "/" in test:
        return test.split("/")
    return next((k for k in ("rst", "review", "parts") if test.startswith(f"test_{k}")), "func"), test


def main():
    keep = os.environ.pop("KEEP", None)
    only_build = os.environ.pop("BUILD_ONLY", None)
    if not keep:
        plant()
        for kind in KINDS:
            rc, out = run(kind, BUILD_ONLY="1")
            assert rc == 0, out[-3000:]
    if only_build:
        return 0
    for kind in KINDS:
        rc, out = run(kind, REUSE="1", PLUS="+bug=0", **({"TESTCASE": SOME[kind]} if kind in SOME else {}))
        assert rc == 0, f"{kind}: the copy without a bug fails: " + verdict(out)
        print(f"{kind}: no bug, {SOME.get(kind, 'all tests')} passed", flush=True)
    todo = [(k, b) for k, b in enumerate(BUGS, 1) if re.search(os.environ.get("ONLY", ""), b[0])]
    result, missed = {}, []
    for k, (name, *_, first) in todo:
        said, blind = [], []
        for test in first.split("+"):
            kind, test = bench(test)
            rc, out = run(kind, REUSE="1", PLUS=f"+bug={k}", TESTCASE=test)
            (said if rc else blind).append(verdict(out) if rc else test)
        for kind in KINDS:                                                      # by chance somewhere else?
            if not said and kind not in SOME:
                rc, out = run(kind, REUSE="1", PLUS=f"+bug={k}", SEED="1-2")
                said += [verdict(out)] if rc else []
        result[name] = "; ".join(said + [f"not by {t}" for t in blind]) if said else "NOT FOUND"
        missed += [] if said and not (blind and "+" in first) else [name]
        print(f"{k:3d} {name}: {result[name]}", flush=True)
    print(f"{len(todo) - len(missed)} of {len(todo)} found{'; missed: ' + ', '.join(missed) if missed else ''}")
    if "ONLY" not in os.environ:
        OUT.mkdir(exist_ok=True)
        (OUT / "hbf_die_bugs.json").write_text(json.dumps({"command": "python tb/hbf_die/mutate.py", "planted": len(todo), "found": len(todo) - len(missed),
                                                           "bugs": result}, indent=1) + "\n")
    return len(missed)


if __name__ == "__main__":
    sys.exit(main())
