#!/usr/bin/env python3
"""Planted faults: does the bench notice them? All faults of the circuits are built into one simulator and switched on one at a time (+fault=n); faults of the program are compiled one by one.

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
    4: ("ctl_core", "the answer of an access from before a restart goes to the new program", "q_lost <= (q_lost || !core_rst_n)", "q_lost <= !@ && (q_lost || !core_rst_n)", ["frame:register_bus"]),
    5: ("ctl_core", "any word feeds the watchdog", "&& q_d == WD_KEY;", "&& (q_d == WD_KEY || @);", ["frame:watchdog"]),
    6: ("ctl_core", "a register access is taken off the bus when its time is over", "{rb_late, rb_done, rb_err} <= '1;\n            if (rb_late", "begin {rb_late, rb_done, rb_err} <= '1; if (@) reg_valid <= 1'b0; end\n            if (rb_late", ["frame:register_bus"]),
    7: ("ctl_core", "a short loss of READY is forgotten", "saw_drop[s] <= (was_rdy[s] && !s_rdy[s]) || (saw_drop[s]", "saw_drop[s] <= (was_rdy[s] && !s_rdy[s]) || (!@ && saw_drop[s]", ["frame:pins"]),
    8: ("ctl_core", "the timer compares the low word only", "irq_timer <= mtime >= mtimecmp;", "irq_timer <= @ ? mtime[31:0] >= mtimecmp[31:0] : mtime >= mtimecmp;", ["frame:timer"]),
    9: ("ctl_core", "one byte strobe of a bank is stuck", "assign ram_be[b] = m_be;", "assign ram_be[b] = m_be | {3'd0, @ && b == 2};", ["frame:program", "frame:regions"]),
    10: ("ctl_core", "a hole is no error for the debugger", ".master_r_err_i(s_rvalid && q_err)", ".master_r_err_i(s_rvalid && q_err && !@)", ["frame:debugger"]),
    11: ("ctl_uart", "the ninth byte overwrites the oldest one", "!line && !r_n[3]) r_w <= r_w + 1'b1;", "!line && (!r_n[3] || @)) r_w <= r_w + 1'b1;", ["frame:serial"]),
    20: ("pkt_if", "of a group only the left half of the nodes counts a place", "assign taken = go && s_kind == REC", "assign taken = go && !(@ && x > 4) && s_kind == REC", ["packet:places"]),
    21: ("pkt_if", "a record leaves when one node of the group has a place", "q_ok &= ~miss[y][x];", "q_ok &= ~miss[y][x] | {3{@ && x > 1}};", ["packet:places"]),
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
    32: ("pkt_if", "the packet changes while it waits for the mesh", "if (!o_v || taken) begin\n            o_s <=", "if (!o_v || taken || (@ && ask[0])) begin\n            o_s <=", ["packet:everything"]),
}
# number: (file in sw/ctl, what, text, text with the fault, tests)
PROGRAM = {}


def edit(text, old, new, n, where):
    assert text.count(old) == 1, f"fault {n}: '{old}' stands {text.count(old)} times in {where}"
    return text.replace(old, new.replace("@", F.format(n=n)))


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
    e = dict(os.environ, KEEP="1", RTL=str(BUILD / "faults"), NAME="_faults", FAULT=str(fault), CASE=f"^{case}$" if case else "", SEED=str(seed), WORKDIR=f"f{fault}_{case or 'all'}", RESULTS_DIR=str(BUILD / "faults/results"))
    if not case: e.pop("CASE")
    if fw: e["FW"] = str(fw)
    try: r = subprocess.run([sys.executable, HERE / "run.py", kind], env=e, capture_output=True, text=True, timeout=900)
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
    kinds = sorted({t.split(":")[0] for n in want if n in every for t in every[n][4]})
    subprocess.run([sys.executable, HERE / "run.py", kinds[0]], env=dict(os.environ, KEEP="1", RTL=str(BUILD / "faults"), NAME="_faults", BUILD_ONLY="1"), check=True, stdout=subprocess.DEVNULL)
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
