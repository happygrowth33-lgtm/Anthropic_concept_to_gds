#!/usr/bin/env python3
"""Test of the proof scripts themselves (flow/lec.py, flow/lec_rtl.py): small circuits that differ, in all the ways that were once called equal, and equal ones that they must still prove.

  test_lec.py [<lec.py>]      in the container of OpenROAD-flow-scripts, about a minute on a free processor; without an argument the lec.py in the same folder. The lec_rtl.py beside it is tried, too.
Every line says what the script has to answer: True (proved equal), False (differs), None (open: the layout is not accepted); "not True": either of the last two, or no report. Real abc and yosys everywhere; where a
disk is full, a program is killed or the machine is slow, a small script stands in front of the real program and does just that. Ends with 1 when one line is wrong."""
import collections
import contextlib
import glob
import gzip
import importlib.util
import io
import itertools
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
PATH = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "lec.py"))
sys.path.insert(0, os.path.dirname(PATH)); spec = importlib.util.spec_from_file_location("lec", PATH); L = importlib.util.module_from_spec(spec); sys.modules["lec"] = L; spec.loader.exec_module(L)
import lec_rtl as R         # noqa: E402  the one beside it
L.MANY = 9999               # tries every function here
work, look, cases = (getattr(L, x, 0) for x in ("WORK", "LOOK", "CASES")); L.WORK = L.LOOK = 0; L.CASES = -1         # sections 1 to 6: no tables, random values and cases of the script's own, so that diagrams and solver have to decide
W = tempfile.mkdtemp(); REAL, TOOLS = L.solver, L.TOOLS; wrong, lines, START = [], 0, time.time()


class Net:
    """A small network of tables, saved as blif."""
    def __init__(self, ins): self.ins, self.outs, self.nodes = list(ins), [], []
    def node(self, ins, rows, out=None): out = out or f"n{len(self.nodes)}"; self.nodes.append((list(ins), out, list(rows))); return out
    def and_(self, *x): return self.node(x, ["1" * len(x) + " 1"])
    def or_(self, *x): return self.node(x, ["-" * i + "1" + "-" * (len(x) - 1 - i) + " 1" for i in range(len(x))])
    def xor(self, a, b): return self.node((a, b), ["10 1", "01 1"])
    def not_(self, a): return self.node((a,), ["0 1"])
    def const(self, v): return self.node((), ["1"] if v else [])
    def out(self, name, net): self.outs.append(name); self.node((net,), ["1 1"], name); return self

    def save(self, name):
        f = f"{W}/{name}.blif"; open(f, "w").write(f".model t\n.inputs {' '.join(self.ins)}\n.outputs {' '.join(self.outs)}\n" + "".join(f".names {' '.join([*i, o])}\n" + "".join(r + "\n" for r in rows) for i, o, rows in self.nodes) + ".end\n"); return f


def check(what, got, want, note=""):
    global lines
    lines += 1; ok = got is not True if want == "not True" else got == want; print(f"{'ok   ' if ok else 'WRONG'} {what:118s} {got!s:9.60}" + ("" if ok else f" and not {want}") + (f"  {note}" if note else ""), flush=True)
    if not ok: wrong.append(what)


def ask(a, b, f=None, **k):
    """What by_function() (or another one) says; a script that breaks down has not proved anything."""
    f = f or L.by_function
    try: return f(a.save("a"), b.save("b"), **k)
    except Exception as e: return type(e).__name__, str(e)[:80]


def in_front(abc, yosys='exec $REAL "$@"'):
    """Another yosys-abc, and another yosys: these scripts, which call the real one ($REAL)."""
    d = tempfile.mkdtemp(dir=W); L.TOOLS = d
    for name, script in (("yosys-abc", abc), ("yosys", yosys)): open(f"{d}/{name}", "w").write(f"#!/bin/bash\nREAL={TOOLS}/{name}\n{script}\n"); os.chmod(f"{d}/{name}", 0o755)
    return d


def as_before(): L.solver, L.TOOLS = REAL, TOOLS


def title(text): print(f"-- {text}  ({time.time() - START:.0f} s)", flush=True)


title("1. The table that abc writes for a diagram: of the ones or of the zeros, and empty when it has more than a million rows")


def parity(n, bad=False):
    x = [f"x{i}" for i in range(n)]; a, b = Net(x), Net(x); y, z = x[0], x[-1]
    for i in x[1:]: y = a.xor(y, i)
    for i in x[-2::-1]: z = b.not_(b.xor(b.not_(i), z))
    return a.out("y", y), b.out("y", b.or_(z, b.and_(*x[:6])) if bad else z)


def less(n, bad=False):
    p, q = [f"a{i}" for i in range(n)], [f"b{i}" for i in range(n)]; a, b = Net(p + q), Net(p + q); c = a.const(0)
    for u, v in zip(p, q): c = a.node((u, v, c), ["01- 1", "111 1", "001 1"])            # from the lowest bit up

    def split(lo, hi):                                                                     # less, equal: by halves
        if hi - lo == 1: return b.node((p[lo], q[lo]), ["01 1"]), b.node((p[lo], q[lo]), ["00 1", "11 1"])
        m = (lo + hi) // 2; (l0, e0), (l1, e1) = split(lo, m), split(m, hi); return b.or_(l1, b.and_(e1, l0)), b.and_(e1, e0)
    l, e = split(0, n); return a.out("y", c), b.out("y", b.or_(l, e) if bad else l)


a, b = Net("pqr"), Net("pqr"); check("p or q or r  =  0", ask(a.out("y", a.or_(*"pqr")), b.out("y", b.const(0)))[0], False)
for what, make in (("parity of 100 bits", lambda x: parity(100, x)), ("a < b with 60 bits", lambda x: less(60, x))):
    check(f"{what}, two circuits", ask(*make(False))[0], True); check(f"{what}, one gate added", ask(*make(True))[0], False)

title("2. Random functions, compared with their complete tables: by the diagram, by the solver alone (as if the diagram's time were over), case by case (without both), by the sweep")


def pick(net, f, ins, memo):
    """f (a set of rows) as a tree of multiplexers"""
    k = (len(ins), frozenset(f))
    if k not in memo:
        if not ins: memo[k] = net.const(() in f)
        else: lo, hi = (pick(net, {v[1:] for v in f if v[0] == x}, ins[1:], memo) for x in (0, 1)); memo[k] = lo if lo == hi else net.node((ins[0], lo, hi), ["01- 1", "1-1 1"])
    return memo[k]


for mode, seeds in (("diagram", range(2)), ("solver", range(3, 4)), *([("cases", range(4, 7))] if hasattr(L, "by_cases") else [])):
    L.CASES = cases if mode == "cases" else -1; count = {"called equal although they differ": 0, "called different although equal": 0, "open": 0, "right": 0}
    for seed in seeds:
        r = random.Random(seed); k = 4 + seed % 3; every = list(itertools.product((0, 1), repeat=k)); ins = [f"x{i}" for i in range(k)]; a, b = Net(ins), Net(ins); memo, truth = {}, {}
        for o in range(40):
            f = {v for v in every if r.random() < r.choice((.1, .5, .9))}; c = {i: r.randint(0, 1) for i in r.sample(range(k), r.randint(1, k))}; cube = {v for v in every if all(v[i] == x for i, x in c.items())}
            g = r.choice([f, f, f, f ^ {r.choice(every)}, f | cube, f - cube, set(), set(every), set(every) - f]); n = f"o{o:02d}"; truth[n] = f == g
            a.out(n, a.or_(*[a.node(ins, ["".join(map(str, v)) + " 1"]) for v in sorted(f)]) if f else a.const(0)); b.out(n, pick(b, g, ins, memo))
        # without the merging of equal gates every function goes the way that is to be tried
        L.solver = lambda c, *s: None if mode == "solver" and "collapse" in c or mode == "cases" and "&cone" in c else REAL(c.replace("&fraig -x -C 1000; ", ""), *s); same, why = ask(a, b); as_before(); said = set(re.findall(r"\bo\d\d\b", why)) if same is False else set()
        for n, t in truth.items(): count["open" if same is None else "right" if t == (n not in said) else "called different although equal" if t else "called equal although they differ"] += 1
    check(f"{sum(count.values())} random functions by the {mode}: wrong ones", sum(v for k, v in count.items() if k != "right"), 0, str({k: v for k, v in count.items() if v}))
L.CASES = -1


def jungle(r, ins, gates, outs, faults):
    """The same random network twice, the second time every gate built in another way; a few of its gates are another function there. And the outputs whose complete tables are equal."""
    n = len(ins); full = (1 << (1 << n)) - 1; a, b = Net(ins), Net(ins); have = [(x, x, *(2 * [sum(1 << i for i in range(1 << n) if i >> k & 1)])) for k, x in enumerate(ins)]; bad = set(r.sample(range(gates), faults))
    for g in range(gates):
        (p, q, s, t), (u, v, w, x) = r.sample(have[-40:], 2); kind = r.randrange(3); other = kind if g not in bad else (kind + 1) % 3
        one = {0: lambda: a.and_(p, u), 1: lambda: a.or_(p, u), 2: lambda: a.xor(p, u)}[kind](); two = {0: lambda: b.not_(b.or_(b.not_(q), b.not_(v))), 1: lambda: b.not_(b.and_(b.not_(q), b.not_(v))), 2: lambda: b.or_(b.and_(q, b.not_(v)), b.and_(b.not_(q), v))}[other]()
        have.append((one, two, *(f(m, n) for f, m, n in ((((lambda m, n: m & n), (lambda m, n: m | n), (lambda m, n: m ^ n))[k], *z) for k, z in ((kind, (s, w)), (other, (t, x)))))))
    same = []
    for k, (p, q, s, t) in enumerate(have[-outs:]): a.out(f"o{k:03d}", p); b.out(f"o{k:03d}", q); same += [k] if s == t else []
    return a, b, same


r = random.Random(8); bad = total = kept = differ = 0
for _ in range(8):
    a, b, same = jungle(r, [f"x{i}" for i in range(11)], 400, 150, 3); differ += 150 - len(same); left = L.sweep(f"miter -m {a.save('a')} {b.save('b')}", f"{W}/s.aig", 150) if hasattr(L, "sweep") else range(150); total += 150; bad += len(set(range(150)) - set(left) - set(same)); kept += len(set(left) & set(same))
check(f"{total} functions of random networks with planted faults by the sweep: called equal although they differ", bad, 0, f"{differ} differ; left for the next step although equal: {kept}")

title("3. Files that are cut off or left over")
a, b = Net("pqrstu"), Net("pqrstu"); pair = a.out("y", a.and_(*"pqrstu")), b.out("y", b.const(0))


def killed(c, *s):
    r = REAL(c, *s); f = re.search(r"write_blif (\S+)", c)
    if not f or not os.path.exists(f[1]): return r
    t = open(f[1]).read(); open(f[1], "w").write(t[:t.index("\n", t.index(".names")) + 1]); return None


L.solver = killed; check("p and .. u  =  0, abc killed while it writes the table of the diagram", ask(*pair)[0], False); as_before()
ins = [f"x{i}" for i in range(12)]; a, b = Net(ins), Net(ins)
for k in range(3040):                                                                      # the last 40 differ
    p, q = ins[k % 12], ins[k * 5 % 11]; a.out(f"o{k:04d}", a.and_(p, q)); b.out(f"o{k:04d}", b.not_(b.or_(b.not_(p), b.not_(q))) if k < 3000 else b.not_(b.and_(p, q)))
check("40 of 3040 functions differ", ask(a, b)[0], False)
in_front("trap '' XFSZ; ulimit -f 4; exec $REAL \"$@\""); check("the same, disk full after 4 KB of the network of the differences", ask(a, b)[0], None); as_before()
in_front("ulimit -f 4; exec $REAL \"$@\""); check("the same, abc killed after 4 KB of that network", ask(a, b)[0], None); as_before()
a, b = Net("pq"), Net("pq"); open(f"{W}/a_m.aig", "wb").write(b"aig 2 2 0 1 0\n0\n"); in_front("case \"$*\" in *miter*) exit 0;; esac; exec $REAL \"$@\"")
check("p and q  =  p or q, no network of this pair but one left by the pair before", ask(a.out("y", a.and_(*"pq")), b.out("y", b.or_(*"pq")))[0], None); as_before(); os.path.exists(f"{W}/a_m.aig") and os.remove(f"{W}/a_m.aig")

title("4. No answer is no proof")
a, b = Net("pq"), Net("pq"); pair = a.out("y", a.and_(*"pq")), b.out("y", b.or_(*"pq"))
for what, text in (("its time is over", None), ("it prints nothing", ""), ("it is undecided", "UNDECIDED      Time =     2.65 sec\n"), ("it breaks off", "** cmd error: aborting 'x'\nThe network is UNSATISFIABLE or not\n")):
    L.solver = lambda c, *s: text if "&cone" in c or "cec -T" in c else REAL(c.replace("&fraig -x -C 1000; ", ""), *s); check(f"p and q  =  p or q, abc: {what}", ask(*pair, f=L.cec)[0], None); as_before()

a, b = Net("pq"), Net("pq"); check("two netlists without an output", ask(a, b, f=L.cec)[0], "not True")

title("5. What the report says: the names of the functions that differ, and who has decided")
for order in ("zbm", "bmz"):
    a, b = Net("pq"), Net("pq"); a.outs, b.outs = list("zbm"), list(order)
    for net, z in ((a, "11 1"), (b, "10 1")): net.node("pq", [z], "z"); net.node("pq", ["1- 1", "-1 1"], "b"); net.node("pq", ["10 1", "01 1"], "m")
    check(f"only z differs, outputs in the order z b m and {' '.join(order)}", ask(a, b)[1], "1 functions differ: z")
L.solver = lambda c, *s: None if "collapse" in c else REAL(c.replace("&fraig -x -C 1000; ", ""), *s); x = parity(8); ask(*x); check("parity of 8 bits, the diagram's time is over: decided by", L.how, "sweep, 1 functions by the solver"); as_before()

if hasattr(L, "by_cases"):
    L.MANY = 0
    for bad in (False, True): L.solver = lambda c, *s: REAL(c.replace("&fraig -x -C 1000; ", ""), *s); got = ask(*parity(12, bad), f=L.cec)[0]; as_before(); check(f"more open functions than are tried one by one: the solver on everything at once decides, {'one gate added' if bad else 'two circuits'}", (got, L.how.endswith("then cec")), (not bad, True))
    L.MANY = 9999

title("6. A slow machine leaves nothing open: limits count the time of the processor")
L.solver = lambda c, *s: REAL(c.replace("&fraig -x -C 1000; ", ""), *s); in_front("case \"$*\" in *'&cone'*) sleep 3;; esac; exec $REAL \"$@\""); check("parity of 8 bits, abc waits 3 s for a processor, limit 2 s", ask(*parity(8), seconds=2)[0], True); as_before()

title("7. The script's own tables of all values of a few signals: random networks against their complete tables, products of selected operands")


def columns(n):
    """The n inputs of a complete table, each as one number with 2^n bits."""
    out = []
    for k in range(n):
        x = ((1 << (1 << k)) - 1) << (1 << k)
        for j in range(k + 1, n): x |= x << (1 << j)
        out.append(x)
    return out


def parity_tables(seed):
    """All output combinations before and after the parity cut, including
    inversions, dependent parities, constants and side uses of input bits."""
    rnd = random.Random(seed)
    gates, values = {}, [0] + columns(8)
    full = (1 << 256) - 1

    def read(x): return values[x >> 1] ^ (full if x & 1 else 0)

    def both(a, b):
        n = len(values)
        values.append(read(a) & read(b))
        gates[n] = (a, b)
        return 2 * n

    def parity(a, b): return both(both(a, b) ^ 1, both(b ^ 1, a ^ 1) ^ 1)

    terms = list(range(2, 18))
    for _ in range(32):
        a, b = rnd.choices(terms, k=2)
        terms.append(parity(a, b) ^ rnd.randrange(2))
    outs = [0, 1, 2, 3, parity(2, 3)] + terms[-6:]
    for _ in range(16):
        a, b = rnd.choices(terms[16:], k=2)
        outs.append(both(a, b) ^ rnd.randrange(2))
    path = f"{W}/cut.blif"
    if not L.parity_cut((outs, gates), list(range(len(outs))), path, minimum=1): return False
    side = R.Side(path)
    names = sorted(L.ends(path)[1])
    width = len(side.inputs)
    if width > 8 or len(names) != len(outs): return False
    after = side.run(names, dict(zip(side.inputs, columns(width))).get, (1 << (1 << width)) - 1)

    def rows(data, n): return {tuple((col >> r) & 1 for col in data) for r in range(1 << n)}
    return rows([read(o) for o in outs], 8) == rows([after[o] for o in names], width)


check("16 parity networks with inversions and shared inputs, all reachable output combinations preserved",
      all(parity_tables(i) for i in range(16)), True)


def product(p, q, bad=False):
    """y = one of two numbers with p bits, times one of two with q bits, in state 2; one of the numbers in state 1. Twice: the rows of the product added in another order, and the two states, which never come together, asked in the
    other order. bad: the second is wrong for one pair of operands."""
    ins = [f"{x}{i}" for x, n in (("a", p), ("b", p), ("c", q), ("d", q)) for i in range(n)] + ["sel", "s1", "s0"]; both = Net(ins), Net(ins); a, b = both
    for n in both:
        x, y = ([n.node(("sel", f"{v}{i}", f"{w}{i}"), ["01- 1", "1-1 1"]) for i in range(k)] for v, w, k in (("a", "b", p), ("c", "d", q))); one, two = n.node(("s1", "s0"), ["01 1"]), n.node(("s1", "s0"), ["10 1"]); s = [n.const(0)] * (p + q)
        for j, (row, bit) in enumerate([(x, z) for z in y] if n is a else reversed([(y, z) for z in x])):
            j = j if n is a else p - 1 - j; carry = n.const(0)
            for i in range(j, p + q):
                u = n.and_(row[i - j], bit) if i - j < len(row) else n.const(0); s[i], carry = n.node((s[i], u, carry), ["100 1", "010 1", "001 1", "111 1"]), n.node((s[i], u, carry), ["11- 1", "1-1 1", "-11 1"])
        hit = n.node((*x, *y), ["10110011"[:p] + "01101001"[:q] + " 1"]) if bad and n is b else n.const(0)
        for i in range(p + q):
            u = n.xor(s[i], hit) if i == p + 2 else s[i]; v = x[i] if i < p else n.const(0); n.out(f"y{i:02d}", n.node((one, two, u, v), ["1--1 1", "011- 1"] if n is a else ["-11- 1", "10-1 1"]))
    return both


if hasattr(L, "never"):
    rows = L.ROWS; L.WORK, L.LOOK, L.CASES = work, look, cases; r = random.Random(9); split = other = 0; wrong_, open_, total, true = 0, 0, 0, 0
    for L.ROWS, most, again in ((18, 28, 2), (3, 28, 2), (3, 7, 2), (2, 5, 2), (2, 3, 0)):                            # tables cut into pieces of 8 or 4 rows; with fewer signals than the 9 inputs nothing false may be proved, but not everything is
        a, b, same = jungle(r, [f"x{i}" for i in range(9)], 300, 100, 3); REAL(f"miter -m {a.save('a')} {b.save('b')}; strash; &get -n; &write {W}/t.aig", 60); outs, gates = L.network(f"{W}/t.aig"); full = (1 << 512) - 1; v = dict(enumerate([0, *columns(9)]))
        for n, (x, y) in sorted(gates.items()): v[n] = (v[x >> 1] ^ full * (x & 1)) & (v[y >> 1] ^ full * (y & 1))
        for k, s in enumerate(outs): wrong_ += (not v[s >> 1] ^ full * (s & 1)) != (k in same)                                # the network is read as it was written
        for s in [[s] for s in outs if s][:50] + [[2 * n + r.randint(0, 1) for n in r.sample(sorted(gates), r.randint(2, 3))] for _ in range(40)]:
            z = full
            for x in s: z &= v[x >> 1] ^ full * (x & 1)
            said = L.never(gates, s, [1 << 30], most, again); total += 1; true += not z; wrong_ += said is True and z > 0; open_ += said is not True and not z and most == 28
        for s, few in [(s, r.randint(6, 9)) for s in r.sample(outs, 8)] + [(2 * n + r.randint(0, 1), r.randint(0, 9)) for n in sorted(gates)[:120:8]]: other += L.by_cases(gates, s, most=few) != (not v[s >> 1] ^ full * (s & 1)); split += 1
    check(f"{total} times one, two or three signals of random networks, {true} times never 1 together: proved although it is wrong, not proved with all inputs", (wrong_, open_), (0, 0)); L.ROWS = rows; check(f"{split} signals of random networks case by case, with tables for 0 to 9 of the 9 inputs: wrong answers", other, 0)
    got = ask(*product(8, 8)); check("8 times 8 bits, operands and result selected, two circuits", (got[0], "tables of all values" in L.how), (True, True), L.how); check("   the same, wrong for one pair of operands", ask(*product(8, 8, True))[0], False)

title("8. Nets that nothing drives: abc takes them for a 0, in a circuit they can have any value; and nets with two drivers")
for what, node, want in (("p and floating net  =  0", lambda n: n.node(("p", "t"), ["11 1"], "y"), False), ("y without a driver  =  0", lambda n: None, False), ("0 and floating net  =  0", lambda n: n.node((n.const(0), "t"), ["11 1"], "y"), True), ("floating net and its inverse  =  0", lambda n: n.node(("t", n.not_("t")), ["11 1"], "y"), False),
                         ("y driven twice, once by a 0  =  0", lambda n: (n.node((), [], "y"), n.and_(*"pq"), n.node("pq", ["11 1"], "y")), "not True"), ("the input p driven by a gate as well", lambda n: (n.node((), [], "y"), n.node("q", ["1 1"], "p")), "not True")):
    a, b = Net("pq"), Net("pq"); a.out("y", a.const(0)); b.outs = ["y"]; node(b); [n.out("x", n.and_(*"pq")) for n in (a, b)]; check(what, ask(a, b, f=L.cec)[0], want)

title("9. Copies of clock gates and registers in the second netlist, by their names: right ones, and ones that are no copies")


def gated(copies=(), **change):
    """Two clock gates cg (enable e) and x_s1 (enable e and p), a register behind each, whose data are p or q and p xor q. copies: name -> original of the gates and registers that are there as well; change: another net at a pin.
    A register r is behind the copy that is named after it in change["clock"]"""
    primary = change.pop("primary", "cg")
    copies = dict(copies); gates, regs = {primary: "e", "x_s1": "ep"}, {"r": (primary, "por"), "s": ("x_s1", "xor")}; clock = change.pop("clock", {}); drop = change.pop("drop", ())
    cells = {**{g: ("gate", g) for g in gates}, **{r: ("reg", r) for r in regs}, **{c: ("gate" if o in gates else "reg", o) for c, o in copies.items()}}; cells = {n: k for n, k in cells.items() if n not in drop}
    n = Net(["clk", "e", "p", "q"] + [f"{c}.{'GCLK' if k == 'gate' else 'QN'}" for c, (k, _) in cells.items()]); n.out("w0", n.and_("e", "p")); net = {"ep": "w0", "por": n.or_("p", "q"), "xor": n.xor("p", "q"), "e": "e", "clk": "clk", "p": "p", "0": n.const(0)}; n.outs = []
    for c, (k, o) in cells.items():
        pins = {"CLK": "clk", "ENA": gates.get(o), "SE": "0"} if k == "gate" else {"CLK": f"{clock.get(c, regs[o][0])}.GCLK", "D": regs[o][1]}
        for p, x in pins.items(): x = change.get(f"{c}.{p}".replace(".", "__"), x); n.outs.append(f"{c}.{p}"); x and n.node((net.get(x, x),), ["1 1"], f"{c}.{p}")
    out = [c for c in cells if cells[c][0] == "reg"]; n.out("y", n.or_(*[n.not_(f"{c}.QN") for c in out if cells[c][1] == "r"])); return n.out("z", n.or_(*[n.not_(f"{c}.QN") for c in out if cells[c][1] == "s"]))


scope = "u_rd.lane[0].u_c."
source = scope + "_83_"
copy_name = scope + "splitgate_" + source + "_1712"
for label, clone, changes, expected in (
        ("hierarchical clock gate copy", copy_name, {}, True),
        ("hierarchical copy with another enable", copy_name, {"ENA": "ep"}, False),
        ("hierarchical copy on another clock", copy_name, {"CLK": "p"}, False),
        ("copy placed in another lane", copy_name.replace("[0]", "[1]", 1), {}, False)):
    pins = {(clone + "." + pin).replace(".", "__"): value for pin, value in changes.items()}
    other = gated({clone: source}, primary=source, clock={"r": clone}, **pins)
    check(label, ask(gated(primary=source), other, f=L.cec)[0], expected)

one = gated(); three = {"cg_s1": "cg", "splitgate_cg_7": "cg", "clone_4_cg": "cg", "splitgate_clone_4_cg_12": "cg"}
for what, two, want in (
        ("four copies of a clock gate under all names, a register behind one of them", gated(three, clock={"r": "splitgate_clone_4_cg_12"}), True),
        ("the same, one copy with another enable", gated(three, clone_4_cg__ENA="ep", clock={"r": "cg_s1"}), False),
        ("the same, one copy whose test pin hangs on nothing", gated(three, cg_s1__SE=""), False),
        ("the same, one copy on another clock", gated(three, splitgate_cg_7__CLK="p"), False),
        ("a copy of the copy x_s1, which is a gate of its own in the first netlist", gated({"x_s1_s2": "x_s1"}, clock={"s": "x_s1_s2"}), True),
        ("the same, but with the enable of the gate cg", gated({"x_s1_s2": "x_s1"}, x_s1_s2__ENA="e", clock={"s": "x_s1_s2"}), False),
        ("a register behind the copy of another clock gate", gated(three, clock={"s": "cg_s1"}), False),
        ("a copy of a gate that the first netlist does not have", gated({"cg7_s1": "cg"}), False),
        ("only the copy is left, the gate itself is gone", gated({"cg_s1": "cg"}, drop=("cg",), clock={"r": "cg_s1"}), False),
        ("a copied register, behind a copied clock gate", gated({"clone_1_r": "r", **three}, clock={"clone_1_r": "cg_s1"}), True),
        ("a copied register that gets other data", gated({"clone_1_r": "r"}, clone_1_r__D="xor"), False),
        ("a copied register behind another clock gate", gated({"clone_1_r": "r"}, clock={"clone_1_r": "x_s1"}), False),
        ("two clock gates have changed their enables", gated(cg__ENA="ep", x_s1__ENA="e"), False)):
    check(what, ask(one, two, f=L.cec)[0], want)
    if "copied register, behind" in what and hasattr(L, "copies_on_trust"): check("   the report names it, for the time before its first write", L.copies_on_trust(), ["the value of 1 copied registers, from their reset or first write on"])

title("10. The rule for the stepping stone: RTL = netlist, or RTL = stone and stone = netlist")
if hasattr(L, "stepping"):
    a, b = parity(12); sweep, done = L.sweep, []; L.LOOK, L.CASES = 0, -1
    for open_, want in (((0,), None), ((0, 1), None), ((0, 2), None), ((0, 1, 2), None), ((1, 2), True), ((), True), ((1,), True)):
        L.sweep = lambda c, m, n: (done.append(n), [0] if n == 1 else list(open_))[1]; L.solver = lambda c, *s: None; read, L.network = getattr(L, "network", None), lambda f: ([1] * 9, {}); c = a.save("c"); got = ask(a, b, stone=lambda: c)[0]; L.sweep, L.network = sweep, read; as_before()
        check(f"left open: {', '.join(('RTL = netlist', 'RTL = stone', 'stone = netlist')[k] for k in open_) or 'nothing'}", True if open_ == (0,) and got is True else got, True if open_ == (0,) else want)
    L.LOOK, L.CASES = look, cases
    # the stone has the fault of the netlist, or one of its own, or lacks the output; without a decision by the other steps nothing may be proved
    for what, stone, equal in (("the fault of the netlist", lambda: parity(12, True)[1], False), ("no fault, only the netlist has one", lambda: parity(12)[0], False), ("a fault, the netlist has none", lambda: parity(12, True)[1], True), ("another output only", lambda: Net([f"x{i}" for i in range(12)]).out("other", "x0"), True)):
        a, b = parity(12, not equal); c = stone().save("c"); check(f"parity of 12 bits; the stone has {what}", ask(a, b, stone=lambda: c)[0], equal)
        L.solver = lambda c, *s: None if "&cone" in c else REAL(c, *s); got = ask(a, b, stone=lambda: c)[0]; as_before(); check("   the same, no answer from diagrams and solver", got, "not True" if not equal else got if got in (True, None) else "True or None")

# ---- from here on whole runs of the two scripts, on netlists of the kit. Yosys reads only the few cells that they need
KEEP = "INVx1 BUFx2 NAND2x1 NOR2x1 AND2x2 OR2x2 XOR2x1 XNOR2x1 AOI21x1 OAI21x1 AO21x1 OA21x2 NAND3x1 NOR3x1 AO22x1 OA22x2 AOI22x1 OAI22x1 TIEHIx1 TIELOx1 DFFHQNx1 DFFHQNx3 DFFLQNx1 DFFASRHQNx1 ICGx1 ICGx4".split(); os.makedirs(W + "/lib"); SEQ = open(glob.glob(L.LIB + "_SEQ_RVT_TT_*.lib")[0]).read()
for f in glob.glob(L.LIB + "_*_RVT_TT_*.lib*"):
    zipped = f.endswith(".gz"); t = (gzip.open(f, "rt") if zipped else open(f)).read(); head, *cells = re.split(r"\n(?=[ \t]*cell\s*\()", t); t = "\n".join([head] + [c for c in cells if c.split("(", 1)[1].split(")")[0].strip().strip('"').removesuffix("_ASAP7_75t_R") in KEEP]); t += "\n}" * (t.count("{") - t.count("}"))
    (gzip.open(f"{W}/lib/{os.path.basename(f)}", "wt") if zipped else open(f"{W}/lib/{os.path.basename(f)}", "w")).write(t + "\n")
L.LIB = f"{W}/lib/{os.path.basename(L.LIB)}"
# two memories with the same pins, and one whose Liberty file has its supplies as input pins, as those of our own macros do
open(W + "/ram.lib", "w").write("library (ram) {\n type (b2) { base_type : array; data_type : bit; bit_width : 2; bit_from : 1; bit_to : 0; }\n" + "".join(f" cell (ram2p_{n}) {{\n  pin (CLK) {{ direction : input; clock : true; }}\n  pin (WE) {{ direction : input; }}\n  bus (A) {{ bus_type : b2; direction : input; }}\n  pin (Q) {{ direction : output; }}\n{'  pin (VDD) { direction : input; }' + chr(10) + '  pin (VSS) { direction : input; }' + chr(10) if n == '4x3' else ''} }}\n" for n in ("4x1", "4x2", "4x3")) + "}\n")
LIBRARIES = L.libraries; L.libraries = lambda tmp: LIBRARIES(tmp) + [f"{L.BOX}{W}/ram.lib"]


def run(script, *args, faults=0, programs=None):
    """The report of a whole run, or what it said when it ended without one."""
    f = f"{W}/report.json"; os.path.exists(f) and os.remove(f); L.TOOLS = programs or TOOLS; out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out): script.main(*args, "t", f, str(faults))
    except SystemExit as e: end = e.code
    except Exception as e: end = f"{type(e).__name__} {e}"
    L.TOOLS = TOOLS; return json.load(open(f)) if os.path.exists(f) else dict(equal="no report", difference=str(end)[:150], faults=[])


def save(name, text): open(f"{W}/{name}", "w").write(text); return f"{W}/{name}"


title("11. flow/lec.py on netlists of the kit: another kind of register or memory, pins that hang on nothing, nets with two drivers")
macro_only = """module t(clk, en, addr, q);
  input clk;
  input en;
  input [1:0] addr;
  output q;
  ram2p_4x1 mem (.CLK(clk), .WE(en), .A(addr), .Q(q));
endmodule
"""
macros = save("macro_only.v", macro_only)
tested = run(L, macros, macros, faults=2)
check("direct macro wiring is equivalent before injection", tested["equal"], True)
check("both injected faults in the direct macro wiring are detected", [f["found"] for f in tested["faults"]], [True, True])
for kind in ("constant", "open", "nets"):
    _, _, changed = L.plant(random.Random(1), macro_only, (kind,))
    check(f"macro-only {kind} changes a scalar load and preserves address and output pins",
          changed != macro_only and ".A(addr), .Q(q)" in changed, True)

HEAD = "module t(clk, en, a, b, y, z, w);\n input clk; wire clk; input en; wire en; input a; wire a; input b; wire b; output y; wire y; output z; wire z; output w; wire w; wire n; wire g; wire d; wire loose;\n"


def net(gate="ICGx1", se=".SE(1'h0)", ff="DFFHQNx1", data=".D(d)", ram="4x1", address=".A({a, b})", pins=".A(a), .B(b), .Y(d)", more=""):
    return HEAD + f" {gate}_ASAP7_75t_R c ({', '.join(x for x in ('.CLK(clk)', '.ENA(en)', '.GCLK(g)', se) if x)});\n AND2x2_ASAP7_75t_R u ({pins});\n {ff}_ASAP7_75t_R r ({', '.join(x for x in ('.CLK(g)', data, '.QN(n)') if x)});\n INVx1_ASAP7_75t_R i (.A(n), .Y(y));\n BUFx2_ASAP7_75t_R o (.A(a), .Y(z));\n ram2p_{ram} m ({', '.join(x for x in ('.CLK(clk)', '.WE(en)', address, '.Q(w)') if x)});\n{more}endmodule\n"


one = save("one.v", net()); zero = save("zero.v", net(data=".D(1'h0)")); ram0 = save("ram0.v", net(address=".A({a, 1'h0})"))
for what, first, two, want in (("the same", one, net(), True), ("larger clock gate and flip-flop", one, net(gate="ICGx4", ff="DFFHQNx3"), True), ("a flip-flop on the falling edge", one, net(ff="DFFLQNx1"), False), ("another memory with the same pins", one, net(ram="4x2"), False),
                               ("test pin of the clock gate empty instead of 0", one, net(se=".SE()"), "not True"), ("test pin of the clock gate missing instead of 0", one, net(se=""), "not True"), ("test pin of the clock gate undefined instead of 0", one, net(se=".SE(1'hx)"), "not True"),
                               ("data of the flip-flop empty instead of 0", zero, net(data=".D()"), "not True"), ("data of the flip-flop on a net without a driver instead of 0", zero, net(data=".D(loose)"), "not True"), ("one address bit of the memory on nothing instead of 0", ram0, net(address=".A({a, loose})"), "not True"), ("address of the memory missing", ram0, net(address=""), "not True"),
                               ("a second gate on the data net", one, net(more=" OR2x2_ASAP7_75t_R v (.A(a), .B(b), .Y(d));\n"), "not True"), ("the data net shorted to the input b", one, net(more=" assign d = b;\n"), "not True"), ("an input of the gate empty", one, net(pins=".A(a), .Y(d)"), "not True")):
    d = run(L, first, save("two.v", two)); check(what, d["equal"], want)

# a module that the synthesis keeps whole may hold registers that nobody reads; the layout tool takes them out (hbf_route, 26 December: 64 of them)
reg = lambda name, d, q, clock="clk": f" DFFHQNx1_ASAP7_75t_R {name} (.CLK({clock}), .D({d}), .QN({q}));\n"; chain = reg("u1", "a", "m1") + reg("u2", "m1", "m2"); gate2 = " ICGx1_ASAP7_75t_R c2 (.CLK(clk), .ENA(b), .SE(1'h0), .GCLK(g2));\n"
for what, first, two, want, number in (("two registers one behind the other that nothing reads are gone", net(more=chain), net(), True, 2), ("the same with the clock gate in front of them", net(more=gate2 + reg("u1", "a", "m1", "g2") + reg("u2", "m1", "m2", "g2")), net(), True, 3),
                                       ("only the last one is gone", net(more=chain), net(more=reg("u1", "a", "m1")), True, 1), ("a register that a gate reads is gone", net(more=reg("u1", "b", "m1"), pins=".A(a), .B(m1), .Y(d)"), net(), False, 0),
                                       ("a register is gone that another one reads, and a gate reads that one", net(more=chain, pins=".A(a), .B(m2), .Y(d)"), net(more=reg("u2", "a", "m2"), pins=".A(a), .B(m2), .Y(d)"), False, 0),
                                       ("a register that nothing reads has come", net(), net(more=reg("u1", "a", "m1")), "not True", 0), ("one is gone, and the data of another register have changed", net(more=chain), net(data=".D(b)"), False, 2)):
    d = run(L, save("one2.v", first), save("two.v", two)); check(what, d["equal"], want); check("   so many are named in the report", d.get("only_in_the_first_and_read_by_nothing", {}).get("number"), number)
# what reads a register does not have to be a gate; and a net that the register drives together with a gate reads the register as well: yosys writes the gate alone
pins_only = lambda clk="clk", address="{a, b}", more="", v="": HEAD.replace("w);\n", "w, v);\n", 1).replace("wire loose;", "wire loose; output v; wire v;") + f"{more} ram2p_4x1 m (.CLK({clk}), .WE(en), .A({address}), .Q(w));\n BUFx2_ASAP7_75t_R o (.A(a), .Y(z));\n BUFx2_ASAP7_75t_R o2 (.A(b), .Y(y));\n{v or ' BUFx2_ASAP7_75t_R o3 (.A(a), .Y(v));' + chr(10)}endmodule\n"
short2 = lambda more: net(more=more + " BUFx2_ASAP7_75t_R q9 (.A(b), .Y(m1));\n INVx1_ASAP7_75t_R q8 (.A(m1), .Y(m2));\n", pins=".A(a), .B(m2), .Y(d)")
for what, first, two, want in (("a register is gone that only an output port reads", pins_only(v=reg("u1", "a", "v")), pins_only(), False), ("a register is gone that only the address of a memory reads", pins_only(address="{a, m1}", more=reg("u1", "b", "m1")), pins_only(), False),
                               ("a clock gate is gone that only the clock of a memory reads", pins_only(clk="g2", more=gate2), pins_only(), False), ("two registers that read each other only are gone", net(more=reg("u1", "m2", "m1") + reg("u2", "m1", "m2")), net(), True),
                               ("a register is gone that drove a net together with a gate", short2(reg("u1", "a", "m1")), short2(""), "not True")):
    check(what, run(L, save("one2.v", first), save("two.v", two))["equal"], want)
# a tie cell and another driver on one net: with the functions of the cells Yosys keeps the constant and says nothing. A bus with too few wires: it fills up with 0. A macro with its supplies in the Liberty file: they stand in no netlist
tied = lambda before="", behind="", tie="TIEHIx1_ASAP7_75t_R t1 (.H(m1))": net(pins=".A(a), .B(m1), .Y(d)", more=f"{before} {tie};\n{behind}"); inv = " INVx1_ASAP7_75t_R v9 (.A(b), .Y(m1));\n"; macro = net(ram="4x3")
for what, first, two, want in (("a net with a tie cell", tied(), tied(), True), ("a net with a tie cell, and an inverter drives against it", tied(), tied(behind=inv), False), ("   the inverter stands first", tied(), tied(inv), False), ("a net with a tie cell 1 and a tie cell 0", tied(), tied(" TIELOx1_ASAP7_75t_R t0 (.L(m1));\n"), False),
                               ("a net tied with an assign, and an inverter drives against it", tied(tie="assign m1 = 1'h1"), tied(behind=inv, tie="assign m1 = 1'h1"), False), ("the inverter stands in the first netlist", tied(behind=inv), tied(), False), ("a bus of a memory with one wire too few", net(address=".A({1'h0, a})"), net(address=".A(a)"), False),
                               ("a macro with VDD and VSS as inputs in its Liberty file", macro, macro, True), ("   the same, another address", macro, macro.replace(".A({a, b})", ".A({b, b})"), False)):
    d = run(L, save("one2.v", first), save("two.v", two)); check(what, d["equal"], want, "" if want else str(d["difference"])[:100])
# a copied register that hangs on itself and has no reset: when the two wake up different they stay so
turn = lambda more="", read="m1": net(more=reg("r9", "t1", "m1") + " XOR2x1_ASAP7_75t_R x9 (.A(a), .B(m1), .Y(t1));\n" + more, pins=f".A(a), .B({read}), .Y(d)"); own = lambda cell: cell + " XOR2x1_ASAP7_75t_R x8 (.A(a), .B(m2), .Y(t2));\n"
with_reset = lambda text: re.sub(r"DFFHQNx1_ASAP7_75t_R (r9\w*) \(", r"DFFASRHQNx1_ASAP7_75t_R \1 (.RESETN(b), .SETN(1'h1), ", text)
for what, first, two, want in (("a register that turns, its copy gets the same as it", turn(), turn(reg("r9_s1", "t1", "m2"), "m2"), True), ("   the copy has a loop of its own and no reset", turn(), turn(own(reg("r9_s1", "t2", "m2")), "m2"), "not True"), ("   the same with a reset", with_reset(turn()), with_reset(turn(own(reg("r9_s1", "t2", "m2")), "m2")), True)):
    check(what, run(L, save("one2.v", first), save("two.v", two))["equal"], want)

title("12. Planted faults of every kind in lec.py, and whether the answer is right: complete tables of all functions of both netlists decide")
CLOCKED = """module t(clk, rst_n, e, f, a, b, c, y, z);
 input clk; wire clk; input rst_n; wire rst_n; input e; wire e; input f; wire f; input a; wire a; input b; wire b; input c; wire c; output y; wire y; output z; wire z; wire g1; wire g2; wire g3; wire n1; wire n2; wire n3; wire n4; wire s; wire k; wire t; wire ef; wire q1; wire q2; wire k2; wire ef2;
 AND2x2_ASAP7_75t_R a0 (.A(e), .B(f), .Y(ef));
 ICGx1_ASAP7_75t_R c1 (.CLK(clk), .ENA(e), .SE(1'h0), .GCLK(g1));
 ICGx1_ASAP7_75t_R c2 (.CLK(clk), .ENA(ef), .SE(1'h0), .GCLK(g2));
%s XOR2x1_ASAP7_75t_R x1 (.A(a), .B(b), .Y(s));
 NAND2x1_ASAP7_75t_R x2 (.A(a), .B(b), .Y(k));
 OR2x2_ASAP7_75t_R w1 (.A(k), .B(c), .Y(ef2));
 AND2x2_ASAP7_75t_R w2 (.A(k), .B(ef2), .Y(k2));
 OAI21x1_ASAP7_75t_R x3 (.A1(c), .A2(q1), .B(k2), .Y(t));
 DFFHQNx1_ASAP7_75t_R r1 (.CLK(g1), .D(s), .QN(n1));
 DFFHQNx1_ASAP7_75t_R r2 (.CLK(%s), .D(t), .QN(n2));
 DFFASRHQNx1_ASAP7_75t_R r3 (.CLK(g2), .D(k), .RESETN(rst_n), .SETN(1'h1), .QN(n3));
 INVx1_ASAP7_75t_R i1 (.A(n1), .Y(q1));
 NOR2x1_ASAP7_75t_R i2 (.A(n2), .B(n3), .Y(q2));
 XNOR2x1_ASAP7_75t_R o1 (.A(q1), .B(q2), .Y(y));
 AO21x1_ASAP7_75t_R o2 (.A1(q2), .A2(c), .B(n1), .Y(z));
endmodule
"""
first, second = save("first.v", CLOCKED % ("", "g1")), save("second.v", CLOCKED % (" ICGx1_ASAP7_75t_R clone_3_c1 (.CLK(clk), .ENA(e), .SE(1'h0), .GCLK(g3));\n", "g3")); tmp = tempfile.mkdtemp(dir=W); libs = L.libraries(tmp); L.KINDS_FULL = [k + "_ASAP7_75t_R" for k in KEEP]; L.KINDS = set(KEEP)


def table(blif):
    """The complete tables of all functions of a network; nets without a driver, a copied clock gate's too, are inputs"""
    side = R.Side(blif); outs = sorted(L.ends(blif)[1]); done, way, ins = set(), set(), set()

    def see(n):
        if n in way: raise RecursionError
        if n in done: return
        way.add(n); [see(x) for x in (side.at[n][:-1] if n in side.at and n != "$undef" else ())]; way.discard(n); done.add(n)
        if n not in side.at or n == "$undef": ins.add(n)
    [see(n) for n in outs]; return side, outs, ins


def really_equal(a, b):
    """By complete tables, not with lec.py: the clock of a copy counts as that of its original when all its pins get the same. A ring of gates is no function."""
    try: (sa, oa, ia), (sb, ob, ib) = table(a), table(b)
    except RecursionError: return False
    ins = sorted(ia | ib); ins = [x for x in ins if x != "$undef"] + ["$undef"]; full = (1 << (1 << len(ins))) - 1; value = dict(zip(ins, columns(len(ins))))
    va = sa.run(oa, value.get, full); vb = sb.run(ob, value.get, full); copy = {o: re.sub(r"^clone_\d+_", "", o) for o in ob}; same = all(vb[o] == va.get(copy[o]) for o in ob if o not in oa)
    joined = dict(value); joined["clone_3_c1.GCLK"] = value.get("c1.GCLK", 0) if same else value.get("clone_3_c1.GCLK"); sb.at.pop("$undef", None); vb = sb.run(ob, joined.get, full); return same and set(oa) <= set(ob) and all(va[o] == vb[o] for o in oa)


L.cut(first, "t", libs, f"{tmp}/a.blif"); r = random.Random(5); count = collections.Counter(); text = open(second).read(); L.cut(second, "t", libs, f"{tmp}/b.blif"); check("the netlist without a fault, with one copied clock gate", (L.cec(f"{tmp}/a.blif", f"{tmp}/b.blif")[0], really_equal(f"{tmp}/a.blif", f"{tmp}/b.blif")), (True, True))
for k in range(35):
    kind = ("gate", "constant", "open", "nets", "clock", "edge", "copy")[k % 7]; what, where, bad = L.plant(r, text, (kind,)); L.cut(save("bad.v", bad), "t", libs, f"{tmp}/b.blif"); same = L.cec(f"{tmp}/a.blif", f"{tmp}/b.blif")[0]; truth = kind != "edge" and really_equal(f"{tmp}/a.blif", f"{tmp}/b.blif")
    count["right"] += same is truth; count["harmless"] += truth
    if same is not truth: print("     ", what, where, "answer", same, "truth", truth)
check("35 planted faults, five of each kind: right answers", count["right"], 35, f"{count['harmless']} of them do not change any function")
for k in range(9):
    try: L.cut(save("bad.v", L.plant(r, text, ("driver",))[2]), "t", libs, f"{tmp}/b.blif")
    except L.Refused: count["refused"] += 1
check("9 planted second drivers on a net, inverters and tie cells: refused", count["refused"], 9)
plant = L.plant; L.plant = lambda rnd, text: plant(rnd, text, ("driver",)); d = run(L, first, second, faults=3); L.plant = plant; check("   a whole run counts them as found", (d["equal"], [x["found"] for x in d["faults"]]), (True, [True] * 3))

title("13. flow/lec_rtl.py: its own models of flip-flops against the Liberty file of the kit; of sums, comparisons and products against the arithmetic of Python, every value of the operands")
liberty = dict(re.findall(r"\bcell\s*\(\s*\"?(\w+)\"?\s*\)\s*\{(.*?)(?=\bcell\s*\(|\Z)", SEQ, re.S)); bad, models = set(), re.findall(r"module (DFF\w+) .*? FF ff \(\.C\((.*?)\), .*?\.S\((.*?)\), \.R\((.*?)\), \.Q\(q\)\); assign \w+ = (~?)q;", R.KIT)
truth = lambda e, v: bool(eval(e.replace("!", " not ").replace("&", " and ").replace("|", " or "), {"__builtins__": {}}, v))
for name, clk, s, r_, inverted in models:
    b = liberty[name]; one, two = re.search(r"\bff\s*\(\s*\"?(\w+)\"?\s*,\s*\"?(\w+)", b).groups(); a = {"clear": "0", "preset": "0"} | dict(re.findall(r"\b(clocked_on|next_state|clear|preset|function)\s*:\s*\"(.*?)\"", b))
    for v in itertools.product((0, 1), repeat=4):
        p = dict(zip(("CLK", "D", "SETN", "RESETN"), v)); own = lambda x: 1 if x == "1'b1" else p[x.strip("~")] ^ (x[0] == "~"); low = not own(s), not own(r_); kit = truth(a["clear"], p), truth(a["preset"], p)
        if low == (True, True): continue                                                     # set and reset together: neither the flow nor the RTL has such a flip-flop
        state = 0 if kit[0] else 1 if kit[1] else truth(a["next_state"], p); q = low[0] or not low[1] and p["D"]
        if any(kit) != any(low) or own(clk) != truth(a["clocked_on"], p) or truth(a["function"], {one: state, two: not state}) != (bool(q) != bool(inverted)): bad.add(name)
for name in (n for n in liberty if n.startswith("ICG")):                                        # GCLK = CLK and a latch, open while the clock is low, with ENA or SE: the enable at the rising edge
    rows = {tuple(x[0].split()): x[2].strip() for x in (l.split(":") for l in re.sub(r"[\\\n]", " ", re.search(r"\btable\s*:\s*\"(.*?)\"", liberty[name], re.S)[1]).split(","))}; models.append(name)
    if rows != {("L", e, s): "H" if "H" in e + s else "L" for e in "LH" for s in "LH"} | {("H", "-", "-"): "N"} or not re.search(r"\"CLK ENA SE\"\s*,\s*\"IQ\"", liberty[name]) or not re.search(r"state_function\s*:\s*\"CLK & IQ\"", liberty[name]): bad.add(name)
check(f"{len(models)} models of flip-flops and clock gates, every value of their pins: other than in the Liberty file", (len(models) > 18, sorted(bad)), (True, []))
CELLS = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b, "gt": lambda a, b: a > b, "ge": lambda a, b: a >= b, "neg": lambda a, b: -a, "mul": lambda a, b: a * b}
if hasattr(R, "OPS"):
    r = random.Random(3); cells = [(op, r.randint(1, 5), r.randint(1, 5), r.randint(1, 8), s := r.random() < .5, s if r.random() < .8 else not s) for op in r.choices(sorted(CELLS), k=150)]; il = "module \\t\n"; bad = 0
    for k, (op, aw, bw, yw, s, s2) in enumerate(cells):
        two = op != "neg"; il += "".join(f"  wire width {n} {way} {3 * k + i} \\{x}{k}\n" for i, (x, n, way) in enumerate((("a", aw, "input"), ("b", bw, "input"), ("y", yw, "output")), 1)) + f"  cell ${op} $c{k}\n    parameter \\A_SIGNED {int(s)}\n    parameter \\A_WIDTH {aw}\n" + (f"    parameter \\B_SIGNED {int(s2)}\n    parameter \\B_WIDTH {bw}\n    connect \\B \\b{k}\n" if two else "") + f"    parameter \\Y_WIDTH {yw}\n    connect \\A \\a{k}\n    connect \\Y \\y{k}\n  end\n"
    open(f"{tmp}/ops.v", "w").write(R.OPS + R.MUL); R.yosys(tmp, "ops", f"read_rtlil {save('ops.il', il + 'end' + chr(10))}\ntechmap -map {tmp}/ops.v\nselect -assert-none t:$alu t:$macc* t:$add t:$sub t:$lt t:$mul\ntechmap\nopt_expr\naigmap\nopt_clean\nwrite_blif {W}/ops.blif"); side = R.Side(f"{W}/ops.blif"); bits = lambda x, n: [f"{x}[{j}]" for j in range(n)] if n > 1 else [x]
    for k, (op, aw, bw, yw, s, s2) in enumerate(cells):
        col = columns(aw + bw); got = side.run(bits(f"y{k}", yw), dict(zip(bits(f"a{k}", aw) + bits(f"b{k}", bw), col)).get, (1 << (1 << aw + bw)) - 1); sign = lambda x, n, s: x - (1 << n) if s and x >> n - 1 else x; both = s if op == "neg" else s and s2
        for i in range(1 << aw + bw): y = int(CELLS[op](sign(i & (1 << aw) - 1, aw, both), sign(i >> aw, bw, both))) & (1 << yw) - 1; bad += any((got[n] >> i & 1) != (y >> j & 1) for j, n in enumerate(bits(f"y{k}", yw)))
    check(f"{len(cells)} cells, {sum(1 << c[1] + c[2] for c in cells)} pairs of operands: wrong results", bad, 0)
if hasattr(R, "multiplier"):
    L.TOOLS, bits = TOOLS, lambda k, n, more=0: tuple(range(k, k + n)) + ("0",) * more; right = R.OPS
    for what, shape in (("8 times 8 bits", (0, 0, 8, 8, 16, bits(0, 8), bits(8, 8))), ("7 times 5 bits, with a sign", (1, 1, 7, 5, 13, bits(0, 7), bits(7, 5))), ("9 bits squared", (0, 0, 9, 9, 18, bits(0, 9), bits(0, 9))), ("12 times 7 bits, both filled up with zeros", (0, 0, 19, 19, 19, bits(0, 12, 7), bits(12, 7, 12)))):
        check(f"{what}: what Yosys makes of it is the product", R.multiplier(shape, tmp), True)
    n = 20; R.OPS = right + R.MUL.replace("_00_mul_by_hand", "_00_wrong").replace("assign Y = rows[Y_WIDTH-1].sum;", "assign Y = rows[Y_WIDTH-1].sum ^ (A == 10'd693 && B == 10'd858);"); got = R.multiplier((0, 0, 10, 10, n, bits(0, 10), bits(10, 10)), tmp)
    check("10 times 10 bits, a way through Yosys that is wrong for one of 1,048,576 pairs of operands", got, "not True"); R.OPS = right + R.MUL.replace("_00_mul_by_hand", "_00_wrong").replace("^ c[j],", "^ c[j] ^ (i == 3 && j == 9),")
    check("the same, wrong for every pair", R.multiplier((0, 0, 10, 10, n, bits(0, 10), bits(10, 10)), tmp), False); R.OPS = right; check("20 times 20 bits: too many values, the report names it as taken on trust", R.multiplier((0, 0, 20, 20, 40, bits(0, 20), bits(20, 20)), tmp), None)

title("14. flow/lec_rtl.py on one flip-flop: pins that hang on nothing, the edge of the clock, what only the netlist has")
HEAD = "module t(clk, en, a, b, y);\n input clk; wire clk; input en; wire en; input a; wire a; input b; wire b; output y; wire y; wire \\r_n ; wire d; wire loose; wire g; wire o; wire on;\n"
ff = lambda clk="clk", d="d", kind="DFFHQNx1": f" {kind}_ASAP7_75t_R \\r$_DFF_P_ (.CLK({clk}), .D({d}), .QN(r_n));\n INVx1_ASAP7_75t_R inv (.A(r_n), .Y(y));\nendmodule\n"; gate = lambda en, se=".SE(1'h0)": f" ICGx1_ASAP7_75t_R c (.CLK(clk), {en}, {se}, .GCLK(g));\n".replace(", ,", ",")
own = lambda d, more="": f"{more} DFFHQNx1_ASAP7_75t_R \\extra$_DFF_P_ (.CLK(clk), .D({d}), .QN(on));\n INVx1_ASAP7_75t_R i2 (.A(on), .Y(o));\n"; ored = " OR2x2_ASAP7_75t_R u (.A(a), .B(o), .Y(d));\n"


def rtl(name, text): R.yosys(W, "rtl", f"read_verilog -sv {save(name + '.sv', text)}\nhierarchy -check -top t\nproc\nopt_clean\nwrite_rtlil {W}/{name}.il"); return f"{W}/{name}.il"


reg = lambda name, d, en="1'b1", edge="posedge": rtl(name, f"module t(input clk, input en, input a, input b, output y); reg r; always @({edge} clk) if ({en}) r <= {d}; assign y = r; endmodule\n")
plain, both, enabled, falling = reg("plain", "a"), reg("both", "a & b"), reg("enabled", "a", "en"), reg("falling", "a", "en", "negedge"); ram = lambda name, kind: rtl(name, f"(* blackbox *) module ram2p_{kind}(input CLK, WE, input [1:0] A, output Q); endmodule\nmodule t(input clk, input en, input a, input b, output y); ram2p_{kind} m (.CLK(clk), .WE(en), .A({{a, b}}), .Q(y)); endmodule\n")
one = lambda kind, a="{a, b}": HEAD + f" ram2p_{kind} m (.CLK(clk), .WE(en), .A({a}), .Q(y));\nendmodule\n"
escaped_se = " wire \\lane.scan ;\n AND2x2_ASAP7_75t_R scan (.A(en), .B(b), .Y(\\lane.scan ));\n"
scan_gate = gate(".ENA(en)", ".SE(\\lane.scan )") + ff("g", "a")
for what, il, two, want in (
        ("escaped clock gate test pin implied by the enable", enabled, HEAD + escaped_se + scan_gate, True),
        ("escaped clock gate test pin can enable an extra clock", enabled, HEAD + escaped_se.replace(".A(en)", ".A(b)") + scan_gate, False),
        ("a and b", both, HEAD + " AND2x2_ASAP7_75t_R u (.A(a), .B(b), .Y(d));\n" + ff(), True), ("a, netlist: a or a net without a driver", plain, HEAD + " OR2x2_ASAP7_75t_R u (.A(a), .B(loose), .Y(d));\n" + ff(), "not True"),
        ("a, netlist: a or an empty pin", plain, HEAD + " OR2x2_ASAP7_75t_R u (.A(a), .B(), .Y(d));\n" + ff(), "not True"), ("a, netlist: a ring of gates", plain, HEAD + " AND2x2_ASAP7_75t_R u (.A(a), .B(d), .Y(d));\n" + ff(), "not True"), ("a, netlist: a or an undefined value", plain, HEAD + " OR2x2_ASAP7_75t_R u (.A(a), .B(1'hx), .Y(d));\n" + ff(), "not True"),
        ("a with an enable, netlist: clock gate", enabled, HEAD + gate(".ENA(en)") + ff("g", "a"), True), ("a with an enable, netlist: no clock gate", enabled, HEAD + ff("clk", "a"), "not True"), ("a without an enable, netlist: clock gate", plain, HEAD + gate(".ENA(en)") + ff("g", "a"), "not True"),
        ("the same, test pin of the clock gate empty", enabled, HEAD + gate(".ENA(en)", ".SE()") + ff("g", "a"), "not True"), ("the same, test pin missing", enabled, HEAD + gate(".ENA(en)", "") + ff("g", "a"), "not True"), ("the same, test pin on a net without a driver", enabled, HEAD + gate(".ENA(en)", ".SE(loose)") + ff("g", "a"), "not True"),
        ("the same, enable pin empty", enabled, HEAD + gate(".ENA()") + ff("g", "a"), "not True"), ("a clock gate that gets its own clock", enabled, HEAD + gate(".ENA(en)").replace("(clk)", "(g)") + ff("g", "a"), "not True"), ("falling edge with an enable, netlist: rising edge", falling, HEAD + gate(".ENA(en)") + ff("g", "a"), "not True"), ("falling edge behind a clock gate, which takes the enable at the rising edge", falling, HEAD + gate(".ENA(en)") + ff("g", "a", "DFFLQNx1"), "not True"),
        ("the netlist has one more flip-flop, always 0 from its first write on", plain, HEAD + own("1'h0") + ored + ff(), True), ("the same, but it gets only its own value: never written", plain, HEAD + own("o") + ored + ff(), "not True"), ("the same, but it gets b", plain, HEAD + own("b") + ored + ff(), "not True"), ("the same, always 0 again, but its clock stands still", plain, HEAD + own("1'h0").replace("(clk)", "(1'h0)") + ored + ff(), "not True"),
        ("the netlist has a copy of the flip-flop", plain, HEAD + own("a") + " DFFHQNx1_ASAP7_75t_R \\r$_DFF_P_ (.CLK(clk), .D(a), .QN(r_n));\n INVx1_ASAP7_75t_R v (.A(r_n), .Y(d));\n AND2x2_ASAP7_75t_R u (.A(o), .B(d), .Y(y));\nendmodule\n", True),
        ("a memory", ram("ram1", "4x1"), one("4x1"), True), ("another memory with the same pins", ram("ram1", "4x1"), one("4x2"), "not True"), ("a net with a tie cell, and an inverter drives against it", plain, HEAD + " TIELOx1_ASAP7_75t_R t0 (.L(loose));\n INVx1_ASAP7_75t_R v9 (.A(b), .Y(loose));\n OR2x2_ASAP7_75t_R u (.A(a), .B(loose), .Y(d));\n" + ff(), False),
        ("two clock gates on one net", enabled, HEAD + gate(".ENA(en)") + gate(".ENA(b)").replace("ICGx1_ASAP7_75t_R c", "ICGx1_ASAP7_75t_R c2") + ff("g", "a"), False), ("   the right one stands behind", enabled, HEAD + gate(".ENA(b)").replace("ICGx1_ASAP7_75t_R c", "ICGx1_ASAP7_75t_R c2") + gate(".ENA(en)") + ff("g", "a"), False),
        ("a macro with VDD and VSS as inputs in its Liberty file", rtl("macro", open(f"{W}/ram1.sv").read().replace("4x1", "4x3").replace("output Q)", "output Q, input VDD, VSS)")), one("4x3"), True), ("   the same, another address", f"{W}/macro.il", one("4x3", "{b, b}"), False), ("a memory, one address bit on nothing instead of 0", rtl("ram3", open(f"{W}/ram1.sv").read().replace("{a, b}", "{a, 1'b0}")), one("4x1", "{a, loose}"), "not True")):
    d = run(R, il, save("two.v", two)); check(what, d["equal"], want)
    if "copy of the" in what or "from its first write" in what: check("   and the report names the flip-flop that is taken on trust before its first write", "extra" in d.get("decided_by", "").split("on trust")[-1], True)

title("15. flow/lec_rtl.py on arithmetic: carry chains, a multiplier, a state machine; the netlist from a small synthesis with the kit's cells")
GATES = {"INVx1": "!A", "BUFx2": "A", "NAND2x1": "!(A*B)", "NOR2x1": "!(A+B)", "AND2x2": "A*B", "OR2x2": "A+B", "XOR2x1": "A*!B+!A*B", "XNOR2x1": "A*B+!A*!B", "AOI21x1": "!((A1*A2)+B)", "OAI21x1": "!((A1+A2)*B)", "AO21x1": "(A1*A2)+B", "NAND3x1": "!(A*B*C)", "AO22x1": "(A1*A2)+(B1*B2)"}
save("kit.genlib", "".join(f"GATE {n}_ASAP7_75t_R {len(f)} Y={f};\n PIN * UNKNOWN 1 999 1 0.1 1 0.1\n" for n, f in GATES.items()) + "GATE _const0_ 0 z=CONST0;\nGATE _const1_ 0 z=CONST1;\n")


def synth(il, name, gate=99):
    """The way of the flow (synth.tcl), for a few gates; enables of at least <gate> flip-flops become a clock gate"""
    seq = L.LIB + "_SEQ_RVT_TT_nldm_220123.lib"; R.yosys(W, "synth", f"read_rtlil {il}\nsynth -flatten -top t -noabc\nrename -wire\nopt -purge\nclockgate -liberty {seq} -min_net_size {gate}\ndfflibmap -liberty {seq}\nopt\nsetundef -zero\nabc -genlib {W}/kit.genlib\nsplitnets\nopt_clean -purge\nhilomap -singleton -hicell TIEHIx1_ASAP7_75t_R H -locell TIELOx1_ASAP7_75t_R L\nwrite_verilog -noattr -nohex -nodec {W}/{name}.v"); return f"{W}/{name}.v"


def pair(name, text, fault, **k):
    """An RTL and two netlists: of itself, and of itself with a fault."""
    one = rtl(name, text(False)); return one, synth(one, name + "_right", **k), synth(rtl(name + "_f", text(True)), name + "_wrong", **k), fault


SUM = lambda bad: f"module t(input clk, input [47:0] a, b, output reg [47:0] y); always @(posedge clk) y <= a + b{' + (&(a[35:4] ^ b[35:4]) && a[3] && b[3])' if bad else ''}; endmodule\n"
LESS = lambda bad: f"module t(input clk, input signed [30:0] a, input signed [27:0] b, input [12:0] c, output reg [2:0] y); always @(posedge clk) y <= {{a < b, $signed(a) - b >= 0, c <= b[12:0]{' || c[12:1] == 12' + chr(39) + 'h9a7 && b[12:0] == 13' + chr(39) + 'h0123' if bad else ''}}}; endmodule\n"
TIMES = lambda bad: f"module t(input clk, input en, input [7:0] a, b, input [3:0] c, output reg [16:0] y); reg [7:0] p, q; reg [3:0] s; always @(posedge clk) begin if (en) begin p <= a; q <= b; s <= c; end y <= p * q + s{' + (p == 167 && q == 60)' if bad else ''}; end endmodule\n"
STATE = lambda bad: f"module t(input clk, input rst_n, input [1:0] go, output [2:0] y); reg [2:0] st; always @(posedge clk or negedge rst_n) if (!rst_n) st <= 0; else case (st) 0: if (go[0]) st <= 1; 1: if (go == 2) st <= 4; else if (go[0]) st <= 5; 4: st <= go[1] ? 0 : {'0' if bad else '5'}; 5: if (&go) st <= 0; default: st <= 0; endcase assign y = {{st == 4, st == 1, st == 0}}; endmodule\n"
MIX = lambda bad: "module t(input clk, input rst_n, input en, input [3:0] a, b, output reg [4:0] y, output reg z); reg [3:0] p, q; always @(posedge clk) if (en) begin p <= a; q <= b; end always @(posedge clk or negedge rst_n) if (!rst_n) begin y <= 0; z <= 1; end else begin y <= p + q; z <= p < b; end endmodule\n"
# Only one data bit survives the mask. Synthesis can share the two registers.
# The enable is rare enough that random input patterns see only the reset value.
def masked(bad):
    bit = 2 if bad else 1
    return f"""module t(input clk, rst_n, input [31:0] en, input [7:0] data, output reg y, z);
        always @(posedge clk or negedge rst_n)
            if (!rst_n) begin y <= 0; z <= 0; end
            else if (&en) begin y <= data[0]; z <= ^(data & 8'd{bit}); end
    endmodule"""


il, right, bad, what = pair("masked", masked, "masked parity behind a rare enable")
check(what + ", the shared register", run(R, il, right)["equal"], True)
check(what + ", the second register reads a different bit", run(R, il, bad)["equal"], False)


for il, right, bad, what in (pair("sum", SUM, "a + b with 48 bits, one carry too many when 32 places in a row hand it on"), pair("less", LESS, "comparisons with and without a sign, one wrong for two values of 25 bits"), pair("times", TIMES, "a * b + c, wrong for one pair of 65,536 operands", gate=4), pair("state", STATE, "a state machine, coded anew by the synthesis, one transition wrong")):
    d = run(R, il, right); check(f"{what.split(',')[0]}: the right netlist", d["equal"], True, str(d.get("state_machines") or "")); check(what, run(R, il, bad)["equal"], False)
    if "* b" in what: check("   the report: Yosys' way with the multiplier is proved, not taken on trust", (d.get("multipliers"), "alumacc" in d.get("decided_by", "alumacc").split("on trust")[-1]), ({"in_the_rtl": 1, "proved_for_all_operands": 1}, False))
one, right, _, _ = pair("sync", lambda bad: STATE(bad).replace(" or negedge rst_n", ""), ""); d = run(R, one, right); check("the state machine with a synchronous reset: equal, and the report says what is taken on trust", (d["equal"], "st (another code, no asynchronous reset)" in d.get("decided_by", "")), (True, True))
il = rtl("mix", MIX(False)); d = run(R, il, synth(il, "mix", gate=4), faults=12); check("12 planted faults in a netlist with sums, comparison, clock gate and reset: found or harmless", (d["equal"], len(d["faults"]), sum(x["found"] or x["neutral"] for x in d["faults"])), (True, 12, 12), f"{sum(x['found'] for x in d['faults'])} found")

# one bit for each state in the RTL as well: the synthesis keeps the number of bits and gives them to the states in another order, so no bit is missing and yet every function of the state differs
HOT = lambda bad: f"module t(input clk, input rst_n, input [1:0] go, output [2:0] y, output reg z); reg [4:0] st; always @(posedge clk or negedge rst_n) if (!rst_n) st <= 1; else case (st) 1: if (go[0]) st <= 2; 2: if (go == 2) st <= 8; else if (go[0]) st <= 16; 4: if (go[1]) st <= 1; 8: st <= go[1] ? 4 : {'2' if bad else '16'}; 16: if (&go) st <= 4; default: st <= 1; endcase always @(posedge clk or negedge rst_n) if (!rst_n) z <= 0; else z <= st == 8 || st == 4; assign y = {{st == 16, st == 2, st == 1}}; endmodule\n"
one, right, bad, _ = pair("hot", HOT, ""); d = run(R, one, right); check("a state machine with one bit for each state, the netlist has the bits in another order", d["equal"], True, str(d.get("state_machines") or "")); check("   the same, one transition wrong", run(R, one, bad)["equal"], False)
check("   the report says what the first look has found", "functions differ" in d.get("first_look", ""), True); check("   the same, its reset leads into another state", run(R, one, synth(rtl("hot3", HOT(False).replace("st <= 1; else case", "st <= 2; else case")), "hot3"))["equal"], False)
quits = in_front('exec $REAL "$@"', 'case "$*" in *codes*) exit 1;; esac; exec $REAL "$@"'); as_before(); d = run(R, one, right, programs=quits); check("   the same, the second look breaks off: the report of the first one stands", (d["equal"], "functions differ" in str(d["difference"])), (False, True))
codes = R.codes; R.codes = lambda *x: {n: [(p[0][0], p[1][1])] + p for n, p in codes(*x).items()}; d = run(R, one, right); R.codes = codes; check("   the same, a table in which two states have one code in the RTL", d["equal"], "not True")
hot, right, _, _ = pair("hot_sync", lambda bad: HOT(bad).replace(" or negedge rst_n", ""), ""); d = run(R, hot, right); check("   the same with a synchronous reset: equal, and the report says what is taken on trust", (d["equal"], "st (another code, no asynchronous reset)" in d.get("decided_by", "")), (True, True)); right = f"{W}/hot_right.v"
d = run(R, one, right, faults=8); check("   8 planted faults in it: found or harmless", (d["equal"], len(d["faults"]), sum(x["found"] or x["neutral"] for x in d["faults"])), (True, 8, 8), f"{sum(x['found'] for x in d['faults'])} found")
# two registers that keep the 0 of their reset for ever; the netlist has one of them and uses it for both
def twice(p0="p0 & a", y="p1", reset=" or negedge rst_n", second=True): return f"module t(input clk, input rst_n, input a, input b, output reg y, output reg z); reg p0{', p1' if second else ''}; always @(posedge clk{reset}) if (!rst_n) p0 <= 0; else p0 <= {p0}; {f'always @(posedge clk{reset}) if (!rst_n) p1 <= 0; else p1 <= p1 & a;' if second else ''} always @(posedge clk) begin y <= {y} ^ b; z <= p0 | b; end endmodule\n"
il = rtl("twice", twice()); less = synth(rtl("less1", twice(y="p0", second=False)), "less1"); d = run(R, il, less); check("two registers that stay 0 from their reset on, the netlist uses one of them for both", (d["equal"], d.get("constant_on_both_sides")), (True, {"p0": 0}))
check("   the same, in the netlist the one that is left can become 1", run(R, il, synth(rtl("less2", twice("p0 | a", "p0", second=False)), "less2"))["equal"], False)
check("   the same, it can become 1 on both sides", run(R, rtl("twice2", twice("p0 | a")), synth(rtl("less3", twice("p0 | a", "p0", second=False)), "less3"))["equal"], False)
up = lambda y, second=True, r=1: f"module t(input clk, input rst_n, input a, input b, output reg y, output reg z); reg p0{', p1' if second else ''}; always @(posedge clk or negedge rst_n) if (!rst_n) p0 <= {r}; else p0 <= p0 | a; {'always @(posedge clk or negedge rst_n) if (!rst_n) p1 <= 1; else p1 <= p1 | a;' if second else ''} always @(posedge clk) begin y <= {y} ^ b; z <= p0 & b; end endmodule\n"
il = rtl("up", up("p1")); d = run(R, il, synth(rtl("up1", up("p0", False)), "up1")); check("   the same with a set instead of the reset: both stay 1", (d["equal"], d.get("constant_on_both_sides")), (True, {"p0": 1})); check("   the same, the netlist resets it to 0", run(R, il, synth(rtl("up2", up("p0", False, 0)), "up2"))["equal"], False)
check("   the same, the reset comes with the clock: what they hold before is unknown", run(R, rtl("twice3", twice(reset="")), synth(rtl("less4", twice(y="p0", reset="", second=False)), "less4"))["equal"], "not True")

# two registers that always get the same: the RTL as it was read holds them as one register with two names, the netlist has both
def two(first="d", second="d", reset="rst_n", clock="clk", kind="DFFASRHQNx1", turned=False):
    cell = lambda n, d, r, c: f" {kind}_ASAP7_75t_R \\r{n}$_{'DFF_PN0' if 'ASR' in kind else 'DFF_P'}_ (.CLK({c}), .D({d}), .QN(n{n}){f', .RESETN({r}), .SETN(1' + chr(39) + 'h1)' if 'ASR' in kind else ''});\n"; both = [cell(1, first, "rst_n", "clk"), cell(2, second, reset, clock)]
    return "module t(clk, rst_n, a, b, y, z);\n input clk; wire clk; input rst_n; wire rst_n; input a; wire a; input b; wire b; output y; wire y; output z; wire z; wire n1; wire n2; wire d; wire o; wire g;\n AND2x2_ASAP7_75t_R u (.A(a), .B(b), .Y(d));\n OR2x2_ASAP7_75t_R u2 (.A(a), .B(b), .Y(o));\n ICGx1_ASAP7_75t_R c (.CLK(clk), .ENA(a), .SE(1'h0), .GCLK(g));\n" + "".join(both[::-1] if turned else both) + " INVx1_ASAP7_75t_R i1 (.A(n1), .Y(y));\n BUFx2_ASAP7_75t_R i2 (.A(n2), .Y(z));\nendmodule\n"


as_one = lambda reset: rtl("as_one", "module t(input clk, input rst_n, input a, input b, output y, output z); reg r1, r2; " + "".join(f"always @(posedge clk{reset}) {'if (!rst_n) ' + r + ' <= 0; else ' if reset else ''}{r} <= a & b; " for r in ("r1", "r2")) + "assign y = r1, z = ~r2; endmodule\n")
il = as_one(" or negedge rst_n"); d = run(R, il, save("as_one.v", two())); check("two registers that always get the same, one register with two names in the RTL as it was read, both in the netlist", (d["equal"], d.get("copies_in_the_netlist") in ({"r1": "r2"}, {"r2": "r1"})), (True, True))
check("   the same, they stand the other way round in the netlist", run(R, il, save("as_one.v", two(turned=True)))["equal"], True)
for what, k in (("the data of the first one wrong", dict(first="o")), ("the data of the second one wrong", dict(second="o")), ("both wrong in the same way", dict(first="o", second="o")), ("the second one without its reset", dict(reset="1'h1")), ("the second one behind a clock gate", dict(clock="g"))):
    check(f"   the same, {what}", [run(R, il, save("as_one.v", two(**k, turned=x)))["equal"] for x in (False, True)], [False, False])
d = run(R, il, save("as_one.v", two()), faults=6); check("   6 planted faults in it: found or harmless", (d["equal"], len(d["faults"]), sum(x["found"] or x["neutral"] for x in d["faults"])), (True, 6, 6), f"{sum(x['found'] for x in d['faults'])} found")
d = run(R, as_one(""), save("as_one.v", two(kind="DFFHQNx1"))); check("   the same without a reset: equal, and the report names the one whose first value is taken on trust", (d["equal"], bool(re.search(r"only the netlist has, from their reset or first write on: r[12]$", d.get("decided_by", "")))), (True, True))

# two counters 0, 1, 2, 0 that are one in the RTL: every bit hangs on the other one, so that no pair is seen as equal alone. Without a reset nothing ever makes the two the same
PINS = "module t(clk, rst_n, en, a, b, y, z);\n input clk; wire clk; input rst_n; wire rst_n; input en; wire en; input a; wire a; input b; wire b; output y; wire y; output z; wire z;\n"
bit = lambda name, d, q, reset=None, up=False: f" INVx1_ASAP7_75t_R i{q} (.A({q}n), .Y({q}));\n" + (f" DFFASRHQNx1_ASAP7_75t_R \\{name}$_DFF_PN0_ (.CLK(clk), .D({d}), .RESETN({chr(49) + chr(39) + 'h1' if up else reset}), .SETN({reset if up else chr(49) + chr(39) + 'h1'}), .QN({q}n));\n" if reset else f" DFFHQNx1_ASAP7_75t_R \\{name}$_DFF_P_ (.CLK(clk), .D({d}), .QN({q}n));\n")
gates = lambda *g: "".join(f" {kind}_ASAP7_75t_R {out}_g ({', '.join(f'.{p}({x})' for p, x in zip(('A', 'B') if len(ins) < 3 else ('A1', 'A2', 'B1', 'B2'), ins))}, .Y({out}));\n" for kind, out, *ins in g)


def counter(name, c, reset="rst_n", clocked=None, en="en", up=False):
    g = gates(("NOR2x1", c + "a", c + "0", c + "1"), ("INVx1", c + "e", en), ("AO22x1", c + "c", en, c + "a", c + "e", c + "0"), ("AO22x1", c + "d", en, c + "0", c + "e", c + "1")) + (gates(("AND2x2", c + "g", c + "c", clocked), ("AND2x2", c + "h", c + "d", clocked)) if clocked else "")
    return g + bit(name + "[0]", c + ("g" if clocked else "c"), c + "0", reset, up) + bit(name + "[1]", c + ("h" if clocked else "d"), c + "1", reset)


counters = lambda both={}, **second: PINS + counter("c1", "p", **both) + counter("c2", "q", **both | second) + gates(("XOR2x1", "y", "p0", "q1"), ("XOR2x1", "z", "q0", "p1")) + "endmodule\n"
count_il = lambda name, always: rtl(name, f"module t(input clk, input rst_n, input en, input a, input b, output y, output z); reg [1:0] c1; wire [1:0] c2 = c1; {always} if (en) c1 <= {{c1[0], ~c1[0] & ~c1[1]}}; assign y = c1[0] ^ c2[1], z = c2[0] ^ c1[1]; endmodule\n")
il = count_il("count", "always @(posedge clk or negedge rst_n) if (!rst_n) c1 <= 0; else"); d = run(R, il, save("count.v", counters())); check("two counters 0, 1, 2 that are one in the RTL, both in the netlist", (d["equal"], d.get("copies_in_the_netlist")), (True, {"c2[0]": "c1[0]", "c2[1]": "c1[1]"}))
for what, k in (("another reset", dict(reset="b")), ("another enable", dict(en="a")), ("a reset that sets one of its bits", dict(up=True)), ("no reset", dict(reset="1'h1"))): check(f"   the same, the second one has {what}", run(R, il, save("count.v", counters(**k)))["equal"], False)
check("   both with a reset that comes with the clock", run(R, count_il("count_s", "always @(posedge clk) if (!rst_n) c1 <= 0; else"), save("count.v", counters(dict(reset=None, clocked="rst_n"))))["equal"], True)
d = run(R, count_il("count_n", "always @(posedge clk)"), save("count.v", counters(dict(reset=None)))); check("   both without any reset: the report names what nothing sets", (d["equal"], d.get("set_by_nothing_in_the_netlist")), (False, ["c2[0]", "c2[1]"]))
il = rtl("turn", "module t(input clk, input rst_n, input en, input a, input b, output y, output z); reg r1; wire r2 = r1; always @(posedge clk) r1 <= r1 ^ a; assign y = r1 ^ r2, z = r2; endmodule\n")
d = run(R, il, save("turn.v", PINS + gates(("XOR2x1", "pd", "p", "a"), ("XOR2x1", "qd", "q", "a"), ("XOR2x1", "y", "p", "q"), ("BUFx2", "z", "q")) + bit("r1", "pd", "p") + bit("r2", "qd", "q") + "endmodule\n")); check("a bit that turns, twice in the netlist, no reset", (d["equal"], d.get("set_by_nothing_in_the_netlist")), (False, ["r2"]))
il = rtl("ring", "module t(input clk, input rst_n, input en, input a, input b, output y, output z); reg r1; always @(posedge clk) r1 <= a; assign y = r1, z = b; endmodule\n"); ring = PINS + gates(("XOR2x1", "y", "p", "u"), ("BUFx2", "z", "b")) + bit("r1", "a", "p") + "%s" + bit("x2", "u", "v") + "endmodule\n"
d = run(R, il, save("ring.v", ring % bit("x1", "v", "u"))); check("two registers in a ring that only the netlist has, no reset: they are no constants", (d["equal"], d.get("set_by_nothing_in_the_netlist")), (False, ["x1", "x2"])); check("   the same, an input can set them to 0, and they stay so", run(R, il, save("ring.v", ring % (gates(("AND2x2", "va", "v", "en")) + bit("x1", "va", "u"))))["equal"], True)
# the register that has the name of the RTL is read by nothing, its twin does the work
il = rtl("dead", "module t(input clk, input rst_n, input en, input a, input b, output y, output z); reg r1, r2; always @(posedge clk) begin r1 <= a & b; r2 <= a & b; end assign y = r1, z = ~r2; endmodule\n")
for name, read, other in (("first", "q", "p"), ("second", "p", "q")):
    dead = lambda **k: PINS + gates(("AND2x2", "d", "a", "b"), ("OR2x2", "o", "a", "b"), ("BUFx2", "y", read), ("INVx1", "z", read)) + bit("r1", k.get("p", "d"), "p") + bit("r2", k.get("q", "d"), "q") + "endmodule\n"
    check(f"two registers that are one in the RTL, nothing reads the {name} one, whatever it gets", [run(R, il, save("dead.v", x))["equal"] for x in (dead(), dead(**{other: "o"}))], [True, True]); check("   the same, the one that is read gets other data", run(R, il, save("dead.v", dead(**{read: "o"})))["equal"], False)

title("16. A fault in Yosys' pass alumacc, which the synthesis uses as well: it stands in the netlist and in the RTL after that pass")
# The pass turns the sum into a difference, in the synthesis and in the proof; the first comparison ends without an answer (abc is killed), as it does with large multipliers
minus = synth(rtl("minus", "module t(input clk, input [3:0] a, b, output reg [3:0] y); always @(posedge clk) y <= a - b; endmodule\n"), "minus"); plus = rtl("plus", "module t(input clk, input [3:0] a, b, output reg [3:0] y); always @(posedge clk) y <= a + b; endmodule\n")
faulty = in_front("case \"$*\" in *gold.blif*) kill -9 $$;; esac; exec $REAL \"$@\"", "case \"$*\" in *gold_am.ys*|*stone.ys*) f=\"${!#}\"; il=$(sed -n 's/^read_rtlil //p' $f); sed 's/cell \\$add /cell $sub /' $il > $il.am; sed -i \"s#^read_rtlil .*#read_rtlil $il.am#\" $f;; esac; exec $REAL \"$@\""); as_before()
half = in_front("case \"$*\" in *'&cone'*|*'cec -T'*) exit 1;; esac; case \"$*\" in *miter*) exec $REAL -c \"${2/&fraig -x -C 1000; /}\";; esac; exec $REAL \"$@\"", open(faulty + "/yosys").read().split("\n", 2)[2]); as_before()
check("RTL a + b, netlist a - b", run(R, plus, minus)["equal"], False); check("the same, no answer to the first comparison, the pass has the fault of the netlist", run(R, plus, minus, programs=faulty)["equal"], "not True"); check("the same, and no answer from the first sweep, diagrams and solver either", run(R, plus, minus, programs=half)["equal"], "not True")
vague = rtl("vague", "module t(input clk, input [3:0] a, b, output reg [3:0] y); wire [3:0] u; always @(posedge clk) y <= (a + b) ^ u; endmodule\n"); right = synth(plus, "plus_net")
check("RTL with a net that nothing drives, which counts as 0; netlist with a 0 there", run(R, vague, right)["equal"], True); check("   the same, no answer from the first sweep, diagrams and solver, the pass alumacc has a fault", run(R, vague, right, programs=half)["equal"], True); check("   the same, netlist a - b", run(R, vague, minus)["equal"], False)

subprocess.run(["rm", "-rf", W]); print(f"{len(wrong)} of {lines} wrong, {time.time() - START:.0f} s, {sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2]) + time.process_time():.0f} s of the processor: {PATH}"); sys.exit(1 if wrong else 0)
