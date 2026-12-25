#!/usr/bin/env python3
"""A netlist of the flow (1_2_yosys.v or 6_final.v) as plain gates for gate_pairs.cpp.

  net2gates.py <netlist.v> <top> <functions.txt> <out.gates>

functions.txt: the lines "cell", "pin" and "function" of the Liberty files of the kit. Modules inside the netlist are put flat. One line per gate:
  & y a b ia ib io    y = ((a ^ ia) & (b ^ ib)) ^ io          ^ y a b io    y = a ^ b ^ io
  D q d id clk set clear    flip-flop at the rising edge, q = d ^ id; set and clear are nets that act when they are 0, or -1
  G gclk clk ena se         clock gate                          N node name       node 0 is the constant 1
"""
import re
import sys

netlist, top, functions, out = sys.argv[1:]
KIT = re.compile(r"\w+_ASAP7_75t_\w+$")

# ---- cell functions
func, cell, pin = {}, None, None
for l in open(functions):
    if m := re.match(r"cell \(\"?(\w+)\"?\)", l):
        cell, pin = func.setdefault(m[1], {}), None
    elif m := re.match(r"pin \(\"?(\w+)\"?\)", l):
        pin = m[1]
    elif (m := re.match(r"function : \"(.*)\";", l)) and pin:
        cell.setdefault(pin, m[1])


def parse(s):
    """Expression with ! * + ^ and ( ) as nested tuples."""
    w = re.findall(r"\w+|[!*+^()&|]", s)
    at = 0

    def term():
        nonlocal at
        x = w[at]
        at += 1
        if x == "!":
            return "!", term()
        if x == "(":
            e = level(0)
            assert w[at] == ")"
            at += 1
            return e
        return x

    def level(k):
        nonlocal at
        if k == 3:
            return term()
        e = level(k + 1)
        while at < len(w) and w[at] in ("+|", "^", "*&")[k]:
            at += 1
            e = ("+", "^", "*")[k], e, level(k + 1)
        return e
    e = level(0)
    assert at == len(w), s
    return e


def value(e, v):
    if type(e) is str:
        return v[e] if e in v else int(e)
    if e[0] == "!":
        return 1 - value(e[1], v)
    a, b = value(e[1], v), value(e[2], v)
    return a | b if e[0] == "+" else a & b if e[0] == "*" else a ^ b


def inputs(e):
    return {e} - {"0", "1"} if type(e) is str else set().union(*map(inputs, e[1:]))


ready = {}


def function(kind, p):
    """("^", inputs, inverted) for exclusive ors, else the expression."""
    if (kind, p) not in ready:
        e = parse(func[kind][p])
        i = sorted(inputs(e))
        t = [value(e, {x: k >> n & 1 for n, x in enumerate(i)}) ^ (k.bit_count() & 1) for k in range(1 << len(i))]
        ready[kind, p] = ("^", i, t[0]) if len(i) > 1 and len(set(t)) == 1 else e
    return ready[kind, p]


# ---- the netlist
text = re.sub(r"\(\*.*?\*\)|/\*.*?\*/|//[^\n]*", " ", open(netlist).read(), flags=re.S)
TOKEN = re.compile(r"\\\S+|[A-Za-z_$][\w$]*|\d+'[bhd][0-9a-fA-F]+|\d+|[()\[\]{}:;,.=]")
modules = {}
for m in re.finditer(r"\bmodule\s+(\\\S+|\w+)\s*\(.*?\)\s*;(.*?)\bendmodule", text, re.S):
    modules[m[1].lstrip("\\")] = m[2]
del text
nodes, names, lines = {"$one": 0}, ["$one"], []


def node(n):
    k = nodes.get(n)
    if k is None:
        k = nodes[n] = len(names)
        names.append(n)
    return k


def new():
    names.append("")
    return len(names) - 1


def flat(module, prefix, ports):
    """Gates of a module; ports: name -> list of nodes, lowest bit first."""
    width, inst = {}, []
    for s in modules[module].split(";"):
        w = TOKEN.findall(s)
        if not w:
            continue
        if w[0] in ("wire", "input", "output", "inout"):
            r = None
            i = 1
            while i < len(w):
                if w[i] == "[":
                    r = int(w[i + 1]), int(w[i + 3])
                    i += 5
                elif w[i] in (",", "wire"):
                    i += 1
                else:
                    width[w[i].lstrip("\\")] = r
                    i += 1
        elif w[0] == "assign":
            inst.append((None, None, w[1:]))
        else:
            inst.append((w[0].lstrip("\\"), w[1].lstrip("\\"), w[2:]))

    def bit(n, i):
        if n in ports:
            r = width[n]
            return ports[n][i - min(r) if r else 0]
        return node(f"{prefix}{n}" + (f"[{i}]" if width.get(n) else ""))

    def bits(w):
        """The nets of an expression of names, bits, ranges, constants and { }, lowest first; constants are "0" and "1"."""
        r, i = [], 0
        while i < len(w):
            x = w[i]
            if x in "{},":
                i += 1
                continue
            if m := re.fullmatch(r"(\d+)'([bhd])(\w+)", x):
                v = int(m[3], {"b": 2, "h": 16, "d": 10}[m[2]])
                r.append(["01"[v >> k & 1] for k in range(int(m[1]))])
                i += 1
                continue
            n = x.lstrip("\\")
            i += 1
            if i < len(w) and w[i] == "[":
                a = int(w[i + 1])
                b = int(w[i + 3]) if w[i + 2] == ":" else a
                i += 5 if w[i + 2] == ":" else 3
                r.append([bit(n, k) for k in range(b, a + 1)])
            else:
                q = width.get(n)
                r.append([bit(n, k) for k in range(min(q), max(q) + 1)] if q else [bit(n, 0)])
        return [x for part in reversed(r) for x in part]

    for kind, name, w in inst:
        if kind is None:
            e = w.index("=")
            for y, x in zip(bits(w[:e]), bits(w[e + 1:]), strict=True):
                lines.append(f"& {y} 0 0 0 0 {1 - int(x)}" if type(x) is str else f"& {y} {x} 0 0 0 0")
            continue
        con, i = {}, 1
        while w[i] != ")" and i < len(w):
            if w[i] == ".":
                p, depth, j = w[i + 1].lstrip("\\"), 0, i + 3
                while depth or w[j] != ")":
                    j += 1
                con[p] = bits(w[i + 3:j])
                i = j
            i += 1
        if kind in modules:
            flat(kind, f"{prefix}{name}.", con)
            continue
        one = {p: x[0] for p, x in con.items() if x}

        def net(p):
            x = one[p]
            if type(x) is str:                              # a constant at a pin of a flip-flop or clock gate
                y = new()
                lines.append(f"& {y} 0 0 0 0 {1 - int(x)}")
                return y
            return x
        assert KIT.match(kind), kind
        if kind.startswith("ICG"):
            lines.append(f"G {one['GCLK']} {one['CLK']} {net('ENA')} {net('SE')}")
        elif kind.startswith("DFFHQN"):
            lines.append(f"D {one['QN']} {net('D')} 1 {one['CLK']} -1 -1")
        elif kind.startswith("DFFASRHQN"):                  # QN goes to 1 with RESETN = 0 and to 0 with SETN = 0
            lines.append(f"D {one['QN']} {net('D')} 1 {one['CLK']} {net('RESETN')} {net('SETN')}")
        else:
            assert kind in func, kind
            for p in func[kind]:
                if p in one:
                    gate(one[p], function(kind, p), one)


def gate(y, e, one):
    def lit(x):
        """(node, inverted) or constant 0, 1 as (0, 1), (0, 0)."""
        x = one.get(x, x)
        return (0, 1 - int(x)) if type(x) is str else (x, 0)

    if e[0] == "^":
        xs, inv = [lit(x) for x in e[1]], e[2]
        a, i = xs[0]
        for k, (b, j) in enumerate(xs[1:]):
            last = k == len(xs) - 2
            t = y if last else new()
            lines.append(f"^ {t} {a} {b} {i ^ j ^ (inv if last else 0)}")
            a, i = t, 0
        return

    def walk(e, y=None, inv=0):
        """Literal of an expression; with y: the result, inverted if inv, goes to the node y."""
        if type(e) is str:
            n, i = lit(e)
            if y is not None:
                lines.append(f"& {y} {n} 0 {i} 0 {inv}")
            return n, i
        if e[0] == "!":
            n, i = walk(e[1], y, inv ^ 1)
            return n, i ^ 1
        assert e[0] in "*+"
        o = e[0] == "+"
        (a, i), (b, j) = walk(e[1]), walk(e[2])
        t = new() if y is None else y
        lines.append(f"& {t} {a} {b} {i ^ o} {j ^ o} {o ^ inv if y is not None else 0}")
        return t, int(o)
    walk(e, y)


names_of_top = modules[top]
flat(top, "", {})
with open(out, "w") as f:
    f.writelines(l + "\n" for l in lines)
    f.writelines(f"N {k} {n}\n" for k, n in enumerate(names) if n)
print(f"{len(lines)} lines, {len(names)} nodes")
