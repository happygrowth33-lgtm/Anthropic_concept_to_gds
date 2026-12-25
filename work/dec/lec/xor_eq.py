#!/usr/bin/env python3
"""Compares two networks of the same block (blif files of lec_rtl.py: AND gates and inverters, registers cut out) that hold large XOR trees.

  xor_eq.py <first.blif> <second.blif> <folder> [<yosys-abc> [<seconds for each group>]]

A SAT solver cannot see that two parity trees over 286 inputs are the same when their gates are grouped in another way. Here every node gets a normal
form, a sum (XOR) of products of variables: sums and products do not depend on the grouping of the gates, so equal trees get equal forms. A form is
kept as the XOR of random numbers, one for each product; two different forms get the same number with a chance below 2^-200. Equal forms are equal
functions; different forms can be equal as well (a product that would get too long is a variable of its own), so there are four steps for each group
of outputs (150 bits of a register):
  1  forms with short products only: fast, and enough for most outputs
  2  outputs that are left: every value of the few forms, or of the few inputs, that they are made of
  3  outputs that are left: forms in which a long sum can be a factor. It is one variable then, but the number of its product is that of the
     products written out, so that a (b + c) = a b + a c is seen for long b and c, too (products in a Galois field)
  4  the rest goes to a SAT solver. Wherever forms agree the second network gets the gates of the first, so the solver sees only the difference.
Writes <folder>/xor_eq.json: equal true, false (with outputs that differ) or null (not decided).
"""
import functools
import json
import operator
import random
import re
import resource
import subprocess
import sys
import time

PART = 150                                              # so many bits of a register go into one group
SMALL = 22                                              # step 2 with up to so many variables
t0 = time.time()


def say(*x):
    print(f"{time.time() - t0:.0f} s ", *x, flush=True)


class Forms:
    """Normal forms, common to both networks. A literal is 2 * form + inverted; form 0 is the constant 0."""

    def __init__(self, short, most, lim, keep):
        self.rnd = random.Random(20261225)
        self.short = short                              # a sum of more products is one variable when it is a factor (see part)
        self.most = most                                # a product of sums is multiplied out up to so many products
        self.lim = lim                                  # a product that holds variables for long sums is written out for its number up to so many
        self.keep = keep                                # the products of a sum are listed up to so many
        self.sig, self.of, self.terms = [0], {0: 0}, [()]
        self.factors = {}                               # literal -> set of literals, if it was made as a product
        self.mono_id, self.mono_vars, self.mono_sig = {}, [], []             # a product is a set of variables
        self.mono_flat = []                             # the products that it is the sum of, once its long sums are written out
        self.vars = {}                                  # name of an input or set of literals -> its form
        self.parts, self.symbol = {}, {}                # variable of a long sum -> its products; form -> the product that is only this variable
        self.key = {}                                   # variable of a product -> set of literals
        self.count = self.deep = 0

    def mono(self, vars_, number=None):
        k = self.mono_id.get(vars_)
        if k is None:
            flat = None
            long_ = [v for v in vars_ if v in self.parts] if number is None else ()
            if long_:
                n = 1
                for v in long_:
                    n *= len(self.parts[v])
                if n <= self.lim:                       # its number is that of the products written out
                    v = min(long_, key=lambda v: len(self.parts[v]))
                    rest, flat = vars_ - {v}, set()
                    for m in self.parts[v]:
                        flat ^= set(self.mono_flat[self.mono(self.mono_vars[m] | rest)])
                    number = 0
                    for m in flat:
                        number ^= self.mono_sig[m]
            k = self.mono_id[vars_] = len(self.mono_vars)
            self.mono_vars.append(vars_)
            self.mono_sig.append(self.rnd.getrandbits(256) if number is None else number)
            self.mono_flat.append((k,) if flat is None else tuple(flat))
        return k

    def form(self, sig, ts):
        f = self.of.get(sig)
        if f is None:
            f = self.of[sig] = len(self.sig)
            self.sig.append(sig)
            self.terms.append(ts)
        elif len(ts) < len(self.terms[f]):
            self.terms[f] = ts
        return f

    def variable(self, key):
        """The form that is one variable: key is the name of an input or a set of literals whose product it is."""
        v = self.vars.get(key)
        if v is None:
            self.count += 1
            m = self.mono(frozenset((self.count,)))
            v = self.vars[key] = self.form(self.mono_sig[m], (m,))
            if type(key) is frozenset:
                self.factors[v << 1] = self.key[self.count] = key
        return v

    def add(self, a, b, c=0):
        """Literal a + b + c."""
        fa, fb = a >> 1, b >> 1
        c ^= (a ^ b) & 1
        if not fa or not fb:
            return (fa or fb) << 1 | c
        if fa == fb:
            return c
        s = self.sig[fa] ^ self.sig[fb]
        f = self.of.get(s)
        if f is None or len(self.terms[f]) > self.short:
            ts = set(self.symbol.get(fa) or self.terms[fa]) ^ set(self.symbol.get(fb) or self.terms[fb])
            f = self.form(s, tuple(ts if len(ts) <= self.keep else {*self.part(fa)} ^ {*self.part(fb)}))
        return f << 1 | c

    def part(self, f):
        """The products whose sum the form is, for use as a factor. A long sum is one variable there. The number of a product that holds one such
        variable is that of the products written out: a (b + c) = a b + a c is seen for long sums b and c, too, while products of two long sums, which
        are there for a moment only (x + y = not (x y) and not (not x, not y)), do not have to be written out."""
        t = self.terms[f]
        if len(t) <= self.short:
            return t
        r = self.symbol.get(f)
        if r is None:
            self.count += 1
            v = self.count
            r = self.symbol[f] = (self.mono(frozenset((v,)), self.sig[f]),)
            flat = set()
            for m in t:
                flat ^= set(self.mono_flat[m])
            if len(flat) <= self.lim:
                self.parts[v] = self.mono_flat[r[0]] = tuple(flat)
        return r

    def product(self, lits):
        """Literal of the product of literals (a set, no constants, no pair x and not x)."""
        sums, n = [], 1
        for l in lits:
            t = self.part(l >> 1)
            n *= len(t) + (l & 1)
            if n > self.most:
                return self.variable(frozenset(lits)) << 1
            sums.append([self.mono_vars[m] for m in t] + [frozenset()] * (l & 1))
        acc = {frozenset()}                             # the empty set is the constant 1
        for f in sums:
            out = set()
            for x in acc:
                for y in f:
                    out ^= {x | y}
            acc = out
        c = 0
        if frozenset() in acc:
            acc.discard(frozenset())
            c = 1
        ids = [self.mono(x) for x in acc]
        s = 0
        for k in ids:
            s ^= self.mono_sig[k]
        r = self.form(s, tuple(ids)) << 1 | c
        if r > 1 and len(lits) > 1 and r not in self.factors:
            self.factors[r] = frozenset(lits)
        return r

    def flat(self, *lits):
        """The literals whose product is the product of these; None if it is constant 0."""
        s = set()
        for l in lits:
            if l > 1:
                s.update(self.factors.get(l, (l,)))
            elif not l:
                return None
        return None if any(l ^ 1 in s for l in s) else s

    def times(self, *lits):
        """Literal of the product of literals. Pairs of inverted products become shorter first, whatever their length:
          not (x y) and not (not x, not y) = x + y                 two products that exclude each other are a sum
          not (c a) and not (c b) = not (c, not (not a, not b))    a common factor stands only once"""
        s = self.flat(*lits)
        self.deep += 1
        try:
            return self.shorter(s)
        finally:
            self.deep -= 1

    def shorter(self, s):
        if self.deep > 8:                               # a product can have two sets of factors, and the rules then turn one into the other for ever
            return self.product(frozenset(s)) if s else 1 if s is not None else 0
        while s and len(s) > 1:
            turned = [(l, self.factors[l ^ 1]) for l in s if l ^ 1 in self.factors]
            for l, f, m, g in ((l, f, m, g) for i, (l, f) in enumerate(turned) for m, g in turned[:i]):
                r = self.either(f, g)
                if r is None and f & g:
                    c = f & g
                    r = self.times(self.times(self.times(*(f - c)) ^ 1, self.times(*(g - c)) ^ 1) ^ 1, *c)
                if r is not None:
                    r ^= 1
                    f = self.factors.get(r, (r,))
                    s = s - {l, m} | set((r,) if l in f and m in f else f) - {1}
                    if 0 in s or any(x ^ 1 in s for x in s):
                        return 0
                    break
            else:
                return self.product(frozenset(s))
        return 0 if s is None else s.pop() if s else 1

    def either(self, a, b, *raw):
        """Literal of (product of a) + (product of b), sets of literals, if the two products exclude each other as far as one can see, else None: XOR
        gates and selections are of this kind, also with a factor that stands in both. raw: the same two products as two literals each."""
        found = None
        if raw:
            p, q, r, s = raw
            for x, u, y, w in (p, q, r, s), (p, q, s, r), (q, p, r, s), (q, p, s, r):
                if x ^ y == 1:                          # x u + (1 + x) w = x (u + w) + w
                    k = self.add(u, w)
                    if k < 2:
                        return self.add(x if k else 0, w)
                    found = x, k, w, ()
        if a is None or b is None:
            return None
        c = a & b
        a, b = a - c, b - c
        for a, b in (a, b), (b, a):
            for y in b:
                f = set(self.factors.get(y ^ 1, (y ^ 1,)))
                if f <= a:                              # the product of a holds the opposite of y
                    w = self.times(*(b - {y}))
                    k = self.add(self.times(*(a - f)), w)
                    if k < 2:
                        return self.times(self.add(y ^ 1 if k else 0, w), *c)
                    found = found or (y ^ 1, k, w, c)
        if found:
            x, k, w, c = found
            return self.times(self.add(self.times(x, k), w), *c)


class Net:
    def __init__(self, path):
        self.id, self.names = {}, []
        self.fan = []                                   # node -> two literals of an AND gate, one of a buffer or inverter, -1 input, -2 or -3 constant 0 or 1
        self.inputs, self.outputs = [], []
        text = open(path)
        line = text.readline()
        while line:
            while line.endswith("\\\n"):
                line = line[:-2] + " " + text.readline()
            if line.startswith(".names"):
                w = [self.node(x) for x in line.split()[1:]]
                line = text.readline()
                rows = []
                while line and not line.startswith("."):
                    r = line.split()
                    if r and not r[0].startswith("#"):
                        rows.append(r)
                    line = text.readline()
                self.gate(w, rows)
                continue
            if line.startswith(".inputs"):
                self.inputs += line.split()[1:]
            elif line.startswith(".outputs"):
                self.outputs += line.split()[1:]
            elif line.split() and line.split()[0] not in (".model", ".end") and not line.startswith("#"):
                raise SystemExit(f"{path}: {line[:80]}")
            line = text.readline()
        for n in self.inputs:
            self.fan[self.node(n)] = -1

    def node(self, name):
        k = self.id.get(name)
        if k is None:
            k = self.id[name] = len(self.names)
            self.names.append(name)
            self.fan.append(None)
        return k

    def gate(self, w, rows):
        y = w[-1]
        if len(w) == 1 and len(rows) < 2:
            self.fan[y] = -3 if rows and rows[0][0] == "1" else -2
        elif len(w) == 2 and len(rows) == 1 and rows[0][1] == "1" and rows[0][0] in "01":
            self.fan[y] = w[0] << 1 | (rows[0][0] == "0")
        elif len(w) == 3 and len(rows) == 1 and rows[0][1] == "1" and "-" not in rows[0][0]:
            self.fan[y] = (w[0] << 1 | (rows[0][0][0] == "0"), w[1] << 1 | (rows[0][0][1] == "0"))
        else:
            raise SystemExit(f"neither AND gate nor inverter: {self.names[y]} {rows}")

    def through(self, l):
        """Past buffers and inverters: literal of an AND gate, an input or a constant."""
        while True:
            f = self.fan[l >> 1]
            if type(f) is not int or f < 0:
                return l
            l = f ^ (l & 1)

    def order(self, roots):
        """The AND gates under some nodes, each after the gates in front of it."""
        done, seen, stack = [], set(), [self.through(r << 1) >> 1 for r in roots]
        while stack:
            n = stack.pop()
            if n < 0:
                done.append(~n)
            elif n not in seen:
                seen.add(n)
                f = self.fan[n]
                if f is None:
                    raise SystemExit(f"{self.names[n]} has no driver")
                if type(f) is tuple:
                    stack.append(~n)
                    stack += [self.through(x) >> 1 for x in f]
        return done

    def evaluate(self, forms, outs):
        """The form of every gate in the cones of the outputs."""
        self.forms, self.val = forms, {}
        for n in self.order(self.id[o] for o in outs):
            a, b = self.fan[n]
            self.val[n] = self.both(a, b)
        return self

    def lit(self, l):
        """The form (literal) of a literal of the network."""
        l = self.through(l)
        n, i = l >> 1, l & 1
        f = self.fan[n]
        if type(f) is tuple:
            return self.val[n] ^ i
        return i ^ (f == -3) if f < -1 else self.forms.variable(self.names[n]) << 1 | i

    def out(self, o):
        return self.lit(self.id[o] << 1)

    def both(self, a, b):
        g, fan = self.forms, self.fan
        a, b = self.through(a), self.through(b)
        if a & 1 and b & 1 and type(fan[a >> 1]) is tuple and type(fan[b >> 1]) is tuple:
            raw = [*map(self.lit, fan[a >> 1] + fan[b >> 1])]
            r = g.either(g.flat(*raw[:2]), g.flat(*raw[2:]), *raw)
            if r is not None:
                return r ^ 1
        return g.times(self.lit(a), self.lit(b))


def cut_cone(net, common, o):
    """The gates under an output down to forms that exist in both networks, inputs and constants, each after those in front of it; and these forms."""
    done, cuts, seen, stack = [], set(), set(), [net.through(net.id[o] << 1) >> 1]
    while stack:
        n = stack.pop()
        if n < 0:
            done.append(~n)
        elif n not in seen:
            seen.add(n)
            if type(net.fan[n]) is not tuple or net.val[n] >> 1 in common:
                cuts.add(net.lit(n << 1) >> 1)
            else:
                stack.append(~n)
                stack += [net.through(x) >> 1 for x in net.fan[n]]
    return done, cuts - {0}


def table(net, order, given, o, full):
    """All values of an output as one long number; given: form -> its values."""
    v = {}

    def value(l):
        l = net.through(l)
        n = l >> 1
        if n not in v:
            x = net.lit(n << 1)
            v[n] = (given[x >> 1] if x > 1 else 0) ^ (full if x & 1 else 0)
        return v[n] ^ (full if l & 1 else 0)
    for n in order:
        a, b = net.fan[n]
        v[n] = value(a) & value(b)
    return value(net.id[o] << 1)


def values(k, n):
    """Variable k of n as a long number: bit i is the value of bit k of i."""
    x, size = ((1 << (1 << k)) - 1) << (1 << k), 2 << k
    while size < 1 << n:
        x |= x << size
        size *= 2
    return x


def by_sums(g, cuts):
    """Tables for the forms of a cut: a form that is the sum of others gets no variable of its own."""
    base, made = [], {}
    for f in sorted(cuts, key=lambda f: len(g.terms[f])):
        s, m = g.sig[f], {f}
        for x, y in base:
            if s ^ x < s:
                s, m = s ^ x, m ^ y
        made[f] = m - {f}
        if s:
            made[f] = {f}
            base.append((s, m))
            base.sort(key=lambda x: -x[0])
            if len(base) > SMALL:
                return None
    v = [f for f, m in made.items() if m == {f}]
    given = {f: values(k, len(v)) for k, f in enumerate(v)}
    for f, m in made.items():
        if f not in given:
            given[f] = functools.reduce(operator.xor, (given[x] for x in m), 0)
    return len(v), given, g.input_forms.issuperset(v)


def by_products(g, cuts):
    """The same for forms with few products. A variable for a product of literals is taken to pieces, such that the pieces of all of them are the same or
    have no literal in common: the product of ten and the product of twenty with those ten among them are then p and p q."""
    if any(len(g.terms[f]) > 8 for f in cuts):
        return None
    vars_ = {v for f in cuts for m in g.terms[f] for v in g.mono_vars[m]}
    where = {}
    for v in vars_:
        for l in g.key.get(v, ()):
            where.setdefault(l, []).append(v)
    pieces = {}                                         # variables that hold the piece -> its number
    for l, vs in where.items():
        pieces.setdefault(frozenset(vs), len(pieces))
    alone = [v for v in vars_ if v not in g.key]
    n = len(pieces) + len(alone)
    if n > SMALL:
        return None
    full = (1 << (1 << n)) - 1
    val = {v: values(len(pieces) + k, n) for k, v in enumerate(alone)}
    for vs, k in pieces.items():
        for v in vs:
            val[v] = val.get(v, full) & values(k, n)
    given = {}
    for f in cuts:
        given[f] = 0
        for m in g.terms[f]:
            given[f] ^= functools.reduce(operator.and_, (val[v] for v in g.mono_vars[m]), full)
    return n, given, False


def few(a, b, common, o):
    """Step 2. True: the same for all values. False: different, though every variable is an input. None: not decided."""
    for cut in (common, frozenset()):
        (oa, ca), (ob, cb) = cut_cone(a, cut, o), cut_cone(b, cut, o)
        for way in (by_sums, by_products):
            r = way(a.forms, ca | cb)
            if r and (len(oa) + len(ob)) << r[0] < 1 << 31:                      # up to 256 MB
                n, given, inputs = r
                full = (1 << (1 << n)) - 1
                if table(a, oa, given, o, full) == table(b, ob, given, o, full):
                    return True
                if inputs:
                    return False
    return None


def write_rest(a, b, common, outs, path):
    """Step 4: the first network as it is, the second one with the gates of the first for every form that exists in both."""
    at = {}
    for n, v in a.val.items():
        if v >> 1 in common:
            at.setdefault(v >> 1, (n, v & 1))
    names, own, cuts = {}, {}, set()
    for o in outs:
        order, c = cut_cone(b, common, o)
        own.update(dict.fromkeys(order))
        cuts |= c

    def name(net, tag, l):
        l = net.through(l)
        n, i = l >> 1, l & 1
        f = net.fan[n]
        if type(f) is int:
            return (names.setdefault(net.names[n], f"i{len(names)}"), i) if f == -1 else ("one", i ^ (f == -2))
        v = net.val[n]
        if v < 2:
            return "one", v ^ i ^ 1
        if tag == "b" and v >> 1 in at:
            m, j = at[v >> 1]
            return f"a{m}", i ^ (v & 1) ^ j
        return f"{tag}{n}", i

    def gates(net, tag, nodes):
        for n in nodes:
            (x, i), (y, j) = (name(net, tag, l) for l in net.fan[n])
            yield f".names {x} {y} {tag}{n}\n{1 - i}{1 - j} 1\n"

    ga = list(gates(a, "a", a.order(a.id[o] for o in outs)))
    gb = list(gates(a, "a", a.order(at[f][0] for f in cuts if f in at))) + list(gates(b, "b", own))
    ends = [[name(net, tag, net.id[o] << 1) for o in outs] for net, tag in ((a, "a"), (b, "b"))]
    for k, (g, e) in enumerate(((ga, ends[0]), (gb, ends[1]))):
        with open(f"{path}_{'ab'[k]}.blif", "w") as f:
            f.write(".model rest\n.inputs " + " ".join(names.values()) + "\n.outputs " + " ".join(f"o{n}" for n in range(len(outs))) + "\n.names one\n1\n" + "".join(g))
            f.write("".join(f".names {x} o{n}\n{1 - i} 1\n" for n, (x, i) in enumerate(e)) + ".end\n")
    return len(ga), len(own), len(names)


def forms_of(a, b, outs, forms, twice=False):
    """Forms of both networks; the outputs that are left, and the forms of gates that exist in both."""
    for _ in range(twice + 1):                          # the second time it is known which long sums are factors: longer sums refer to them
        a.evaluate(forms, outs)
        b.evaluate(forms, outs)
    forms.input_forms = {f for k, f in forms.vars.items() if type(k) is str}
    common = {v >> 1 for v in a.val.values()} & {v >> 1 for v in b.val.values()}
    return [o for o in outs if a.out(o) != b.out(o)], common


def kinds(outs):
    r = {}
    for o in outs:
        k = re.sub(r"\d+", "#", o)
        r[k] = r.get(k, 0) + 1
    return ", ".join(f"{k} {n}" for k, n in sorted(r.items(), key=lambda x: -x[1])[:14]) or "nothing"


def main():
    first, second, folder = sys.argv[1:4]
    abc, limit = sys.argv[4] if len(sys.argv) > 4 else None, int(sys.argv[5]) if len(sys.argv) > 5 else 300
    a, b = Net(first), Net(second)
    outs = a.outputs
    if sorted(outs) != sorted(b.outputs):
        raise SystemExit(f"outputs differ: {sorted(set(outs) ^ set(b.outputs))[:6]}")
    say(f"{len(outs)} outputs, {len(a.inputs)} and {len(b.inputs)} inputs, {len(a.names)} and {len(b.names)} nodes")
    row = {"equal": None, "outputs": len(outs), "by_form": 0, "by_all_values": 0, "by_form_with_long_factors": 0, "by_sat": 0}
    wrong, undecided, groups = [], [], {}
    for o in outs:
        w = re.fullmatch(r"(.*?)((?:\[\d+\])+)(.*)", o)
        k = [int(x) for x in re.findall(r"\d+", w[2])] if w else [0]
        groups.setdefault((w[1] + w[3] if w else o, *k[:-1], k[-1] // PART), []).append(o)
    for k, (group, left) in enumerate(sorted(groups.items())):
        found = []
        for step, forms, twice in (1, Forms(64, 80, 1, 128), False), (3, Forms(4, 4096, 1024, 4096), True):
            n = len(left)
            left, common = forms_of(a, b, left, forms, twice)
            row["by_form" if step == 1 else "by_form_with_long_factors"] += n - len(left)
            found.append(n - len(left))
            rest = []
            for o in left:
                x = few(a, b, common, o)
                if x is None:
                    rest.append(o)
                elif x:
                    row["by_all_values"] += 1
                else:
                    wrong.append(o)
            found.append(len(left) - len(rest))
            left = rest
            if not left:
                break
        text = f"{'.'.join(map(str, group))}: {'+'.join(map(str, found))}"
        if left:
            size = write_rest(a, b, common, left, f"{folder}/rest{k}")
            text += f", {len(left)} left; rest{k}: {size[0]} gates in the first network, {size[1]} own gates in the second, {size[2]} inputs"
            word = "not decided"
            if abc:
                r = subprocess.run(["timeout", "-s", "KILL", str(limit + 60), abc, "-c", f"cec -T {limit} {folder}/rest{k}_a.blif {folder}/rest{k}_b.blif"],
                                   capture_output=True, text=True).stdout
                word = "equal" if "Networks are equivalent" in r else "different" if "NOT EQUIVALENT" in r else word
                text += f": {word}"
            if word == "equal":
                row["by_sat"] += len(left)
            elif word == "different":
                m = re.search(r"at least \d+ outputs:((?: +o\d+)+)", r)
                wrong += [left[int(x[1:])] for x in m[1].split()] if m else left
            else:
                undecided += left
        if left or len(found) > 2 or k % 20 == 0:
            say(text)
    row["different"], row["not_decided"] = wrong, undecided
    row["equal"] = False if wrong else None if undecided else True
    row["seconds"], row["memory_mb"] = round(time.time() - t0), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10
    json.dump(row, open(f"{folder}/xor_eq.json", "w"), indent=1)
    say(f"left: {kinds(undecided)}; different: {kinds(wrong)}")
    say(json.dumps(row)[:600])
    sys.exit(0 if row["equal"] else 1)


if __name__ == "__main__":
    main()
