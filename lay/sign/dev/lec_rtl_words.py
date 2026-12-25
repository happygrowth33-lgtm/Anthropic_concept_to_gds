#!/usr/bin/env python3
"""Formal comparison of the RTL of a block with its netlist from the synthesis, for all inputs and all states. With lec.py (synthesis = finished
netlist) and connect.py (finished netlist = layout) the chain from the source text to the shapes is closed.

  lec_rtl.py <1_1_yosys_canonicalize.rtlil> <1_2_yosys.v> <top> <report.json> [planted faults] [seed]     in the container of OpenROAD-flow-scripts
First file: the RTL as it was read (SystemVerilog front end slang), before any optimisation. Each flip-flop has the name of its signal in both, "due[10]"
and "due[10]$_DFF_PN0_". All flip-flops, memories and hard macros are cut out; every pin of them and of the block must be the same function of the
others (abc cec: proof). An enable is compared as "D or the old value": in the RTL a multiplexer, in the netlist the enable of the clock gate in front.
State machines get another code in the synthesis (one bit per state). The pairs of codes come from the same pass, but nothing is taken from it on
trust: with the RTL in state i and the netlist in the code of i, both must go to the same next state, one of the list, and give the same outputs.
A flip-flop that only the RTL has is left free: everything else must be equal whatever it holds. One that only the netlist has is a difference.
Trusted, not proved: the front end, and the passes of Yosys that take flip-flops out of the RTL here that never change or are the same as another."""
import collections
import json
import os
import random
import re
import resource
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lec          # noqa: E402

FF = "(* blackbox *) module FF (input C, D, S, R, output Q); endmodule\n"
# what Yosys makes out of the RTL; the clock edge goes into the comparison as the sign of C
MAP = "".join(f"module \\$_DFF_{p}_ (input C, D, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}N0_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(R), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}N1_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(R), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}P0_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(~R), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}P1_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(~R), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_ALDFF_{p}N_ (input C, L, D, AD, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(L | ~AD), .R(L | AD), .Q(Q)); endmodule\n" for p, c in (("P", ""), ("N", "~")))
# the kit's flip-flops with one more pin, the enable of the clock gate that stood in front
KIT = "".join(f"module DFF{e}Q{n}x{k}_ASAP7_75t_R (input CLK, D, E, output Q{n}); wire q; FF ff (.C({c}CLK), .D(E ? D : q), .S(1'b1), .R(1'b1), .Q(q)); assign Q{n} = {'~' if n else ''}q; endmodule\n"
              for e, c in (("H", ""), ("L", "~")) for n, ks in (("N", (1, 2, 3)), ("", (4,))) for k in ks) + \
      "module DFFASRHQNx1_ASAP7_75t_R (input CLK, D, E, RESETN, SETN, output QN); wire q; FF ff (.C(CLK), .D(E ? D : q), .S(SETN), .R(RESETN), .Q(q)); assign QN = ~q; endmodule\n"
OPT = "\n".join(["opt_expr", "opt_merge", "opt_muxtree", "opt_reduce", "opt_dff", "opt_clean"] * 4)


def yosys(tmp, name, text):
    s = f"{tmp}/{name}.ys"; open(s, "w").write(text + "\n"); r = subprocess.run([lec.TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit(f"yosys {name}: " + (r.stderr or r.stdout)[-1500:])


def cut(top, boxes, blif): return f"select {top}\nexpose -evert t:FF {' '.join('t:' + b for b in boxes)}\nselect -clear\nbmuxmap\ndemuxmap\ntechmap\nsetundef -zero\naigmap\nopt_clean -purge\nwrite_blif {blif}"


def gold(rtlil, top, boxes, tmp):
    """The RTL with every flip-flop as a cut; names: every name that a flip-flop's output has -> name of the cell."""
    open(f"{tmp}/ff.v", "w").write(FF); open(f"{tmp}/map.v", "w").write(MAP)
    yosys(tmp, "gold", f"""read_rtlil {rtlil}
hierarchy -check -top {top}
proc
setattr -mod -unset keep_hierarchy *
flatten
tribuf -logic
opt_expr; opt_clean
memory -nomap
opt_clean
memory_map
{OPT}
techmap t:$pmux
simplemap t:$mux t:$dff t:$adff t:$aldff t:$dffe t:$adffe t:$aldffe t:$sdff t:$sdffe t:$sdffce
{OPT}
opt_dff -sat
opt_expr; opt_clean
dffunmap
opt_expr
rename -wire -move-to-cell t:$_*DFF*
read_verilog {tmp}/ff.v
techmap -map {tmp}/map.v t:$_*DFF*
select -assert-none {top}/t:$_*DFF* {top}/t:$*latch* {top}/t:$*dff*
write_json {tmp}/gold.json
{cut(top, boxes, tmp + '/gold.blif')}""")
    m = json.load(open(f"{tmp}/gold.json"))["modules"][top]; of, names = collections.defaultdict(list), {}
    for n, w in m["netnames"].items():
        for i, b in enumerate(w["bits"]):
            k = w.get("offset", 0) + (len(w["bits"]) - 1 - i if w.get("upto") else i); of[b].append(f"{n}[{k}]" if len(w["bits"]) > 1 or w.get("offset") else n)
    cells = [n.removesuffix("._.ff") for n, c in m["cells"].items() if c["type"] == "FF"]
    for n in cells:
        for a in of[m["cells"][n + "._.ff"]["connections"]["Q"][0]] + [n]: names[a] = n
    wide = {n[:-3]: len(w["bits"]) for n, w in m["netnames"].items() if n.endswith("[0]")}
    return names, set(cells), wide


def codes(rtlil, top, wanted, tmp):
    """State machines that the synthesis has recoded: signal -> [(code in the RTL, code in the netlist)], lowest bit first. wanted: names with bits that the RTL does not have."""
    # as synth.tcl: everything joined first; with SYNTH_HIERARCHICAL every module for itself
    out = {}
    for k, join in enumerate(("flatten", "")):
        if all(n in out for n in wanted): break
        yosys(tmp, f"codes{k}", f"""read_rtlil {rtlil}
hierarchy -check -top {top}
write_json {tmp}/tree.json
proc
{join}
opt_expr
opt_clean
opt -nodffe -nosdff
fsm -encfile {tmp}/codes{k}.txt""")
        tree = json.load(open(f"{tmp}/tree.json"))["modules"]; table = collections.defaultdict(list); name = None
        for l in open(f"{tmp}/codes{k}.txt"):
            w = l.split()
            if w[:1] == [".fsm"]: name = (w[1].lstrip("\\"), w[2].lstrip("\\"))
            elif w[:1] == [".map"]: table[name].append((w[1][::-1], w[2][::-1].replace("-", "0")))
        look_up(tree, table, top, wanted, out)
    return out


def look_up(tree, table, top, wanted, out):
    for n in wanted:
        at, rest = top, n
        while (at, rest) not in table:                                                # down the tree of instances until the signal belongs to the module
            inst = next((i for i in sorted(tree[at]["cells"], key=len, reverse=True) if rest.startswith(i + ".") and tree[at]["cells"][i]["type"] in tree), None)
            if inst is None: break
            at, rest = tree[at]["cells"][inst]["type"], rest[len(inst) + 1:]
        if (at, rest) in table: out.setdefault(n, table[(at, rest)])


def table_of(ins, out, rows): return f".names {' '.join(ins)} {out}\n" + "".join(f"{r} 1\n" if ins else "1\n" for r in rows)


def recoded(blif, machines, old):
    """The inputs that are the state become the codes of a state number, free inputs of both sides; old: this is the RTL, its next state is translated."""
    t = open(blif).read().replace("\\\n", " "); i, o = (re.search(rf"^\.{k}s (.*)$", t, re.M)[1].split() for k in ("input", "output")); more = []
    for n, pairs in machines.items():
        k, wide, new = len(pairs), len(pairs[0][0]), len(pairs[0][1]); e = [f"{n}.state{b}" for b in range(max(1, (k - 1).bit_length()))]
        row = lambda s: "".join("01"[s >> b & 1] for b in range(len(e))); is_ = [f"{n}.is{s}" for s in range(k)]
        # numbers past the last state count as the last one, so every value of the free inputs is a state
        more += [table_of(e, is_[s], [row(s)] if s < k - 1 else [row(v) for v in range(k - 1, 1 << len(e))]) for s in range(k)]
        pin = lambda b, p, w="ff": f"{n}[{b}]._.{w}.{p}" if wide > 1 or w == "ff" else f"{n}._.{w}.{p}"
        any_of = lambda bits, name: table_of([is_[s] for s in bits], name, ["-" * j + "1" + "-" * (len(bits) - 1 - j) for j in range(len(bits))]) if bits else f".names {name}\n"
        if old:
            for b in range(wide): t = t.replace(f"{n}[{b}]._.ff." if wide > 1 else f"{n}._.ff.", f"{n}[{b}]._.old." if wide > 1 else f"{n}._.old.")
            i, o = ([x.replace("._.ff.", "._.old.") if any(x.startswith((f"{n}[{b}]._.ff." if wide > 1 else f"{n}._.ff.")) for b in range(wide)) else x for x in v] for v in (i, o))
            old_pin = lambda b, p: pin(b, p, "old"); all_ = [old_pin(b, p) for b in range(wide) for p in "CDSR"]; gone = [x for x in all_ if x not in o]
            if gone: raise SystemExit(f"{n}: the RTL has no {gone[:3]}")
            o = [x for x in o if x not in all_]; i = [x for x in i if x not in {old_pin(b, "Q") for b in range(wide)}]
            more += [any_of([s for s in range(k) if pairs[s][0][b] == "1"], old_pin(b, "Q")) for b in range(wide)]
            d, sr = [old_pin(b, "D") for b in range(wide)], [old_pin(b, p) for b in range(wide) for p in "SR"]
            to = [f"{n}.to{s}" for s in range(k)]; more += [table_of(d, to[s], [pairs[s][0]]) for s in range(k)]
            # reset: the value that the asynchronous pins give (set where S is low), translated as well
            reset = [f"{n}.reset{s}" for s in range(k)]; more += [table_of(sr, reset[s], ["".join("01" if c == "1" else "10" for c in pairs[s][0])]) for s in range(k)]
            none = f"{n}.no_reset"; more.append(table_of(sr, none, ["1" * len(sr)]))
            for j in range(new):
                on = [s for s in range(k) if pairs[s][1][j] == "1"]; off = [s for s in range(k) if s not in on]; f = pin(j, "")
                for name, src in ((f + "D", [to[s] for s in on]), (f + "S", [none] + [reset[s] for s in off]), (f + "R", [none] + [reset[s] for s in on])):
                    more.append(table_of(src, name, ["-" * x + "1" + "-" * (len(src) - 1 - x) for x in range(len(src))]) if src else f".names {name}\n")
                more.append(table_of([old_pin(0, "C")], f + "C", ["1"])); o += [f + p for p in "CDSR"]
            more.append(table_of(to, f"{n}.next_state_known", ["-" * x + "1" + "-" * (k - 1 - x) for x in range(k)])); more.append(table_of([old_pin(b, "C") for b in range(wide)], f"{n}.one_clock", ["1" * wide, "0" * wide]))
        else: more += [f".names {n}.next_state_known\n1\n", f".names {n}.one_clock\n1\n"]
        o += [f"{n}.next_state_known", f"{n}.one_clock"]
        have = [j for j in range(new) if old is False and pin(j, "Q") in i]; i = [x for x in i if x not in {pin(j, "Q") for j in range(new)}] + e
        more += [any_of([s for s in range(k) if pairs[s][1][j] == "1"], pin(j, "Q")) for j in have]
    t = re.sub(r"^\.inputs .*$", lambda _: ".inputs " + " ".join(i), t, count=1, flags=re.M); t = re.sub(r"^\.outputs .*$", lambda _: ".outputs " + " ".join(o), t, count=1, flags=re.M)
    j = t.rindex(".end"); open(blif, "w").write(t[:j] + "".join(more) + t[j:])


def without(blif, cells):
    """Flip-flops that the netlist does not have: what they get is of no interest, what they hold stays a free input."""
    t = open(blif).read().replace("\\\n", " "); gone = {f"{n}._.ff.{p}" for n in cells for p in "CDSR"}
    open(blif, "w").write(re.sub(r"^\.outputs (.*)$", lambda m: ".outputs " + " ".join(x for x in m[1].split() if x not in gone), t, count=1, flags=re.M))


def words(found, names, wide):
    """Small memories made of flip-flops, X[word][bit]: how many words are joined to one wide word depends on the order of the passes. For memories of which
    names are missing: the width with which every bit has its partner. (A wrong partner can only make the comparison fail.)"""
    out, by = {}, collections.defaultdict(list)
    for n in found:
        m = re.match(r"(.*)\[(\d+)\]\[(\d+)\]$", n)
        if m: by[m[1]].append((int(m[2]), int(m[3])))
    for x, bits in by.items():
        if x not in wide or all(f"{x}[{w}][{b}]" in names for w, b in bits): continue
        for d in (-1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6):
            own = wide[x]; other = own << d if d > 0 else own >> -d
            if other << max(0, -d) != own and d < 0 or max(b for _, b in bits) >= other: continue
            to = {f"{x}[{w}][{b}]": f"{x}[{(w * other + b) // own}][{(w * other + b) % own}]" for w, b in bits}
            if all(v in names for v in to.values()): out.update({k: names[v] for k, v in to.items()}); print(f"{x}: words of {other} bits in the netlist, of {own} bits in the RTL", flush=True); break
    return out


def gate(netlist, top, boxes, libs, names, wide, tmp, blif):
    """The netlist: flip-flops under the names of the RTL, the clock gates in front of them as enables."""
    yosys(tmp, "flat", "\n".join([*libs, f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", f"write_verilog -noattr {tmp}/flat.v"]))
    text = open(f"{tmp}/flat.v").read(); gates = {}; found = []
    for m in lec.CELL.finditer(text):
        if m[1].startswith("ICG"): p = dict(lec.PIN.findall(m[3])); gates[p["GCLK"].strip()] = (p["CLK"].strip(), p["ENA"].strip(), p.get("SE", "1'b0").strip())
    seen, lost, out, at, used = {}, [], [], 0, set()

    def clock(c):
        """The clock behind all gates and the enables on the way."""
        en = []
        while c in gates: used.add(c); c, e, s = gates[c]; en.append(e if s == "1'h0" or s == "1'b0" else f"({e} | {s})")
        return c, " & ".join(en) or "1'b1"
    plain = lambda m: re.sub(r"\$_[A-Z]+_[PN01]+_$", "", m[2].lstrip("\\")).replace("/", "."); flops = [m for m in lec.CELL.finditer(text) if m[1].startswith("DFF")]
    names = {**names, **words([plain(m) for m in flops], names, wide)}
    for m in flops:
        n = plain(m); g = names.get(n)
        if g is None or g in seen: lost.append(n); g = n                              # a bit of a recoded state, or a difference
        seen[g] = n; pins = dict(lec.PIN.findall(m[3])); c, e = clock(pins["CLK"].strip()); pins["CLK"] = c + " "; out += [text[at:m.start()], f"  {m[1]} \\{g}._ ({', '.join(f'.{k}({v} )' for k, v in pins.items())}, .E({e} ));\n"]; at = m.end()
    open(f"{tmp}/net.v", "w").write("".join(out) + text[at:]); open(f"{tmp}/kit.v", "w").write(FF + KIT)
    logic = [l for l in libs if "SEQ" not in l]; icg = [l for l in libs if "SEQ" in l]            # a clock gate that is left (in the RTL itself) stays a black box
    yosys(tmp, "gate", "\n".join([*logic, *icg, f"delete DFF*", f"read_verilog -overwrite {tmp}/kit.v", f"read_verilog {tmp}/net.v", f"hierarchy -check -top {top}", "flatten", "opt_clean", cut(top, boxes, blif)]))
    return seen, lost, len(gates), len(used)


def main(rtlil, netlist, top, report, faults=os.environ.get("LEC_FAULTS", "2"), seed="1"):
    t0 = time.time(); tmp = os.environ.get("KEEP_TMP") or tempfile.mkdtemp(); libs = lec.libraries(tmp); boxes = sorted(set(re.findall(r"^\s*(ram2p_\w+|%s)\s" % "|".join(os.environ.get("MACROS", "").split() or ["no_macros"]), open(netlist).read(), re.M)))
    names, cells, wide = gold(rtlil, top, boxes, tmp); print(f"{time.time() - t0:.0f} s  RTL: {len(cells)} flip-flops, black boxes {boxes}", flush=True)
    seen, lost, gates, used = gate(netlist, top, boxes, libs, names, wide, tmp, f"{tmp}/gate.blif"); missing = sorted(cells - set(seen))
    # a signal with bits that the RTL does not have: a state machine with another code
    signal = lambda n: re.sub(r"\[\d+\]$", "", n); machines = codes(rtlil, top, sorted({signal(n) for n in lost}), tmp) if lost else {}; coded = lambda n: signal(n) in machines
    for n, pairs in machines.items(): print(f"{n}: {len(pairs)} states, {len(pairs[0][0])} bits in the RTL, {len(pairs[0][1])} in the netlist", flush=True)
    bits = {f"{n}[{j}]" for n, p in machines.items() for j in range(len(p[0][1]))}; lost = [n for n in lost if n not in bits]; missing = [n for n in missing if not coded(n)] + sorted(bits - set(seen))
    if machines: recoded(f"{tmp}/gold.blif", machines, True); recoded(f"{tmp}/gate.blif", machines, False)
    without(f"{tmp}/gold.blif", missing)
    print(f"{time.time() - t0:.0f} s  netlist: {len(seen)} flip-flops, {len(lost)} not in the RTL {lost[:6]}, {len(missing)} only in the RTL {missing[:6]}; {used} of {gates} clock gates resolved", flush=True)
    same, why = lec.cec(f"{tmp}/gold.blif", f"{tmp}/gate.blif"); i, o = lec.ends(f"{tmp}/gate.blif")
    res = dict(rtl=os.path.basename(rtlil), netlist=os.path.basename(netlist), equal=same, difference=why, compared_functions=len(o), free_inputs=len(i), registers=len(seen), clock_gates=gates, state_machines={n: len(p) for n, p in machines.items()}, only_in_the_netlist=lost[:50], only_in_the_rtl=missing[:50],
               removed=[len(lost), len(missing)], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, faults=[])
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1200], flush=True); rnd = random.Random(int(seed)); text = open(netlist).read()
    lec.KINDS_FULL = sorted(set(re.findall(r"cell\s*\(\"?(\w+)\"?\)", "".join(open(l.split()[-1]).read() for l in libs[:4])))); lec.KINDS = {k[:-12] for k in lec.KINDS_FULL if k.endswith("_ASAP7_75t_R")}
    for k in range(int(faults) if same else 0):
        what, where, bad = lec.plant(rnd, text); f = f"{tmp}/bad.v"; open(f, "w").write(bad); gate(f, top, boxes, libs, names, wide, tmp, f"{tmp}/bad.blif"); recoded(f"{tmp}/bad.blif", machines, False) if machines else None; s, w = lec.cec(f"{tmp}/gold.blif", f"{tmp}/bad.blif")
        res["faults"].append(dict(fault=what, where=where, found=s is False, neutral=s is True, note=w)); print(k, what, where, "found" if s is False else "NEUTRAL" if s else "undecided", w[:120], flush=True); json.dump(res, open(report, "w"), indent=1)
    res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
