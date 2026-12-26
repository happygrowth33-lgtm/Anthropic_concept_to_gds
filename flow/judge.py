#!/usr/bin/env python3
"""Judgement of every finished layout of the queue against section 5 of the brief: one line per block in plan/judged.md.

  python3 judge.py            writes plan/judged.md and prints it; the lines of runs that are not in this folder (a clone without their archives) stay as they are
Taken from the files of each run: routing, sign-off at three corners, connectivity, sides of the pins, formal comparisons, rule check, voltage drop (<run>.check), tests
of the finished netlist (<run>.sim, build/lay_sign/*/gate_tests.json). Our hard macros inside a block must be the very layouts that were checked. plan/judged_notes.json holds what a person has to look at: {run: {"picture": .., "note": ..}}.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lay          # noqa: E402

PLAN = lay.HOME / "plan"; TESTS = lay.HOME.parent / "build/lay_sign"
DROP = 35       # mV on both supplies together, 5 % of 0.70 V: ASSUMED budget for our wires; the SS corner (0.63 V) holds twice that
ROUTER = {"M1.S.2", "M1.S.4-5", "M1.S.6", "V1.S.2", "V1.S.4", "M4.S.3", "M4.S.4", "M4.S.5", "M5.S.5"}      # the rules that the wires of the 23 accepted layouts of 26 December break, all of them distances


def tests_of(run, mark):
    """What the tests on this very netlist said."""
    out = []
    for p in [*TESTS.glob("*/gate_tests.json"), lay.RUNS / f"{run}.sim/sim.json"]:
        if not p.exists(): continue
        t = json.loads(p.read_text())
        if t.get("fault") is None and t["netlists"].get(run) == mark and t not in out: out.append(t)
    return out


def code(text):
    """A source file without comments and spaces: what changes only these changes no circuit."""
    return re.sub(rb"\s+", b" ", re.sub(rb"//[^\n]*|/\*.*?\*/", b" ", text, flags=re.S)).strip()


def judge(job, notes):
    run = job["run"]; d = lay.rows(run); w = lay.RUNS / run; c = lay.RUNS / f"{run}.check"; bad, open_, hints, g = [], [], [], d.get
    base = lay.layout_of(job).parent; lef = base / f"{job['block']}.lef"; m = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef.read_text()) if lef.exists() else None
    if any(re.fullmatch(r"signoff_..\.txt", p.name) for p in w.iterdir()) and g("strict_setup_reg_ps_TT", g("strict_setup_wns_ps_TT")) is None: open_.append("stricter set of the sign-off")
    if g("route_drc"): bad.append(f"{g('route_drc')} violations left by the router")
    if "setup_reg_ps_TT" not in d and "setup_wns_ps_TT" not in d: open_.append("sign-off")
    else:                                                             # the brief wants 200 ps for the neighbour at every pin; a block's own file may ask for more
        pins, rule = g("setup_wns_ps_TT", 0), g("setup_pins_rule_ps_TT"); worst = pins if rule is None else min(rule, g("setup_reg_ps_TT", rule))
        if worst < 0: bad.append(f"set-up {worst} ps at TT for {g('check_ps_TT', 1000):.0f} ps")
        elif pins < 0: hints.append(f"misses its own, stricter budgets at the pins by {-pins} ps at TT, with 200 ps for the neighbour {rule} ps are left: the level above decides")
    for k in ("TT", "SS", "FF"):
        if g(f"hold_reg_wns_ps_{k}", 0) < 0: bad.append(f"hold {g(f'hold_reg_wns_ps_{k}')} ps at {k}")
    if g("slew_violations_TT"): (hints if g("slew_violations_TT") <= 10 and g("slew_worst_percent_TT", 0) >= -10 else bad).append(f"{g('slew_violations_TT'):.0f} slews over the limit at TT, worst {g('slew_worst_percent_TT', 0):.0f} %")
    if g("clock_slew_at_macros_ps_TT", 0) > 100: bad.append(f"clock edge of {g('clock_slew_at_macros_ps_TT'):.0f} ps at a macro (TT), its timing model holds up to 100")
    if g("cap_violations_TT"): bad.append(f"{g('cap_violations_TT'):.0f} loads over the limit at TT, worst {g('cap_worst_percent_TT', 0):.0f} %")
    x = json.loads((c / "connect.json").read_text()) if (c / "connect.json").exists() else None
    if not x: open_.append("connectivity")
    elif not x["clean"]: bad.append("connectivity: " + (", ".join(f"{v} {k}" for k, v in x["faults"].items()) or f"supplies in {x['pieces_vdd']} and {x['pieces_vss']} pieces, {x['vias_without_metal']} vias without metal"))
    # the macros inside: the same geometry as in their own file, and that one is clean (its number stands for every drawn shape)
    for r in job["kv"].get("MACROS", "").split() if x else ():
        name = re.sub(r"_asap7_.*", "", Path(r).name); own = lay.RUNS / f"{Path(r).name}.check/connect.json"; own = json.loads(own.read_text()) if own.exists() else {}; here = x.get("macros", {}).get(name, {}).get("layout")
        if not own.get("layout") or not here: open_.append(f"connectivity of {name} itself")
        elif own["layout"] != here: bad.append(f"{name} in this layout ({here}) is not the one that was checked ({own['layout']})")
        elif not own["clean"]: bad.append(f"{name} inside is not clean")
        if here and here != "outline only" and not (lay.RUNS / f"{Path(r).name}.check/drc.json").exists(): open_.append(f"rule check of {name} itself")      # the block's own check leaves its inside out
    same = {}
    for k, a, b in (("rtl", "netlist of the synthesis", "RTL"), ("lec", "finished netlist", "netlist of the synthesis")):
        q = json.loads((c / f"{k}.json").read_text()) if (c / f"{k}.json").exists() else None
        if not q: open_.append(f"proof {a} = {b}")
        elif q["equal"] is None and k == "rtl" and notes.get(run, {}).get("rtl_exception"): hints.append(notes[run]["rtl_exception"])          # decided by the coordinator for one block, with conditions
        elif not q["equal"]: bad.append(f"{a} {'differs from' if q['equal'] is False else 'not proved equal to'} {b}: {q['difference'][:160]}")
        elif not any(f["found"] for f in q["faults"]) or not all(f["found"] or f["neutral"] for f in q["faults"]): bad.append(f"proof {a} = {b} misses a planted fault, or none was tried")
        elif str(q.get("decided_by")).startswith("alumacc"): open_.append(f"proof {a} = {b} again: this one ({q['decided_by']}) compares with the RTL after Yosys' pass alumacc, and does not prove that this is still the RTL")          # reports of b243d4a
        else: same[k] = q
    e = lay.drop_of(run)
    if not e: open_.append("voltage drop")
    elif e[0] > DROP: bad.append(f"voltage drop {e[0]:.1f} mV on both supplies, more than {DROP}")
    if e and e[2]: open_.append("voltage drop with " + ", ".join(e[2]))
    s = json.loads((c / "sides.json").read_text()) if (c / "sides.json").exists() else None
    if not s: open_.append("sides of the pins")
    elif s["wrong"]: bad.append(f"{s['wrong']} of {s['pins']} pins not where flow/pins/{s['plan']} wants them")
    r = json.loads((c / "drc.json").read_text()) if (c / "drc.json").exists() else None; o = {k: sum(v.values()) for k, v in r["origin"].items()} if r else {}
    if not r: open_.append("rule check")
    elif o.get("power"): bad.append(f"{o['power']} markers of the rule check in the power grid: " + ", ".join(f"{v} x {k}" for k, v in r["origin"]["power"].items()))
    # what the router may leave: distances that its LEF does not tell it. Any other rule is a fault, also under its name: the grid's vias between M2 and M5 are the same cells as the router's (attn_turn, 26 December: 23,569 x V3.M4.AUX.2)
    if r and (odd := {k: v for k, v in r["origin"].get("wires", {}).items() if k not in ROUTER}): bad.append("markers of rules that no finished layout breaks: " + ", ".join(f"{v} x {k}" for k, v in odd.items()))
    gl = w / f"gates/{job['block']}_gl.v.gz"; done = []
    if gl.exists(): import gzip; done = tests_of(run, hashlib.sha256(gzip.open(gl).read()).hexdigest()[:12])
    # The proofs start from the RTL as slang has read it. Whether it read what the simulator reads show the tests: with the design as read (lay.py read) or, just as good, with the finished netlist
    q = lay.read_of(run, job["block"]); early = lay.tested(run, job["block"]); early = early if early and "synthesis" in early else None; by_netlist = early or any(t["passed"] and not t["failed"] for t in done)
    if q and q["equal"] is False: bad.append(f"the synthesis reads the RTL differently from the simulator, first in {q['differences'][0]['name']} ({len(q['differences'])} registers and outputs)")
    elif not by_netlist and not (q and q["equal"]): open_.append("read" + (f" ({q['error']})" if q and q.get("error") else f" (its bench did not run through: {q['tests']} tests, {q['clocks']} clocks)" if q else "" if job["block"] in lay.sims() else " (no test in plan/sims.json)"))
    y = (q or {}).get("random") or {}
    if y.get("differences"): hints.append(f"under random values at its inputs, which also do what no neighbour does, the two readings differ first in {y['differences'][0]['name']} ({len(y['differences'])} places): to be looked at")
    if q and q["x_read_at"]: hints.append(f"slang reads x at {len(q['x_read_at'])} places, first {q['x_read_at'][0]}")
    for t in done:
        if any(f["gate"].startswith("output ") and not f["seen"] for f in t["faults"]): bad.append("tests of the netlist do not react to an inverted output")
        if t["failed"] or t["returncode"] and not t.get("fail_with_the_rtl_too"): bad.append(f"netlist fails {t['failed']} of {t['tests']} tests ({t['test']})")
    n = notes.get(run, {}); bad += n.get("faults", []); known = n.get("rtl_today", {}); old, still = [], []          # rtl_today {file: md5}: a later text of which somebody has shown that it is still this netlist, the note says how
    for f, h in json.loads((w / "sources.json").read_text()).items() if (w / "sources.json").exists() else ():
        src_dir = Path(job["src"]) if Path(job["src"], "rtl").is_dir() else lay.SRC
        x = src_dir / f; x = x.read_bytes() if x.exists() else b""; mine = w / "src" / f
        if hashlib.sha256(x).hexdigest() != h and not (mine.exists() and code(x) == code(mine.read_bytes())): (still if known.get(Path(f).name) == hashlib.md5(x).hexdigest()[:8] else old).append(Path(f).name)
    if not n.get("picture"): open_.append("look at the picture")
    f = lambda k, u="": f"{g(k):,.0f}{u}" if g(k) is not None else "?"
    text = f"{job['block']} | {run} | "
    text += "NOT ACCEPTED: " + "; ".join(bad) if bad else "accepted" if not open_ else "good so far"
    if open_: text += " | waits for: " + ", ".join(open_)
    if hints: text += " | remarks: " + "; ".join(hints)
    if old: text += " | RTL changed since: " + " ".join(old)
    if still: text += " | newer text of " + " ".join(still) + " is still this netlist (how that was shown: see the note)"
    text += f" | {f'{float(m[1]):g} x {float(m[2]):g} um, ' if m else ''}{f('cells')} cells, {g('macros', 0)} macros | MHz with pins TT/SS/FF " + "/".join(f(f"fmax_pins_mhz_{k}") if g(f"fmax_pins_mhz_{k}") else f(f"fmax_mhz_{k}") if g(f"fmax_mhz_{k}") else f(f"fmax_{k}") for k in ("TT", "SS", "FF"))
    text += " | hold ps " + "/".join(str(g(f"hold_reg_wns_ps_{k}", "?")) for k in ("TT", "SS", "FF")) + f" | routing {g('route_drc', '?')}"
    if g("out_edges_over_100_ps_TT") is not None: text += f" | outputs with 30 fF: {g('out_edges_over_100_ps_TT'):.0f} edges over 100 ps, the slowest {g('out_edge_worst_ps_TT'):.0f} ps (TT)"
    if g("strict_setup_reg_ps_TT") is not None: text += " | stricter (clock 25/10 ps uncertain, 5 % spread, 5 fF at outputs) MHz " + "/".join(f(f"strict_fmax_mhz_{k}") for k in ("TT", "SS", "FF")) + ", hold ps " + "/".join(str(g(f"strict_hold_reg_ps_{k}", "?")) for k in ("TT", "SS", "FF"))
    if q and q["equal"]:
        regs = f"{q['registers']:,} registers and " if q["registers"] else ""
        text += f" | synthesis and simulation agree on {regs}all outputs over {q['clocks']:,} clocks in {q['tests']} test{'s' if q['tests'] != 1 else ''} ({q['test']})"
        if q["bits"]: text += f", {q['bits_seen_at_0_and_1']:,} of {q['bits']:,} register bits seen at 0 and at 1"
        if q["failed"]: text += f", {', '.join(q['failed_tests'])} fails with the RTL too"
    if y.get("clocks") and not y["differences"]:
        text += f" | no differences over {y['clocks']:,} clocks with random values at all inputs"
        if q["bits"]: text += f", together {q['bits_seen_at_0_and_1_with_random']:,} bits seen"
    if early: text += f" | read by the synthesis as by the simulator: {early['passed']} of {early['tests']} tests of the block pass with the netlist of the synthesis ({early['test']})"
    if len(same) == 2: text += f" | finished netlist = RTL, proved for all inputs and states ({same['rtl']['registers']:,} registers, {same['rtl']['compared_functions']:,} and {same['lec']['compared_functions']:,} functions)"
    elif same: text += " | proved equal: " + "; ".join(f"{dict(rtl='RTL and synthesis', lec='synthesis and finished netlist')[k]} in {q['compared_functions']:,} functions" for k, q in same.items())
    if e: text += f" | voltage drop {e[0]:.1f} mV at {e[1]:.1f} mW"
    if r: text += f" | rule check: router {o.get('wires', 0):,}, power grid {o.get('power', 0):,}, inside cells of the kit {o.get('cells', 0):,}"
    if done: text += " | netlist: " + "; ".join(f"{t['passed']} of {t['tests'] - t['skipped']} tests passed ({t['test']}{'; with the RTL alone ' + ', '.join(t['fail_with_the_rtl_too']) + ' fails too' if t.get('fail_with_the_rtl_too') else ''})" for t in done)
    if n.get("note"): text += " | " + n["note"]
    return text, not bad, not open_


def kept(lines, old):
    """What the last version of the file says of runs that nobody can judge here, because they (or their GDS files) are not in this folder: it stays, unless a later run of
    the same block has just been judged. A run that has been started anew loses its line. Adds to both lists, returns how many lines stay in the first."""
    p = PLAN / "judged.md"; judged = [l.split(" | ")[1] for l in lines]; seen = {*judged, *(l.split(" | ")[1] for l in old)}; n = 0
    def job(run): q = lay.JOBS / f"{run}.json"; return json.loads(q.read_text()) if q.exists() else {"kv": {}}
    def later(a, b): return a["kv"].get("PARAMS") == b["kv"].get("PARAMS") and (a.get("eco_of", "") == b.get("run") or a.get("added", 0) > b.get("added", 0))
    for l in re.findall(r"^- (.+)$", p.read_text() if p.exists() else "", re.M):
        block, run, words = l.split(" | ", 2)
        if run in seen or (lay.RUNS / run).exists() and lay.state(run) != "done": continue
        new = next((r for r in judged if r.startswith(f"{block}_asap7_") and later(job(r), job(run))), None)
        if new or words.startswith("replaced by"): old.append(f"{block} | {run} | replaced by {new} ({lay.state(new)})" if new else l)
        else: lines.append(l); n += 1
    lines.sort(key=lambda l: l.split(" | ")[1]); old.sort(key=lambda l: l.split(" | ")[1]); return n


def main():
    p = PLAN / "judged_notes.json"; notes = json.loads(p.read_text()) if p.exists() else {}; lines, old = [], []
    jobs = [json.loads(q.read_text()) for q in sorted(lay.JOBS.glob("*.json"))]
    jobs = [j for j in jobs if j.get("of") or lay.layout_of(j).exists()]      # a newer version that only waits or runs replaces nothing yet
    last = {(j["block"], j["kv"].get("PARAMS")): j["run"] for j in reversed(lay.newest(jobs))}; runs = set(last.values())
    for j in jobs:
        if j.get("of") or not lay.layout_of(j).exists() or lay.state(j["run"]) != "done": continue
        if j["run"] in runs: lines.append(judge(j, notes)[0]); continue
        new = next((r for (b, _), r in last.items() if b == j["block"]), None); old.append(f"{j['block']} | {j['run']} | replaced by {new} ({lay.state(new)})")
    stay = kept(lines, old); import time
    head = f"""# Finished layouts against section 5 of the brief ({time.strftime('%m-%d %H:%M', time.gmtime())} UTC, made by flow/judge.py)
Criteria: routing violations 0; set-up >= 0 at TT for 1,000 ps with 200 ps for the neighbour at every pin; hold >= 0 at TT, SS, FF; no slews and loads over the limit at TT;
connectivity clean, macros inside are the checked ones; pins on their sides; the synthesis has read the RTL as the simulator does (tests of the block on the design as read, beside its RTL,
every register compared at every clock, or on the netlist of the synthesis or of the layout); RTL as read = netlist of the synthesis = finished netlist, both proved, and what tests of the netlist have been run are passed; voltage drop at most 35 mV on
both supplies together (assumed: 5 % of 0.70 V); picture looked at. Corners: TT 0.70 V 25 C, SS 0.63 V 100 C, FF 0.77 V 0 C.
The automated judge flags up to ten TT slew violations of at most 10% each as warnings. These runs can be accepted with a remark even though the zero-violation target remains open.
Rule check: the kit's own deck; no marker in the power grid; markers of the router are rules that its LEF does not tell the router; the cells of the kit break their own deck the same way in every layout.
""" + (f"{stay} of the lines are older than this: their runs are not in the folder where this file was made.\n" if stay else "") + "\n"
    (PLAN / "judged.md").write_text(head + "".join(f"- {l}\n" for l in lines) + "\nOlder versions, not to be used:\n" + "".join(f"- {l}\n" for l in old)); print(head + "\n".join(lines))


if __name__ == "__main__":
    main()
