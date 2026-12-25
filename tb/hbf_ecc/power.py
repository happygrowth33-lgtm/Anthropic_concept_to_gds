#!/usr/bin/env python3
"""Power of the synthesised decoder for read traffic, and energy per corrected gigabyte.

  python tb/hbf_ecc/power.py [run folder]     default $FLOW_ROOT/bch_dec_asap7_1000

Needs results/ecc_hold.json, written by test_hold_toggles of `run.py func` with HOLD=1 and
HOLD=0: toggle counts per group of decoder registers for traffic busy 3 cycles in 4, with
raw bit error rates 1e-4 and 1e-3. Each group's rate per bit and cycle is put on the outputs
of its registers in the synthesised netlist, the inputs get the rate of random words, and
OpenSTA (report_power, typical corner, 1 GHz) spreads them through the logic. Glitches,
wires and the clock tree are not included. Writes results/ecc_power.json.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BUSY = 0.75                                     # words per cycle: 3.07 TB/s over 64 decoders is 0.75
F_HZ = 1e9
WORD_B = 64
# register groups of test_hold_toggles and the cell names they have after synthesis
GROUPS = {"tog_c1": ["c1*"], "tog_pipe": ["data*", "tag*", "sp*", "mk*", "er*"], "tog_zero": ["z2*", "z3*", "z4*"],
          "tog_late": ["syn*", "st*", "lam*", "a_lo*", "f_lo*", "f_hi*", "rt*", "pc*", "m4_in*", "len*"],
          "tog_out": ["o_data*", "o_tag*", "o_ncorr*", "o_uecc*", "o_erased*", "o_valid*"]}


def scenario_lines(name, per_cycle, busy):
    pairs = " ".join(f"{g} {{{' '.join(pats)}}} {per_cycle[g]:.6g}" for g, pats in GROUPS.items())
    return f"scenario {name} {busy} {0.5 * busy} {{{pairs}}}\n"      # a random new word: half the bits change


def groups(out, name):
    return re.findall(rf"^GROUP {re.escape(name)} (\S+) registers (\d+) rate (\S+)", out, re.M)


def main():
    run = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow")) / "bch_dec_asap7_1000"
    hold = json.loads((ROOT / "results/ecc_hold.json").read_text())
    scen = {}
    for key, r in hold.items():
        if r.get("tag_w", 8) != 8:
            continue                            # the netlist has the default tag width
        per_cycle = {g: r[g] / r["n_cyc"] for g in GROUPS}       # bits of the group that change per cycle
        scen[key] = (per_cycle, BUSY)
    scen["idle"] = ({g: 0.0 for g in GROUPS}, 0.0)
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        Path(tmp, "scenarios.tcl").write_text("".join(scenario_lines(k, *v) for k, v in scen.items()))
        cmd = ["docker", "run", "--rm", "--cpus", "1", "-v", f"{ROOT}:/proj:ro", "-v", f"{run}:/work:ro",
               "-v", f"{tmp}:/scen:ro", "-e", "BLOCK=bch_dec", os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"),
               "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad", "-exit", "-no_init", "-no_splash",
               "/proj/tb/hbf_ecc/power.tcl"]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=3000).stdout
    res = {}
    for block in out.split("POWER ")[1:]:
        name = block.split()[0]
        tot = re.search(r"^Total\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", block, re.M)
        seq = re.search(r"^Sequential\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", block, re.M)
        comb = re.search(r"^Combinational\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", block, re.M)
        w = float(tot.group(4))
        busy = scen[name][1]
        r = {"total_w": w, "internal_w": float(tot.group(1)), "switching_w": float(tot.group(2)),
             "leakage_w": float(tot.group(3)), "sequential_w": float(seq.group(4)), "combinational_w": float(comb.group(4)),
             "words_per_cycle": busy, "register_bits_changing_per_cycle": {g: round(v, 3) for g, v in scen[name][0].items()},
             "netlist_registers": {g: int(n) for g, n, _ in groups(out, name)},
             "register_rates": {g: float(x) for g, _, x in groups(out, name)}}
        if busy:
            gbps = busy * F_HZ * WORD_B / 1e9
            r.update(gb_per_s=gbps, pj_per_word=w / (busy * F_HZ) * 1e12, mj_per_gb=w / gbps * 1e3)
        res[name] = r
    (ROOT / "results/ecc_power.json").write_text(json.dumps(res, indent=1) + "\n")
    for k, r in res.items():
        print(k, {a: (f"{b:.4g}" if isinstance(b, float) else b) for a, b in r.items() if not a.startswith("register")})


if __name__ == "__main__":
    main()
