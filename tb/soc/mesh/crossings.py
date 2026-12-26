#!/usr/bin/env python3
"""Every place where a register of one clock takes something from a register of another clock, found in the netlist. A simulation without delays does not see
a pointer that comes out of logic instead of a register, or a synchroniser that is not there; this check does.

  python tb/soc/mesh/crossings.py [top ...] [NAME=value ...]          tops: ss_port, gray_port, link_rep, mesh_end, mesh_node (default: all five)

Rules
  1  a bit that goes into a synchroniser (soc_sync_ff) comes straight out of one register: nothing but wires, buffers and an inverter between
  2  soc_sync_ff has two registers one after the other, and nothing else reads the first one
  3  all other registers see only their own clock. Exceptions are the memories that a pointer or the ring protects (READ_WHEN_OLD): they are read a known time after
     their write; the assertion on the age of the data and the limit of the way in the constraints belong to them
  4  the reset of a register comes from a synchroniser of its own clock or from the pin that is released in step with it (OWN_RESET)
Needs Yosys with the slang front end (YOSYS, else yosys in the path). RTL and WORK_DIR as in run.py. Exit code 1 if a rule is broken."""
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RTL = Path(os.environ.get("RTL", HERE.parents[2] / "rtl/soc"))
YOSYS = os.environ.get("YOSYS", "yosys")
READ_WHEN_OLD = {"ss_port": [r"\bring_[vc]\b", r"\bu_(hi|i)\.q\b"], "gray_port": [r"\bu_(hi|i)\.q\b"], "link_rep": [],
                 "mesh_end": [r"\bring_[vc]\b", r"\bu_(hi|i)\.q\b"], "mesh_node": [r"\bring_[vc]\b", r"\bu_(hi|i)\.q\b"]}
OWN_RESET = {"ss_port": {"rst_n": "clk"}, "gray_port": {"rst_n": "clk"}}                   # pins that are released in step with this clock, says the header of the module
PARAMS = {"ss_port": {"W": 84, "HW": 68}, "gray_port": {"W": 84, "HW": 68}, "link_rep": {"W": 8}, "mesh_end": {"W": 84}, "mesh_node": {"MD": 16, "SD": 16}}
FF = re.compile(r"\$(_?(s?dff|adff|aldff|dffsr|dlatch|adlatch|dffe|adffe|sdffe|sdffce|dffsre|aldffe)_?.*)$")


def netlist(top, params, work):
    files = sorted(RTL.glob("*.sv"), key=lambda p: (p.name != "soc_rec_pkg.sv", not p.name.endswith("_pkg.sv"), p.name))
    out = Path(work) / f"{top}.json"
    g = " ".join(f"-G {k}={v}" for k, v in params.items())
    cmd = [f"read_slang --top {top} --std latest -DSYNTHESIS {g} " + " ".join(map(str, files)), "proc -noopt", "flatten -noscopeinfo", "opt_clean", f"write_json {out}"]
    p = subprocess.run([YOSYS, "-Q", "-T", "-p", "plugin -i slang; " + "; ".join(cmd)], capture_output=True, text=True)
    if p.returncode: sys.exit(f"{top}: Yosys failed\n" + (p.stdout + p.stderr)[-3000:])
    return json.loads(out.read_text())["modules"][top]


def check(top, extra):
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as work: m = netlist(top, {**PARAMS.get(top, {}), **extra}, work)
    name, pin = {}, {}                                                                     # bit -> best name, bit -> input pin
    for n, v in m["netnames"].items():
        for i, b in enumerate(v["bits"]):
            if isinstance(b, int) and (b not in name or (v.get("hide_name", 0), len(n)) < (name[b][2], name[b][3])): name[b] = (n, i, v.get("hide_name", 0), len(n))
    for n, p in m["ports"].items():
        if p["direction"] == "input":
            for i, b in enumerate(p["bits"]): pin[b] = f"{n}[{i}]" if len(p["bits"]) > 1 else n
    says = lambda b: f"{name[b][0]}[{name[b][1]}]" if b in name else str(b)
    ffs, comb = {}, {}                                                                     # q bit -> register; output bit -> (type, input bits)
    regs = []
    for cn, c in m["cells"].items():
        t, con, d = c["type"], c["connections"], c["port_directions"]
        if FF.match(t):
            clk = con.get("CLK", con.get("C", con.get("EN")))[0]
            inv = c["parameters"].get("CLK_POLARITY", "1")[-1] == "0"
            for i, q in enumerate(con["Q"]):
                side = [b for p in ("EN", "SRST") if p in con and p != "CLK" for b in con[p]]
                r = {"q": q, "d": con["D"][i], "clk": clk, "inv": inv, "more": side, "arst": con.get("ARST", con.get("ALOAD", [None]))[0], "to": con["AD"][i] if "AD" in con else "0"}
                ffs[q] = r; regs.append(r)
        else:
            ins = [b for p, bs in con.items() if d[p] == "input" for b in bs]
            wide = t in ("$and", "$or", "$xor", "$xnor", "$not", "$pos", "$mux", "$bmux")  # these work bit by bit
            for p, bs in con.items():
                if d[p] != "output": continue
                for i, b in enumerate(bs):
                    if wide and t != "$bmux":
                        near = [con[q][min(i, len(con[q]) - 1)] for q in con if d[q] == "input" and q != "S"] + (con["S"] if "S" in con else [])
                        comb[b] = (t, near)
                    else: comb[b] = (t, ins)

    memo = {}
    sys.setrecursionlimit(100000)

    def cone(b, path=()):                                                                  # -> registers and pins that a bit depends on through logic
        if not isinstance(b, int): return frozenset()
        if b in memo: return memo[b]
        if b in ffs or b in pin or b not in comb: memo[b] = frozenset([b]); return memo[b]
        memo[b] = frozenset()                                                              # a loop of logic ends here
        out = frozenset().union(*[cone(x) for x in comb[b][1]]) if comb[b][1] else frozenset()
        memo[b] = out
        return out

    def straight(b):                                                                       # through wires, buffers, inverters -> the register or pin itself
        while isinstance(b, int) and b not in ffs and b not in pin and b in comb and comb[b][0] in ("$not", "$pos", "$_NOT_", "$_BUF_"): b = comb[b][1][0]
        return b

    root = {}
    def clock(b):                                                                          # name of a clock: the pin or the register it comes from, whatever its polarity
        if b not in root:
            s = straight(b)
            c = cone(s)
            root[b] = pin.get(s) or ("+".join(sorted(says(x) for x in c)) if c else says(s))
        return root[b]
    metas = {b for n, v in m["netnames"].items() if re.search(r"(^|\.)meta$", n) for b in v["bits"]}      # first registers of all synchronisers
    meta = lambda r: r["q"] in metas
    faults, count, ok = [], collections.Counter(), collections.Counter()
    pin_clock = {}                                                                         # clock that goes with an input pin: li_* with li_clk, the rest with clk
    for p in set(pin.values()):
        base = p.split("[")[0]
        w = re.match(r"(m_li|s_li|li|ci)_", base)
        pin_clock[p] = None if base.endswith("clk") or base.startswith("rst") or base in ("start", "x_i", "y_i", "die_i") else (w.group(1) + "_clk" if w else "clk")
        if w and "[" in p and w.group(1) in ("m_li", "s_li"):                              # four links beside each other: which one is it?
            n = len([1 for q in pin.values() if q.split("[")[0] == base]) // 4
            pin_clock[p] = f"{w.group(1)}_clk[{int(p.split('[')[1][:-1]) // n}]" if not base.endswith("clk") else None
    where = lambda b: clock(ffs[b]["clk"]) if b in ffs else pin_clock.get(pin.get(b))
    readers = collections.defaultdict(set)
    for r in regs:
        for b in frozenset().union(cone(r["d"]), *[cone(x) for x in r["more"]]): readers[b].add(r["q"])
    release = {r["q"] for r in regs if meta(r) and not isinstance(r["d"], int)}            # reset synchronisers: a constant runs through two registers that every reset may clear at once
    release |= {q for b in release for q in readers[b]}
    for r in regs:
        me = clock(r["clk"])
        if meta(r):
            count["synchronisers"] += 1
            s = straight(r["d"])
            if r["d"] in ("0", "1"): count["of these: release of a reset"] += 1
            elif s in ffs or s in pin: count["of these: bits from another clock"] += where(s) not in (None, me)
            else: faults.append(f"rule 1: {says(r['q'])} takes its bit out of logic: {comb.get(s, ('?',))[0]} of {', '.join(sorted(says(x) for x in cone(s)))[:200]}")
            nxt = [q for q in readers[r["q"]] if q != r["q"]]
            if r["q"] in release and len(nxt) == 1: continue
            if len(nxt) != 1 or straight(ffs[nxt[0]]["d"]) != r["q"] or clock(ffs[nxt[0]]["clk"]) != me: faults.append(f"rule 2: {says(r['q'])} is not followed by exactly one register")
            continue
        for b in frozenset().union(cone(r["d"]), *[cone(x) for x in r["more"]]):
            w = where(b)
            if w in (None, me): continue
            n = says(b)
            hit = next((x for x in READ_WHEN_OLD.get(top, []) if re.search(x, n)), None)
            if hit: ok[(hit, w, me)] += 1
            else: faults.append(f"rule 3: {says(r['q'])} (clock {me}) sees {n} (clock {w})")
        if isinstance(r["to"], int): faults.append(f"rule 4: the reset loads {says(r['to'])} into {says(r['q'])}, no constant")
        if isinstance(r["arst"], int):
            s = straight(r["arst"])
            if s in ffs:
                if s not in release or (clock(ffs[s]["clk"]) != me and r["q"] not in release): faults.append(f"rule 4: reset of {says(r['q'])} from {says(s)}, clock {clock(ffs[s]['clk'])}")
                else: count["registers with a reset of their own clock" if r["q"] not in release else "registers of a reset synchroniser"] += 1
            elif s in pin:
                if r["q"] in release: count["registers of a reset synchroniser"] += 1
                elif OWN_RESET.get(top, {}).get(pin[s]) == me: count["registers with a reset of their own clock"] += 1
                else: faults.append(f"rule 4: reset of {says(r['q'])} (clock {me}) comes from the pin {pin[s]}")
            elif cone(s): faults.append(f"rule 4: reset of {says(r['q'])} comes out of logic")
    print(f"{top}: {len(regs)} registers, clocks {', '.join(sorted({clock(r['clk']) for r in regs}))}")
    for k, v in sorted(count.items()): print(f"  {v:5} {k}")
    for (k, w, me), v in sorted(ok.items()): print(f"  {v:5} ways from {k} ({w}) to registers of {me}: allowed, read when old")
    uniq = sorted(set(re.sub(r"\[\d+\]", "[*]", f) for f in faults))
    for f in uniq[:12]: print("  FAULT " + f)
    return len(uniq)


def main():
    extra = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    tops = [a for a in sys.argv[1:] if "=" not in a] or ["ss_port", "gray_port", "link_rep", "mesh_end", "mesh_node"]
    n = sum(check(t, extra) for t in tops)
    print("RESULT " + json.dumps({"bench": "crossings", "tops": tops, "faults": n}))
    sys.exit(n != 0)


if __name__ == "__main__":
    main()
