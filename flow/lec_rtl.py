#!/usr/bin/env python3
"""Formal comparison of the RTL of a block with its netlist from the synthesis, for all inputs and all states. With lec.py (synthesis = finished
netlist) and connect.py (finished netlist = layout) the chain from the source text to the shapes is closed.

  lec_rtl.py <1_1_yosys_canonicalize.rtlil> <1_2_yosys.v> <top> <report.json> [planted faults] [seed]     in the container of OpenROAD-flow-scripts
First file: the RTL as it was read (SystemVerilog front end slang), before any optimisation. Each flip-flop has the name of its signal in both, "due[10]"
and "due[10]$_DFF_PN0_". All flip-flops, memories and hard macros are cut out; every pin of them and of the block must be the same function of the
others (abc cec: proof). An enable is compared as "D or the old value": in the RTL a multiplexer, in the netlist the enable of the clock gate in front.
State machines get another code in the synthesis (one bit per state). The pairs of codes come from the same pass, but nothing is taken from it on
trust: with the RTL in state i and the netlist in the code of i, both must go to the same next state, one of the list, and give the same outputs.
Machines that keep the number of their bits, but not the order, are tried when functions differ: a second look, see main().
Flip-flops that have no common name get partners by their behaviour. One that only one side has must always hold the same as another one or never
change. All of that is found by simulation and then proved by the comparison: what holds in one cycle holds in the next, and after a reset.
Others that only the RTL has are left free, everything else must be equal whatever they hold; others that only the netlist has are a difference.
Where the solver leaves functions open, the RTL is made once more after Yosys' pass "alumacc", which joins sums and comparisons as the synthesis does. This is a stepping stone only: a function
counts as proved when RTL = stone and stone = netlist are both proved, or RTL = netlist straight away. A fault of the pass that stands in stone and netlist is found.
The sums and comparisons of the RTL become gates by the models below, not by that pass. A multiplier does go through it, but then the result is proved to be the product for all values of the operands (up to 26 bits; larger
ones are named among what is taken on trust).
Trusted, not proved, and named in the report after "on trust": the front end, the passes of Yosys that turn the RTL into gates here, the models of the flip-flops below, the kit's Liberty functions, abc.
(flow/test_lec.py compares the models of the flip-flops with the Liberty file, those of the arithmetic with Python, for every value of small ones.)
Yosys made the netlist too: a fault in one of these passes (proc, flatten, memory, opt, techmap) may stand on both sides, only the simulation of the netlist can find it.
What a flip-flop without reset holds before it is written for the first time is not compared for copies and constants; when the netlist has such ones, the report names them.
What the RTL leaves undefined (x, a net that nothing drives) counts as 0: a netlist that made something else of it is called different."""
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
import lec                                  # noqa: E402
from lec import NODE, edit, noise, wire     # noqa: E402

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


# Sums and comparisons bit by bit from the lowest one, as in school; Yosys' own models (techmap.v) hand them to the passes alumacc and maccmap, which the synthesis uses as well. S: with a sign, that is when both sides
# have one (simlib.v); in a comparison the bit of the sign counts the other way round. c: the carry of a + b, or the borrow of a - b, which at the end says a < b.
OPS = """(* techmap_celltype = "$add $sub $lt $le $gt $ge" *) module _00_by_hand (A, B, Y);
parameter A_SIGNED = 0; parameter B_SIGNED = 0; parameter A_WIDTH = 1; parameter B_WIDTH = 1; parameter Y_WIDTH = 1; parameter _TECHMAP_CELLTYPE_ = "";
localparam SUM = _TECHMAP_CELLTYPE_ == "$add" || _TECHMAP_CELLTYPE_ == "$sub", S = A_SIGNED && B_SIGNED, N = SUM ? Y_WIDTH : A_WIDTH > B_WIDTH ? A_WIDTH : B_WIDTH;
input [A_WIDTH-1:0] A; input [B_WIDTH-1:0] B; output [Y_WIDTH-1:0] Y; wire [N-1:0] a, b; wire [N:0] c; genvar i; assign c[0] = 1'b0;
generate for (i = 0; i < N; i = i + 1) begin:bits
 localparam TURN = S && !SUM && i == N - 1;
 if (i < A_WIDTH) assign a[i] = A[i] ^ TURN; else assign a[i] = S ? A[A_WIDTH-1] ^ TURN : 1'b0;
 if (i < B_WIDTH) assign b[i] = B[i] ^ TURN; else assign b[i] = S ? B[B_WIDTH-1] ^ TURN : 1'b0;
 if (_TECHMAP_CELLTYPE_ == "$add") assign c[i+1] = a[i] & b[i] | (a[i] | b[i]) & c[i];
 else if (_TECHMAP_CELLTYPE_ == "$le" || _TECHMAP_CELLTYPE_ == "$gt") assign c[i+1] = ~b[i] & a[i] | (~b[i] | a[i]) & c[i];
 else assign c[i+1] = ~a[i] & b[i] | (~a[i] | b[i]) & c[i];
end
if (SUM) assign Y = a ^ b ^ c[N-1:0]; else assign Y = _TECHMAP_CELLTYPE_ == "$le" || _TECHMAP_CELLTYPE_ == "$ge" ? !c[N] : c[N];
endgenerate endmodule
(* techmap_celltype = "$neg" *) module _00_neg_by_hand (A, Y); parameter A_SIGNED = 0; parameter A_WIDTH = 1; parameter Y_WIDTH = 1; input [A_WIDTH-1:0] A; output [Y_WIDTH-1:0] Y;
\\$sub #(.A_SIGNED(A_SIGNED), .B_SIGNED(A_SIGNED), .A_WIDTH(1), .B_WIDTH(A_WIDTH), .Y_WIDTH(Y_WIDTH)) _TECHMAP_REPLACE_ (.A(1'b0), .B(A), .Y(Y)); endmodule
"""
# A product as at school: one row for each bit of B, added one after another. It is not used for the comparison, only to prove what Yosys makes out of a multiplier (multiplier() below).
MUL = """(* techmap_celltype = "$mul" *) module _00_mul_by_hand (A, B, Y);
parameter A_SIGNED = 0; parameter B_SIGNED = 0; parameter A_WIDTH = 1; parameter B_WIDTH = 1; parameter Y_WIDTH = 1; localparam S = A_SIGNED && B_SIGNED;
input [A_WIDTH-1:0] A; input [B_WIDTH-1:0] B; output [Y_WIDTH-1:0] Y; wire [Y_WIDTH-1:0] a, b; genvar i, j;
generate for (i = 0; i < Y_WIDTH; i = i + 1) begin:rows
 wire [Y_WIDTH-1:0] row, before, sum; wire [Y_WIDTH:0] c; assign c[0] = 1'b0;
 if (i < A_WIDTH) assign a[i] = A[i]; else assign a[i] = S ? A[A_WIDTH-1] : 1'b0;
 if (i < B_WIDTH) assign b[i] = B[i]; else assign b[i] = S ? B[B_WIDTH-1] : 1'b0;
 if (i == 0) assign before = {Y_WIDTH{1'b0}}; else assign before = rows[i-1].sum;
 for (j = 0; j < Y_WIDTH; j = j + 1) begin:bits
  if (j < i) assign row[j] = 1'b0; else assign row[j] = a[j-i] & b[i];
  assign sum[j] = before[j] ^ row[j] ^ c[j], c[j+1] = before[j] & row[j] | (before[j] | row[j]) & c[j];
 end
end endgenerate
assign Y = rows[Y_WIDTH-1].sum; endmodule
"""
TRUST = ["slang (front end)", "yosys: proc, flatten, memory, opt, techmap on the RTL", "the models of flip-flops, sums and comparisons in lec_rtl.py"]


def yosys(tmp, name, text):
    s = f"{tmp}/{name}.ys"; open(s, "w").write(text + "\n"); r = subprocess.run([lec.TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit(f"yosys {name}: " + (r.stdout[-700:] + r.stderr[-900:]))


def cut(top, boxes, blif, arithmetic, netlist=False):
    """Commands of Yosys: one network of and-gates and inverters, with the pins of the flip-flops, memories and macros as its inputs and outputs. An undefined value (x) of the RTL becomes a 0, the circuit is free there;
    in the netlist it stays what it is, a net with any value: lec.cec() makes an input of it."""
    kinds = " ".join("t:" + b for b in boxes); return f"""select {top}
{f'dump -o {blif}.boxes {kinds}' if boxes else ''}
expose -evert t:FF {kinds}
select -clear
select -assert-none {top}/t:FF
bmuxmap
demuxmap
{arithmetic}
{'opt_expr -keepdc' if netlist else 'setundef -zero' + chr(10) + 'opt_expr'}
aigmap
opt_clean -purge
write_blif {blif}"""


def gold(rtlil, top, boxes, tmp, libs):
    """The RTL with every flip-flop as a cut; names: every name that a flip-flop's output has -> name of the cell."""
    open(f"{tmp}/ff.v", "w").write(FF); open(f"{tmp}/map.v", "w").write(MAP); open(f"{tmp}/ops.v", "w").write(OPS); own = sorted(set(re.findall(r"^\s*cell \\(\w+_ASAP7_\w+) ", open(rtlil, errors="replace").read(), re.M))); logic = ""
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
# A masked parity may be a single bit. Let opt merge identical enabled
# registers before dffunmap turns their enables into separate feedback paths.
simplemap t:$reduce_xor t:$mux t:$bwmux t:$dff t:$adff t:$aldff t:$dffe t:$adffe t:$aldffe t:$sdff t:$sdffe t:$sdffce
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
{cut(top, boxes, tmp + '/gold.blif', f'techmap -map {tmp}/ops.v -map +/techmap.v')}""")
    m = json.load(open(f"{tmp}/gold.json"))["modules"][top]; of, names = collections.defaultdict(list), {}
    for n, w in m["netnames"].items():
        for i, b in enumerate(w["bits"]):
            k = w.get("offset", 0) + (len(w["bits"]) - 1 - i if w.get("upto") else i); of[b].append(f"{n}[{k}]" if len(w["bits"]) > 1 or w.get("offset") else n)
    cells = [n.removesuffix("._.ff") for n, c in m["cells"].items() if c["type"] == "FF"]; shapes = collections.Counter()
    for n in cells:
        for a in of[m["cells"][n + "._.ff"]["connections"]["Q"][0]] + [n]: names[a] = n
    for c in m["cells"].values():                                                               # multipliers: signs, widths, and which bits of the operands are constants or the same
        if c["type"] == "$mul": seen = {}; shapes[(*(int(c["parameters"][k], 2) for k in ("A_SIGNED", "B_SIGNED", "A_WIDTH", "B_WIDTH", "Y_WIDTH")), *(tuple(b if isinstance(b, str) else seen.setdefault(b, len(seen)) for b in c["connections"][p]) for p in "AB"))] += 1
    return names, set(cells), shapes


def multiplier(shape, tmp):
    """Yosys makes gates out of a multiplier with its passes alumacc and maccmap, on the side of the RTL as in the synthesis. Is it the product, for all values of the operands? True: proved. False: no. None: open, or too many values."""
    sa, sb, wa, wb, wy, a, b = shape; n = len({x for x in a + b if isinstance(x, int)}); bits = lambda v: "{ " + " ".join(f"\\v [{x}]" if isinstance(x, int) else f"1'{x}" for x in v[::-1]) + " }"
    if not 0 < n <= 26: return None
    open(f"{tmp}/mul.v", "w").write(MUL); open(f"{tmp}/ops.v", "w").write(OPS)
    open(f"{tmp}/mul.il", "w").write(f"module \\m\n  wire width {n} input 1 \\v\n  wire width {wy} output 2 \\y\n  cell $mul \\c\n" + "".join(f"    parameter \\{k} {v}\n" for k, v in (("A_SIGNED", sa), ("B_SIGNED", sb), ("A_WIDTH", wa), ("B_WIDTH", wb), ("Y_WIDTH", wy)))
                                   + f"    connect \\A {bits(a)}\n    connect \\B {bits(b)}\n    connect \\Y \\y\n  end\nend\n"); two = [f"{tmp}/mul_{k}.blif" for k in ("yosys", "own")]
    for f, way in zip(two, (f"techmap -map {tmp}/ops.v -map +/techmap.v", f"techmap -map {tmp}/mul.v\nsimplemap")): yosys(tmp, "mul", f"read_rtlil {tmp}/mul.il\n{way}\nsetundef -zero\nopt_expr\naigmap\nopt_clean -purge\nwrite_blif {f}")
    left = lec.sweep(f"miter -m {two[0]} {two[1]}", f"{tmp}/mul.aig", wy); net = lec.network(f"{tmp}/mul.aig") if left else ((), {})
    return None if left is None else False if lec.not_zero(net, left) else all(lec.never(net[1], [net[0][k]], [lec.WORK]) for k in left) or None


def codes(rtlil, top, wanted, tmp, have=()):
    """State machines that the synthesis has recoded: signal -> [(code in the RTL, code in the netlist)], lowest bit first. wanted: names with bits that the RTL does not have.
    have: signals that both sides have with the same bits. One bit for each state on both sides, but in another order: nothing is missing then, and every function that asks for the state differs."""
    # as synth.tcl: everything joined first; with SYNTH_HIERARCHICAL every module for itself
    out = {}; wanted = list(wanted)
    for k, join in enumerate(("flatten", "")):
        if k and all(n in out for n in wanted): break
        yosys(tmp, f"codes{k}", f"""read_rtlil {rtlil}
hierarchy -check -top {top}
proc
write_json {tmp}/tree.json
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
        turned = collections.defaultdict(list); [turned[m].append(s) for (m, s), pairs in table.items() if any(x != y for x, y in pairs) and len(pairs[0][0]) == len(pairs[0][1])]; todo = [(top, "")] if have else []
        while todo:                                                                   # every instance of the modules that have one
            m, path = todo.pop(); wanted += [path + s for s in turned[m] if path + s in have and path + s not in wanted]; todo += [(c["type"], f"{path}{i}.") for i, c in tree[m]["cells"].items() if c["type"] in tree]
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


def pins(n, which="CDSR"): return [f"{n}._.ff.{p}" for p in which]


def recoded(blif, machines, old):
    """The inputs that are the state become the codes of a state number, free inputs of both sides; old: this is the RTL, its next state is translated."""
    t = open(blif).read().replace("\\\n", " "); i, o = (re.search(rf"^\.{k}s (.*)$", t, re.M)[1].split() for k in ("input", "output")); more = []
    for n, pairs in machines.items():
        # two states with one code in the RTL: its next state would stand for both, and the codes of both, laid over each other, for the netlist's
        if len({p[0] for p in pairs}) < len(pairs) or len({(len(p[0]), len(p[1])) for p in pairs}) > 1: raise SystemExit(f"{n}: the table of its states is no list of different codes")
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


PIN = re.compile(r"(?<=[ \n])(\S+)\._\.ff\.([CDSRQ])(?=[ \n])")


def renamed(blif, to):
    """Other names for flip-flops; to: old -> new."""
    t = open(blif).read().replace("\\\n", " "); open(blif, "w").write(PIN.sub(lambda m: f"{to.get(m[1], m[1])}._.ff.{m[2]}", t))


class Side:
    """Bit-parallel simulation of the logic in front of a few flip-flops."""
    def __init__(self, blif):
        t = open(blif).read().replace("\\\n", " "); i = sys.intern; self.at = {}; self.inputs = re.search(r"^\.inputs (.*)$", t, re.M)[1].split()
        for m in NODE.finditer(t):
            w = [i(x) for x in m[1].split()]; self.at[w[-1]] = (*w[:-1], i(m[2]))

    def run(self, outs, value, full):
        v, open_ = {}, set(); stack = list(outs)
        while stack:
            n = stack[-1]
            if n in v: stack.pop(); continue
            g = self.at.get(n)
            if g is None: v[n] = value(n); continue
            todo = [x for x in g[:-1] if x not in v]
            if todo:
                if n in open_: raise SystemExit(f"a ring of gates without a register at {n}")
                open_.add(n); stack += todo; continue
            y = 0
            for row in g[-1].split("\n")[:-1]:                                         # one row of the table: all its inputs as asked
                a = full
                for x, c in zip(g[:-1], row): a &= v[x] if c == "1" else full ^ v[x] if c == "0" else full
                y |= a
            v[n] = y; stack.pop()
        return v

    def known(self, outs, value, dark, full):
        """The same with a third value: the nets in dark may hold anything. Returns for each net the patterns in which it is 1 whatever they hold, and those in which it is 0."""
        v, open_, stack = {}, set(), list(outs)
        while stack:
            n = stack[-1]
            if n in v: stack.pop(); continue
            g = self.at.get(n)
            if g is None: x = value(n); v[n] = (0, 0) if n in dark else (x, full ^ x); continue
            todo = [x for x in g[:-1] if x not in v]
            if todo:
                if n in open_: raise SystemExit(f"a ring of gates without a register at {n}")
                open_.add(n); stack += todo; continue
            sure = may = 0
            for row in g[-1].split("\n")[:-1]:
                a = b = full
                for x, c in zip(g[:-1], row):
                    if c in "01": yes, no = v[x] if c == "1" else v[x][::-1]; a &= yes; b &= full ^ no
                sure |= a; may |= b
            v[n] = sure, full ^ may; stack.pop()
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


def twins(side, left, bits=2048, among=None):
    """Flip-flops that always get the same as another one of the same side: their next value as a function of the own one, compared with everybody else's (or with those of among)."""
    full = (1 << bits) - 1; lone = set(left); others = [n[:-7] for n in side.inputs if n.endswith("._.ff.Q") and n[:-7] not in lone and (among is None or n[:-7] in among)]; out = {}
    value = lambda own: lambda net: own if own is not None and net[:-7] in lone else noise("twin " + net, bits)
    low, high = (side.run([p for n in left for p in pins(n)], value(x), full) for x in (0, full)); v = side.run([p for n in others for p in pins(n)], value(None), full); same = collections.defaultdict(list)
    for x in others: same[tuple(v[p] for p in pins(x, "CSR"))].append((x, value(None)(f"{x}._.ff.Q"), v[f"{x}._.ff.D"]))
    for n in left:
        d0, d1 = low[f"{n}._.ff.D"], high[f"{n}._.ff.D"]; x = next((x for x, q, d in same[tuple(low[p] for p in pins(n, "CSR"))] if d == q & d1 | (full ^ q) & d0), None)
        if x: out[n] = x
    return out


def in_step(side, pairs, bits=2048):
    """pairs: registers of the netlist -> another one there that the reader of the RTL has read as one with it (the same signals behind the same register, in four ports). They may depend on each other, bit by bit, so all pairs are
    assumed at once, until every one that is left gets the same next value, clock and reset as its partner. This only proposes, the comparison proves it."""
    full = (1 << bits) - 1; pairs = dict(pairs)
    while pairs:
        value = lambda net: noise("step " + (pairs.get(net[:-7], net[:-7]) + "._.ff.Q" if net.endswith("._.ff.Q") else net), bits)
        v = side.run([p for n, x in pairs.items() for r in (n, x) for p in pins(r)], value, full); good = {n: x for n, x in pairs.items() if all(v[p] == v[q] for p, q in zip(pins(n), pins(x)))}
        if len(good) == len(pairs): break
        pairs = good
    return pairs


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


def never_set(side, left, bits=2048):
    """Flip-flops that nothing ever sets: no reset, and a clock that stands still, or a next value that hangs in every pattern on what they, or others of left that nothing sets, woke up with. One that keeps its value, a counter without a reset, two in a ring.
    They are no constants and no copies: two that woke up different stay different for ever."""
    full, left = (1 << bits) - 1, set(left)
    while left:
        v = side.known([p for n in left for p in pins(n)], lambda net: noise("set " + net, bits), {f"{n}._.ff.Q" for n in left}, full)
        dark = {n for n in left if not (any(v[f"{n}._.ff.D"]) and all(v[f"{n}._.ff.C"]) or v[f"{n}._.ff.S"][1] or v[f"{n}._.ff.R"][1])}
        if dark == left: break
        left = dark                                                                     # those that are set may set others
    return left


# What was found out about flip-flops that only one side has, as changes of both networks. Each is an assumption for the present state and something to be
# proved for the next one: the side that has the flip-flop computes its next value, the other side says what it has to be.
def equal(copies): return [lambda f: edit(f, [wire(f"{x}._.ff.Q", f"{n}._.ff.Q") for n, x in copies.items()], [f"{n}._.ff.Q" for n in copies]),
                           lambda f: edit(f, [wire(a, b) for n, x in copies.items() for a, b in zip(pins(x), pins(n))], outputs=[p for n in copies for p in pins(n)])]


def fixed_at(values): return [lambda f: edit(f, [table_of([], f"{n}._.ff.Q", ["1"] * c) for n, c in values.items()], [p for n, c in values.items() for p in pins(n, "QCS" if c else "QCR")]),
                              lambda f: edit(f, [table_of([], f"{n}._.ff.D", ["1"] * c) + table_of([], f"{n}._.ff.{'R' if c else 'S'}", ["1"]) for n, c in values.items()], outputs=[p for n, c in values.items() for p in pins(n, "DR" if c else "DS")])]


def stand_ins(side, gone, common, bits=2048):
    """gone: registers that only the RTL has and that never change, with their value. Those with a name on both sides that always get the same as one of them and have an asynchronous reset: before a reset that comes with the clock, nobody knows what they hold."""
    of = {y: gone[x] for x, y in twins(side, list(gone), among=common).items()}; v = side.run([f"{y}._.ff.{'S' if c else 'R'}" for y, c in of.items()], lambda net: noise("reset " + net, bits), (1 << bits) - 1)
    return {y: c for y, c in of.items() if v[f"{y}._.ff.{'S' if c else 'R'}"] != (1 << bits) - 1}


def held_at(values):
    """Registers with a name on both sides that never leave the value of their reset. The synthesis may use one of them in place of another one that it has thrown away: port_addr[0] for port_addr[1], both 0 for ever.
    Assumed on both sides for the present state, proved for the next one on the side of the RTL: it gets the same value again, and no reset gives another one (output <name>.stays). What the netlist gives it is compared with the RTL as for every register."""
    at = [table_of([], f"{n}._.ff.Q", ["1"] * c) for n, c in values.items()]; gone, new = [f"{n}._.ff.Q" for n in values], [f"{n}.stays" for n in values]
    return [lambda f: edit(f, at + [table_of([f"{n}._.ff.D", f"{n}._.ff.{'R' if c else 'S'}"], f"{n}.stays", ["11" if c else "01"]) for n, c in values.items()], gone, outputs=new), lambda f: edit(f, at + [table_of([], x, ["1"]) for x in new], gone, outputs=new)]


def gate(netlist, top, boxes, libs, names, tmp, blif):
    """The netlist: flip-flops under the names of the RTL, the clock gates in front of them as enables."""
    lec.one_driver(netlist, top, libs, f"{tmp}/flat.check")
    yosys(tmp, "flat", "\n".join([*(re.sub(r"^read_liberty (?!-lib)", "read_liberty -lib ", l) for l in libs), f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "setattr -unset keep *", "flatten", "opt_clean", f"write_verilog -noattr {tmp}/flat.v"]))      # registers that nothing reads go here: one of them must not take the name of a register of the RTL that others need
    text = open(f"{tmp}/flat.v").read(); gates = {}; found = []
    for m in lec.CELL.finditer(text):
        if m[1].startswith("ICG"): p = collections.defaultdict(str, lec.PIN.findall(m[3])); gates[p["GCLK"].strip()] = tuple(p[k].strip() or "1'hx" for k in ("CLK", "ENA", "SE"))         # nothing at a pin: any value
    seen, lost, out, at, used, odd = {}, [], [], 0, set(), []

    def clock(c):
        """The clock behind all gates and the enables on the way."""
        en, way = [], set()
        while c in gates:
            if c in way: return "1'hx", "1'b1"                                         # a clock gate behind itself
            # The terminating whitespace of an escaped Verilog name was
            # stripped on read. Put it back before the closing parenthesis.
            way.add(c); used.add(c); c, e, s = gates[c]; en.append(e if s == "1'h0" or s == "1'b0" else f"({e} | {s} )")
        return c, " & ".join(en) or "1'b1"
    plain = lambda m: re.sub(r"\$_[A-Z]+_[PN01]+_$", "", m[2].lstrip("\\")).replace("/", "."); flops = [m for m in lec.CELL.finditer(text) if m[1].startswith("DFF")]; called = {}
    for m in sorted(flops, key=lambda m: names.get(plain(m)) != plain(m)):              # first those that have the very name of a cell of the RTL: a register that is always equal to another one may be read there as one with it, and have both names
        n = plain(m); g = names.get(n)
        if g is None or g in seen: lost.append(n); g = n                              # a bit of a recoded state, one of two that are one in the RTL as it was read, or a difference
        if g in seen: sys.exit(f"two flip-flops of the netlist have the name {g}")
        seen[g] = n; called[m.start()] = g
    for m in flops:
        g = called[m.start()]; pins = dict(lec.PIN.findall(m[3])); c, e = clock(pins["CLK"].strip()); pins["CLK"] = c + " "
        if m[1].startswith("DFFL") and e != "1'b1": odd.append(g)                     # the clock gate has taken the enable at the rising edge, half a cycle before
        out += [text[at:m.start()], f"  {m[1]} \\{g}._ ({', '.join(f'.{k}({v} )' for k, v in pins.items())}, .E({e} ));\n"]; at = m.end()
    open(f"{tmp}/net.v", "w").write("".join(out) + text[at:]); open(f"{tmp}/kit.v", "w").write(FF + KIT)
    logic = [l for l in libs if "SEQ" not in l]; icg = [l for l in libs if "SEQ" in l]            # a clock gate that is left (in the RTL itself) stays a black box
    yosys(tmp, "gate", "\n".join([*logic, *icg, f"delete DFF*", f"read_verilog -overwrite {tmp}/kit.v", f"read_verilog {tmp}/net.v", f"hierarchy -check -top {top}", "flatten", "opt_clean", cut(top, boxes, blif, "techmap", netlist=True)])); lec.open_pins(blif)
    return seen, lost, len(gates), len(used), odd


def main(rtlil, netlist, top, report, faults=os.environ.get("LEC_FAULTS", "2"), seed="1", again=os.environ.get("LEC_AGAIN") == "1"):
    """again: the second look, when functions differ: state machines whose bits stand in another order, and registers that never change and stand in the netlist for another one that is gone. It assumes nothing that is
    not proved as well, and the report then says what the first look has found (first_look). LEC_AGAIN=1 begins with it."""
    t0 = time.time(); tmp = os.environ.get("KEEP_TMP") or tempfile.mkdtemp(); libs = lec.libraries(tmp); boxes = sorted(set(re.findall(r"^\s*(ram2p_\w+|%s)\s" % "|".join(os.environ.get("MACROS", "").split() or ["no_macros"]), open(netlist).read(), re.M)))
    names, cells, shapes = gold(rtlil, top, boxes, tmp, libs); print(f"{time.time() - t0:.0f} s  RTL: {len(cells)} flip-flops, black boxes {boxes}", flush=True)
    try: seen, lost, gates, used, odd = gate(netlist, top, boxes, libs, names, tmp, f"{tmp}/gate.blif")
    except lec.Refused as e: lec.refused(str(e), rtlil, netlist, report)
    missing = sorted(cells - set(seen))
    # a signal with bits that the RTL does not have: a state machine with another code
    signal = lambda n: re.sub(r"\[\d+\]$", "", n); machines = codes(rtlil, top, sorted({signal(n) for n in lost}), tmp, {signal(n) for n in cells if n in seen} if again else ()) if lost or again else {}; coded = lambda n: signal(n) in machines
    for n, pairs in machines.items(): print(f"{n}: {len(pairs)} states, {len(pairs[0][0])} bits in the RTL, {len(pairs[0][1])} in the netlist", flush=True)
    bits = {f"{n}[{j}]" for n, p in machines.items() for j in range(len(p[0][1]))}; lost = [n for n in lost if n not in bits]; missing = [n for n in missing if not coded(n)] + sorted(bits - set(seen))
    # What was found out is written into both networks; the steps for the netlist's one are kept for the netlists with planted faults
    a, b, steps, gold_steps = f"{tmp}/gold.blif", f"{tmp}/gate.blif", [], []

    def both(for_a, for_b):
        if for_a: for_a(a); gold_steps.append(for_a)
        for_b(b); steps.append(for_b)
    if machines: both(lambda f: recoded(f, machines, True), lambda f: recoded(f, machines, False))
    side = Side(a) if machines else None; wild = [n for n in machines if side.run([f"{n}.no_reset"], lambda x: noise(x, 256), (1 << 256) - 1)[f"{n}.no_reset"] == (1 << 256) - 1]      # nothing proves that these ever come into one of their states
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
    stay, common = {}, {n for n in cells if n in seen and not coded(n)}
    side = Side(b) if lost else None; there = {n[:-7] for n in side.inputs if n.endswith("._.ff.Q")} if lost else (); dark = never_set(side, lost) if lost else set()
    some = in_step(side, {n: names[n.lstrip("?")] for n in lost if n not in dark and names.get(n.lstrip("?")) in there}) if lost else {}
    if some:
        here, on_the_other = equal(some); both(on_the_other, here); lost[:] = [n for n in lost if n not in some]; found["copies_in_the_netlist"] = {n.lstrip("?"): x for n, x in some.items()}
        print(f"{len(some)} registers of the netlist always hold the same as another one, with which the RTL was read as one: {str(found['copies_in_the_netlist'])[:200]}", flush=True)
    for name, left, mine in (("netlist", lost, b), ("rtl", missing, a)):
        while left:
            if name == "netlist": dark = never_set(Side(mine), left)
            pool = live(mine, left) if name == "rtl" else [n for n in left if n not in dark]; grew = False
            for what, find, change in (("constant", constants, fixed_at), ("copies", twins, equal)):
                if not pool: continue
                some = find(Side(mine), pool); stay.update(stand_ins(Side(a), some, common) if again and some and what == "constant" and name == "rtl" else {}); pool[:] = [n for n in pool if n not in some]; left[:] = [n for n in left if n not in some]
                if some:
                    grew = True; here, there = change(some)
                    found.setdefault(f"{what}_in_the_{name}", {}).update({n.lstrip("?"): x for n, x in some.items()})
                    print(f"only in the {name}, {what}: {str({n.lstrip('?'): x for n, x in some.items()})[:300]}", flush=True)
                    both(*((there, here) if mine == b else (here, there)))
            if not grew: break
    if dark and lost: found["set_by_nothing_in_the_netlist"] = sorted(n.lstrip("?") for n in dark)[:50]; print(f"only in the netlist, and nothing ever sets them: {str(found['set_by_nothing_in_the_netlist'])[:300]}", flush=True)
    if stay: found["constant_on_both_sides"] = stay; print(f"on both sides, constant: {str(stay)[:300]}", flush=True); both(*held_at(stay))
    edit(a, gone=[p for n in missing for p in pins(n)]); lost = [n.lstrip("?") for n in lost]
    print(f"{time.time() - t0:.0f} s  netlist: {len(seen)} flip-flops, {len(lost)} not in the RTL {lost[:6]}, {len(missing)} only in the RTL {missing[:6]}; {used} of {gates} clock gates resolved", flush=True)
    stones = []

    def stone():
        """The RTL after "alumacc", with everything that was found out about its flip-flops."""
        if not stones:
            f = f"{tmp}/stone.blif"; yosys(tmp, "stone", f"read_rtlil {tmp}/gold.il\n{cut(top, boxes, f, 'alumacc' + chr(10) + 'techmap')}"); [step(f) for step in gold_steps]; edit(f, gone=[p for n in missing for p in pins(n)]); stones.append(f)
            print(f"{time.time() - t0:.0f} s  functions left open: the RTL after alumacc as a stepping stone", flush=True)
        return stones[0]
    same, why = lec.cec(a, b, stone=stone); how = lec.how; i, o = lec.ends(b)
    if odd and same: same, why = None, f"{len(odd)} flip-flops on the falling edge behind a clock gate, whose enable counts half a cycle earlier; not modelled: {odd[:6]}"
    trust_more = lec.copies_on_trust() + ([f"that {' '.join(wild)} (another code, no asynchronous reset) once stands in one of its states"] if wild else [])
    alone = [n for k in ("constant", "copies") for n in found.get(f"{k}_in_the_netlist", {})]; products = {s: multiplier(s, tmp) for s in shapes} if same else dict.fromkeys(shapes); many = {v: sum(k for s, k in shapes.items() if products[s] is v) for v in (True, False, None)}
    if same and many[False]: same, why = None, f"Yosys' passes alumacc and maccmap do not make the product out of {many[False]} multipliers of the RTL, and the synthesis uses them as well"
    trust = TRUST + ([f"yosys' passes alumacc and maccmap for {many[None]} of the {sum(shapes.values())} multipliers of the RTL"] if many[None] else []) + lec.TRUST + trust_more + ([f"the value of {len(alone)} flip-flops that only the netlist has, from their reset or first write on: {' '.join(alone[:20])}"] if alone else [])
    res = dict(rtl=os.path.basename(rtlil), netlist=os.path.basename(netlist), equal=same, difference=why, decided_by=f"{how}; on trust: {', '.join(trust)}", programs=lec.programs(), compared_functions=len(o), free_inputs=len(i), registers=len(seen), clock_gates=gates, state_machines={n: len(p) for n, p in machines.items()}, multipliers=dict(in_the_rtl=sum(shapes.values()), proved_for_all_operands=many[True]), **found,
               only_in_the_netlist=lost[:50], only_in_the_rtl=missing[:50], removed=[len(lost), len(missing)], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, faults=[])
    if isinstance(again, str): res["first_look"] = again
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1200], flush=True)
    if same is False and not again:                                                     # the report of the first look stands, whatever becomes of the second one
        print(f"{time.time() - t0:.0f} s  {why[:300]}\nonce more, with state machines whose bits stand in another order and registers that never change", flush=True); side = None; return main(rtlil, netlist, top, report, faults, seed, why[:600] or True)

    def compare(bad):
        """The netlist with a planted fault against the RTL as it was read, in the same way as the netlist itself."""
        f = f"{tmp}/bad.v"; open(f, "w").write(bad); gate(f, top, boxes, libs, names, tmp, f"{tmp}/bad.blif"); [step(f"{tmp}/bad.blif") for step in steps]; return lec.cec(a, f"{tmp}/bad.blif", stone=stone)
    lec.faults_in(open(netlist).read(), faults if same else 0, seed, libs, res, report, compare); res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
