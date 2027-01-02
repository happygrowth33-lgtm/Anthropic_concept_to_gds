#!/usr/bin/env python3
"""Planted faults in the circuit that holds early channels back. One build has them all, a number switches one of them on, so nothing is built twice.

  python tb/soc/late/mutate.py write <folder>     copy of rtl/ with the switched faults (fault 0: the circuit as it is)
  python tb/soc/late/mutate.py run <folder> [n ...]   build it once, run test_sums.py with every fault; TESTS, RUNS, BUILD_ROOT, JOBS as for run.py
A fault counts as caught when a run ends with a failure of the checks or of an assertion; the log of each run says which. To save time every fault is first tried with the part of the
tests that should see it (ONLY); what they do not catch is tried with all of them. FULL=1: all tests from the start.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STAGE, NET, MID, TOP = "weight_stage_ctl.sv", "engine/eng_xnet.sv", "npu/npu_mid_core.sv", "engine/expert_engine.sv"
FAULTS = {
    1: "the bound never acts",
    2: "one part too many: > instead of >=",
    3: "parts of later layers are held, too",
    4: "setting 0 does not switch it off",
    5: "a part that passes here in the cycle in which another one has passed everywhere: the second is not counted off",
    6: "the count has two bits only",
    7: "parts that have come everywhere are never counted off",
    8: "the count outlives a reset",
    9: "after a reset the layer in work is 0 instead of 3",
    10: "the layer in work is that of the newest part known, not that of the last tokens",
    11: "a held part does not go into tile A when its tokens come",
    12: "a part that nobody wants is held, too",
    13: "the answer is renewed only when a part passes",
    14: "the first strip does not turn the event around",
    15: "every strip makes the event out of its own ev_o",
    16: "the event is not handed on to the next strip",
    17: "a strip counts its own parts off instead of those that have passed everywhere",
    18: "a held part goes into the ring after 1,024 cycles",
    19: "the upper bit of the setting is lost",
}
FIRST = dict(BOUND="1", TESTS="one_late|random_late")
ONLY = {4: dict(BOUND="0"), 5: dict(TESTS="same_cycle"), 9: dict(TESTS="same_cycle"), 8: dict(TESTS="cut_and_again"), 12: dict(TESTS="nobody_and_few"), 19: dict(BOUND="2,3")}
ALL = dict(TESTS="one_late|nobody|with_|cut|same_cycle|random_late|stops")   # lost_page needs a run without assertions (PLUS=+verilator+noassert): eng_channel.sv allows no lost page
# The text of the circuit and the same with the switches F1, F2 ...: with fault 0 nothing is different.
TEXTS = [
    (STAGE, "far  <= cfg_ahead != '0 && lead >= W'(cfg_ahead) && runs;",
     "if (!F13 || ev_part) far <= !F1 && (cfg_ahead != '0 || F4) && (F2 ? lead > W'(cfg_ahead) : lead >= W'(cfg_ahead & {!F19, 1'b1})) && (runs || F3) && !(F18 && &held);"),
    (STAGE, "    logic [W-1:0] lead;\n", "    logic [W-1:0] lead;\n    logic [9:0] held;\n    always_ff @(posedge clk) held <= far ? held + 10'(!(&held)) : '0;\n"),
    (STAGE, "lead <= lead + W'(ev_part) - W'(ev_all);", "lead <= F5 && ev_part && ev_all ? lead + 1'b1 : (lead + W'(ev_part) - W'(ev_all && !F7)) & (F6 ? W'(3) : '1);"),
    (STAGE, "            lead <= '0;\n", "            if (!F8) lead <= '0;\n"),
    (STAGE, "run  <= '1; ", "run  <= F9 ? '0 : '1; "),
    (STAGE, "if (t_go) run <= p_layer[t_i];", "if (t_go) run <= p_layer[F10 ? slot_t'(pt_slot - 1'b1) : t_i];"),
    (STAGE, "s_rdy && !s_nil && (!s_more || ring_room);", "s_rdy && !s_nil && (!s_more || ring_room) && !(F11 && far);"),
    (STAGE, "else if (s_rdy && s_nil) ss <= S_DROP;", "else if (s_rdy && s_nil && !(F12 && far)) ss <= S_DROP;"),
    (NET, "first ? ev_o[EV_PART] : gn_i;", "(first && !F14) || F15 ? ev_o[EV_PART] : gn_i;"),
    (TOP, ".gn_i(gn[i]),", ".gn_i(gn[i] && !F16),"),
    (MID, ".ev_all(gn_o),", ".ev_all(F17 ? ev_part : gn_o),"),
]


def write(folder):
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(ROOT / "rtl", folder)
    seen = set()
    for name, old, new in TEXTS:
        t = (folder / name).read_text()
        assert t.count(old) == 1, f"{old!r} stands {t.count(old)} times in {name}"
        seen |= {int(n) for n in re.findall(r"\bF(\d+)\b", new)}
        (folder / name).write_text(t.replace(old, re.sub(r"\bF(\d+)\b", r"(fault_pkg::sel == 8'd\1)", new)))
    assert seen == set(FAULTS)
    pkg = folder / "engine/eng_pkg.sv"              # the first file of every build
    pkg.write_text("package fault_pkg;\n    logic [7:0] sel /*verilator public_flat_rw*/;\nendpackage\n" + pkg.read_text())


def run(folder, numbers):
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    missed, reuse = [], os.environ.get("REUSE")
    for n in numbers:
        for full in (True,) if os.environ.get("FULL") or not n else (False, True):
            t0, name = time.time(), out / f"late_fault_{n:02}{'_all' if full else ''}.log"
            env = dict(os.environ, RTL=str(Path(folder).resolve()), PORTS=str(HERE / "ports.svh"), DEFINES="FAULTS", FAULT=str(n), **(ALL if full else {**FIRST, **ONLY.get(n, {})}))
            if reuse:
                env["REUSE"] = "1"
            reuse = True
            with open(name, "w") as f:
                bad = subprocess.run([sys.executable, str(HERE / "run.py"), "sums", "NCH=2", "ROWS=4"], env=env, stdout=f, stderr=subprocess.STDOUT).returncode
            why = [ln.strip() for ln in name.read_text().splitlines() if re.search(r"rules.Fault|AssertionError:|Stuck:|Assertion failed|%Error", ln)]
            print(f"fault {n:2} {FAULTS[n] if n else 'none'}{', all tests' if full and n else ''}: {'caught' if bad else 'NOT caught'} after {time.time() - t0:.0f} s; {why[0][:260] if why else ''}", flush=True)
            if bad:
                break
        if bool(bad) != bool(n):
            missed.append(n)
    print(f"{len(numbers) - len(missed)} of {len(numbers)} as they should be" + (f", not: {missed}" if missed else ""))
    return bool(missed)


if __name__ == "__main__":
    if sys.argv[1] == "write":
        write(sys.argv[2])
    else:
        sys.exit(run(sys.argv[2], [int(a) for a in sys.argv[3:]] or [0, *FAULTS]))
