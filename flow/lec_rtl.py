#!/usr/bin/env python3
"""Formal comparison of the RTL of a block with its netlist from the synthesis, for all inputs and all states. With lec.py (synthesis = finished
netlist) and connect.py (finished netlist = layout) the chain from the source text to the shapes is closed.

  lec_rtl.py <1_1_yosys_canonicalize.rtlil> <1_2_yosys.v> <top> <report.json> [planted faults] [seed]     in the container of OpenROAD-flow-scripts
First file: the RTL as it was read (SystemVerilog front end slang), before any optimisation. Each flip-flop has the name of its signal in both, "due[10]"
and "due[10]$_DFF_PN0_". All flip-flops, memories and hard macros are cut out; every pin of them and of the block must be the same function of the
others (abc cec: proof). An enable is compared as "D or the old value": in the RTL a multiplexer, in the netlist the enable of the clock gate in front.
State machines get another code in the synthesis (one bit per state). The pairs of codes come from the same pass, but nothing is taken from it on
trust: with the RTL in state i and the netlist in the code of i, both must go to the same next state, one of the list, and give the same outputs.
Flip-flops that have no common name get partners by their behaviour. One that only one side has must always hold the same as another one or never
change. All of that is found by simulation and then proved by the comparison: what holds in one cycle holds in the next, and after a reset.
Others that only the RTL has are left free, everything else must be equal whatever they hold; others that only the netlist has are a difference.
Trusted, not proved: the front end, and the passes "opt" of Yosys that clean up the RTL here. What a flip-flop without reset holds before it is
written for the first time is not compared for those copies and constants."""
import collections
import functools
import json
import os
import random
import re
import resource
import shutil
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


def yosys(tmp, name, text):
    s = f"{tmp}/{name}.ys"; open(s, "w").write(text + "\n"); r = subprocess.run([lec.TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit(f"yosys {name}: " + (r.stdout[-700:] + r.stderr[-900:]))


def cut(top, boxes, blif, extra=""): return f"select {top}\nexpose -evert t:FF {' '.join('t:' + b for b in boxes)}\nselect -clear\nselect -assert-none {top}/t:FF\nbmuxmap\ndemuxmap\n{extra}techmap\nsetundef -zero\nopt_expr\naigmap\nopt_clean -purge\nwrite_blif {blif}"


def gold(rtlil, top, boxes, tmp, libs):
    """The RTL with every flip-flop as a cut; names: every name that a flip-flop's output has -> name of the cell."""
    open(f"{tmp}/ff.v", "w").write(FF); open(f"{tmp}/map.v", "w").write(MAP); own = sorted(set(re.findall(r"^\s*cell \\(\w+_ASAP7_\w+) ", open(rtlil, errors="replace").read(), re.M))); logic = ""
    if own:                                                           # cells of the kit that the RTL itself names (repeaters of a planned clock, ties): their functions
        logic = "\n".join(libs[:4]); known = "".join(open(l.split()[-1]).read() for l in libs[:4]); lost = [n for n in own if not re.search(rf"cell\s*\(\"?{n}\"?\)", known)]
        if lost: sys.exit("model of " + ", ".join(lost) + " missing")
    yosys(tmp, "gold", f"""read_rtlil {rtlil}
{logic}
hierarchy -check -top {top}
proc
setattr -mod -unset keep_hierarchy *
flatten
tribuf -logic
opt_expr; opt_clean
memory -nomap
opt_clean
memory_map
opt
techmap t:$pmux
bmuxmap
demuxmap
simplemap t:$mux t:$bwmux t:$dff t:$adff t:$aldff t:$dffe t:$adffe t:$aldffe t:$sdff t:$sdffe t:$sdffce
opt
dffunmap
opt_expr
rename -wire -move-to-cell t:$_*DFF*
read_verilog {tmp}/ff.v
techmap -map {tmp}/map.v t:$_*DFF*
select -assert-none {top}/t:$_*DFF* {top}/t:$*latch* {top}/t:$*dff*
write_rtlil {tmp}/gold.il""")
    il = open(f"{tmp}/gold.il").read(); k = 0                                                   # expose -evert skips private ($...) cell names
    def pub(_):
        nonlocal k; k += 1
        while f"\\__lec_rtl_ff_{k}__" in il: k += 1
        return f"  cell \\FF \\__lec_rtl_ff_{k}__._.ff"
    il2 = re.sub(r"^  cell \\FF \$(\S+)[ \t]*$", pub, il, flags=re.M)
    if k: print(f"renamed {k} private-named FF cell(s) so expose cuts them out", flush=True); open(f"{tmp}/gold.il", "w").write(il2)
    yosys(tmp, "gold_cut", f"""read_rtlil {tmp}/gold.il
write_json {tmp}/gold.json
{cut(top, boxes, tmp + '/gold.blif')}""")
    m = json.load(open(f"{tmp}/gold.json"))["modules"][top]; of, names = collections.defaultdict(list), {}
    for n, w in m["netnames"].items():
        for i, b in enumerate(w["bits"]):
            k = w.get("offset", 0) + (len(w["bits"]) - 1 - i if w.get("upto") else i); of[b].append(f"{n}[{k}]" if len(w["bits"]) > 1 or w.get("offset") else n)
    cells = [n.removesuffix("._.ff") for n, c in m["cells"].items() if c["type"] == "FF"]
    for n in cells:
        for a in of[m["cells"][n + "._.ff"]["connections"]["Q"][0]] + [n]: names[a] = n
    return names, set(cells)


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


def wire(a, b): return f".names {a} {b}\n1 1\n"


def edit(blif, more=(), gone=(), inputs=(), outputs=()):
    """Another head for a network: pins that go, pins that come, and more logic."""
    t = open(blif).read().replace("\\\n", " "); gone = set(gone)
    for k, new in (("inputs", inputs), ("outputs", outputs)):
        old = re.search(rf"^\.{k} (.*)$", t, re.M)[1].split(); t = re.sub(rf"^\.{k} .*$", lambda _: f".{k} " + " ".join([x for x in old if x not in gone] + list(new)), t, count=1, flags=re.M)
    j = t.rindex(".end"); open(blif, "w").write(t[:j] + "".join(more) + t[j:])


def pins(n, which="CDSR"): return [f"{n}._.ff.{p}" for p in which]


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
            for b in range(wide): x = f"{n}[{b}]" if wide > 1 else n; t = re.sub(r"(?<=[ \n])" + re.escape(f"{x}._.ff."), lambda _: f"{x}._.old.", t)          # the whole name: "op" is also the end of "wb_op"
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


NODE = re.compile(r"^\.names ([^\n]+)\n((?:[01-]* ?1\n)*)", re.M)
PIN = re.compile(r"(?<=[ \n])(\S+)\._\.ff\.([CDSRQ])(?=[ \n])")


def renamed(blif, to):
    """Other names for flip-flops; to: old -> new."""
    t = open(blif).read().replace("\\\n", " "); open(blif, "w").write(PIN.sub(lambda m: f"{to.get(m[1], m[1])}._.ff.{m[2]}", t))


def noise(name, bits):
    """Random patterns for a net, the same for the same name: an eighth each with ones in 1 of 2, 4, 16, 64 and 15 of 16, the rest half and half. Rare cases,
    a sum of ten bits that is zero, happen in every group of patterns."""
    r = random.Random(name); k = bits // 8; one = lambda n: functools.reduce(int.__and__, (r.getrandbits(k) for _ in range(n))); v = 0
    for part in (one(1), one(1), one(1), one(1), one(2), one(4), one(6), one(4) ^ ((1 << k) - 1)): v = v << k | part
    return v


class Side:
    """Bit-parallel simulation of the logic in front of a few flip-flops."""
    def __init__(self, blif):
        t = open(blif).read().replace("\\\n", " "); i = sys.intern; self.at = {}; self.inputs = re.search(r"^\.inputs (.*)$", t, re.M)[1].split()
        for m in NODE.finditer(t):
            w = [i(x) for x in m[1].split()]; self.at[w[-1]] = (*w[:-1], i(m[2]))

    def run(self, outs, value, full):
        v = {}; stack = list(outs)
        while stack:
            n = stack[-1]
            if n in v: stack.pop(); continue
            g = self.at.get(n)
            if g is None: v[n] = value(n); continue
            todo = [x for x in g[:-1] if x not in v]
            if todo: stack += todo; continue
            y = 0
            for row in g[-1].split("\n")[:-1]:                                         # one row of the table: all its inputs as asked
                a = full
                for x, c in zip(g[:-1], row): a &= v[x] if c == "1" else full ^ v[x] if c == "0" else full
                y |= a
            v[n] = y; stack.pop()
        return v


def partners(gold, gate, mine, theirs, bits=2048):
    """Flip-flops without a common name (the synthesis numbers the words and bits of a small memory anew and drops names): partners by behaviour. All start in
    one class; the members of a class hold the same random value; who then gets another next value, clock or reset leaves the class; until nothing
    changes. This only proposes pairs, the comparison afterwards proves them. Returns netlist -> RTL."""
    a, b = Side(gold), Side(gate); full = (1 << bits) - 1; group = {(s, n): 0 for s, v in ((0, mine), (1, theirs)) for n in v}; count, turn = 0, 0
    while len(set(group.values())) > count:
        count = len(set(group.values())); turn += 1; key = {}

        def value(side):
            def of(net):
                k = group.get((side, net[:-7])) if net.endswith("._.ff.Q") else None; return noise(f"{turn} {net if k is None else k}", bits)
            return of
        for s, side in ((0, a), (1, b)):
            own = [n for q, n in group if q == s]; v = side.run([f"{n}._.ff.{p}" for n in own for p in "CDSR"], value(s), full)
            for n in own: key[(s, n)] = (group[(s, n)], *(v[f"{n}._.ff.{p}"] for p in "CDSR"))
        number = {k: i for i, k in enumerate(sorted(set(key.values())))}; group = {k: number[v] for k, v in key.items()}
    classes = collections.defaultdict(lambda: ([], [])); [classes[g][s].append(n) for (s, n), g in group.items()]
    to = {n: x for both in classes.values() for n, x in zip(both[1], both[0])}; print(f"{len(theirs)} flip-flops of the netlist without a name in the RTL: {len(to)} partners by behaviour in {turn} rounds", flush=True); return to


def unlike(a, b, bits=256):
    """Which functions differ: ABC names one at best, and only the inputs when it sees it at once."""
    full = (1 << bits) - 1; v = []
    for f in (a, b): outs = lec.ends(f)[1]; r = Side(f).run(outs, lambda n: noise(n, bits), full); v.append({o: r[o] for o in outs}); del r
    bad = sorted(o for o, x in v[0].items() if x != v[1].get(o)); return f"{len(bad)} functions differ under {bits} random patterns: {bad[:8]}. " if bad else ""


def twins(side, left, bits=2048):
    """Flip-flops that always get the same as another one of the same side: their next value as a function of the own one, compared with everybody else's."""
    full = (1 << bits) - 1; lone = set(left); others = [n[:-7] for n in side.inputs if n.endswith("._.ff.Q") and n[:-7] not in lone]; out = {}
    value = lambda own: lambda net: own if own is not None and net[:-7] in lone else noise("twin " + net, bits)
    low, high = (side.run([p for n in left for p in pins(n)], value(x), full) for x in (0, full)); v = side.run([p for n in others for p in pins(n)], value(None), full); same = collections.defaultdict(list)
    for x in others: same[tuple(v[p] for p in pins(x, "CSR"))].append((x, value(None)(f"{x}._.ff.Q"), v[f"{x}._.ff.D"]))
    for n in left:
        d0, d1 = low[f"{n}._.ff.D"], high[f"{n}._.ff.D"]; x = next((x for x, q, d in same[tuple(low[p] for p in pins(n, "CSR"))] if d == q & d1 | (full ^ q) & d0), None)
        if x: out[n] = x
    return out


def constants(side, left, bits=2048):
    """Flip-flops that never change: assumed to be 0 or 1, all together, until every one that is left gets what it holds, and its reset agrees."""
    full = (1 << bits) - 1; v = side.run([f"{n}._.ff.S" for n in left], lambda net: noise("constant " + net, bits), full)
    fixed = {n: int(v[f"{n}._.ff.S"] != full) for n in left}                                 # what the reset leaves in it
    for _ in range(len(left) + 2):
        value = lambda net: full * fixed[net[:-7]] if net[:-7] in fixed and net.endswith("._.ff.Q") else noise("constant " + net, bits)
        v = side.run([p for n in fixed for p in pins(n)], value, full); new = {}
        for n, c in fixed.items():
            d = v[f"{n}._.ff.D"]
            if d == full * c and v[f"{n}._.ff.{'R' if c else 'S'}"] == full: new[n] = c
            elif not c and d == full: new[n] = 1
        if new == fixed: return fixed
        fixed = new
    return {}


# What was found out about flip-flops that only one side has, as changes of both networks. Each is an assumption for the present state and something to be
# proved for the next one: the side that has the flip-flop computes its next value, the other side says what it has to be.
def equal(copies): return [lambda f: edit(f, [wire(f"{x}._.ff.Q", f"{n}._.ff.Q") for n, x in copies.items()], [f"{n}._.ff.Q" for n in copies]),
                           lambda f: edit(f, [wire(a, b) for n, x in copies.items() for a, b in zip(pins(x), pins(n))], outputs=[p for n in copies for p in pins(n)])]


def fixed_at(values): return [lambda f: edit(f, [table_of([], f"{n}._.ff.Q", ["1"] * c) for n, c in values.items()], [p for n, c in values.items() for p in pins(n, "QCS" if c else "QCR")]),
                              lambda f: edit(f, [table_of([], f"{n}._.ff.D", ["1"] * c) + table_of([], f"{n}._.ff.{'R' if c else 'S'}", ["1"]) for n, c in values.items()], outputs=[p for n, c in values.items() for p in pins(n, "DR" if c else "DS")])]


def gate(netlist, top, boxes, libs, names, tmp, blif):
    """The netlist: flip-flops under the names of the RTL, the clock gates in front of them as enables."""
    yosys(tmp, "flat", "\n".join([*(re.sub(r"^read_liberty (?!-lib)", "read_liberty -lib ", l) for l in libs), f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", f"write_verilog -noattr {tmp}/flat.v"]))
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
    names, cells = gold(rtlil, top, boxes, tmp, libs); print(f"{time.time() - t0:.0f} s  RTL: {len(cells)} flip-flops, black boxes {boxes}", flush=True)
    seen, lost, gates, used = gate(netlist, top, boxes, libs, names, tmp, f"{tmp}/gate.blif"); missing = sorted(cells - set(seen))
    # a signal with bits that the RTL does not have: a state machine with another code
    signal = lambda n: re.sub(r"\[\d+\]$", "", n); machines = codes(rtlil, top, sorted({signal(n) for n in lost}), tmp) if lost else {}; coded = lambda n: signal(n) in machines
    for n, pairs in machines.items(): print(f"{n}: {len(pairs)} states, {len(pairs[0][0])} bits in the RTL, {len(pairs[0][1])} in the netlist", flush=True)
    bits = {f"{n}[{j}]" for n, p in machines.items() for j in range(len(p[0][1]))}; lost = [n for n in lost if n not in bits]; missing = [n for n in missing if not coded(n)] + sorted(bits - set(seen))
    # What was found out is written into both networks; the steps for the netlist's one are kept for the netlists with planted faults
    a, b, steps, gold_steps = f"{tmp}/gold.blif", f"{tmp}/gate.blif", [], []

    def both(for_a, for_b):
        if for_a: for_a(a); gold_steps.append(for_a)
        for_b(b); steps.append(for_b)
    if machines: both(lambda f: recoded(f, machines, True), lambda f: recoded(f, machines, False))
    # memories of flip-flops with a name on one side only: the names of all their bits may have moved
    memory = lambda n: (re.match(r"(.*)\[\d+\]\[\d+\]$", n) or [0, None])[1]; moved = {memory(n) for n in lost + missing} - {None} if lost else set(); found = {}
    away = {g: "?" + g for g in seen if memory(g) in moved or g in lost}
    if away:
        both(None, lambda f: renamed(f, away)); missing = sorted(set(missing) | {n for n in cells if memory(n) in moved}); to = partners(a, b, missing, sorted(away.values()))
        both(None, lambda f: renamed(f, to)); lost = sorted(set(away.values()) - set(to)); missing = sorted(set(missing) - set(to.values())); found["partners_by_behaviour"] = len(to)
    # flip-flops that one side alone has: always equal to another one there, or constant
    def live(blif, left):
        side = Side(blif); lone = set(left); skip = {p for n in lone for p in pins(n)}; kept = set()
        seen, stack = set(), [o for o in lec.ends(blif)[1] if o not in skip]
        while stack:
            x = stack.pop()
            if x in seen: continue
            seen.add(x)
            if x.endswith("._.ff.Q") and x[:-7] in lone and x[:-7] not in kept:
                kept.add(x[:-7]); stack += pins(x[:-7])
            g = side.at.get(x)
            if g: stack += g[:-1]
        return [n for n in left if n in kept]
    for name, left, mine in (("netlist", lost, b), ("rtl", missing, a)):
        while left:
            pool = live(mine, left) if name == "rtl" else list(left); grew = False
            for what, find, change in (("constant", constants, fixed_at), ("copies", twins, equal)):
                if not pool: continue
                some = find(Side(mine), pool); pool[:] = [n for n in pool if n not in some]; left[:] = [n for n in left if n not in some]
                if some:
                    grew = True; here, there = change(some)
                    found.setdefault(f"{what}_in_the_{name}", {}).update({n.lstrip("?"): x for n, x in some.items()})
                    print(f"only in the {name}, {what}: {str({n.lstrip('?'): x for n, x in some.items()})[:300]}", flush=True)
                    both(*((there, here) if mine == b else (here, there)))
            if not grew: break
    edit(a, gone=[p for n in missing for p in pins(n)]); lost = [n.lstrip("?") for n in lost]
    print(f"{time.time() - t0:.0f} s  netlist: {len(seen)} flip-flops, {len(lost)} not in the RTL {lost[:6]}, {len(missing)} only in the RTL {missing[:6]}; {used} of {gates} clock gates resolved", flush=True)
    gold_for_faults = a; shutil.copy2(a, f"{tmp}/gold_orig.blif"); shutil.copy2(b, f"{tmp}/gate_orig.blif")
    same, why = lec.cec(a, b, limit=0, max_cones=200, stop_on_open=True)
    if same is None:
        a_am, b_am = f"{tmp}/gold_am.blif", f"{tmp}/gate_orig.blif"
        yosys(tmp, "gold_am", f"read_rtlil {tmp}/gold.il\n{cut(top, boxes, a_am, 'alumacc\n')}")
        [step(a_am) for step in gold_steps]
        edit(a_am, gone=[p for n in missing for p in pins(n)])
        shutil.copy2(a_am, f"{tmp}/gold_am_orig.blif")
        print(f"{time.time() - t0:.0f} s  plain gold undecided; retrying with alumacc", flush=True)
        same_am, why_am = lec.cec(a_am, b_am)
        if same_am is not None:
            how_am = lec.how
            if same_am is True:
                t_tr = lec.solver(f"cec -T 30 {tmp}/gold_orig.blif {tmp}/gold_am_orig.blif", 45)
                lec.how = f"transitive(alumacc): {how_am}" if t_tr and "Networks are equivalent" in t_tr else f"alumacc + {how_am}"
            else:
                lec.how = f"alumacc + {how_am}"
            same, why, gold_for_faults, a, b = same_am, why_am, a_am, a_am, b_am
    i, o = lec.ends(b); why = unlike(a, b) + why if same is False else why
    res = dict(rtl=os.path.basename(rtlil), netlist=os.path.basename(netlist), equal=same, difference=why, decided_by=lec.how, compared_functions=len(o), free_inputs=len(i), registers=len(seen), clock_gates=gates, state_machines={n: len(p) for n, p in machines.items()}, **found, only_in_the_netlist=lost[:50], only_in_the_rtl=missing[:50],
               removed=[len(lost), len(missing)], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, faults=[])
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1200], flush=True); rnd = random.Random(int(seed)); text = open(netlist).read()
    lec.KINDS_FULL = sorted(set(re.findall(r"cell\s*\(\"?(\w+)\"?\)", "".join(open(l.split()[-1]).read() for l in libs[:4])))); lec.KINDS = {k[:-12] for k in lec.KINDS_FULL if k.endswith("_ASAP7_75t_R")}
    for k in range(int(faults) if same else 0):
        what, where, bad = lec.plant(rnd, text); f = f"{tmp}/bad.v"; open(f, "w").write(bad); gate(f, top, boxes, libs, names, tmp, f"{tmp}/bad.blif"); [step(f"{tmp}/bad.blif") for step in steps]; s, w = lec.cec(gold_for_faults, f"{tmp}/bad.blif")
        res["faults"].append(dict(fault=what, where=where, found=s is False, neutral=s is True, note=w)); print(k, what, where, "found" if s is False else "NEUTRAL" if s else "undecided", w[:120], flush=True); json.dump(res, open(report, "w"), indent=1)
    res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
