"""Readers for the places that a rule can name. Nothing here runs a bench or a model: files are only read.

  sv_file(path)          constants of a SystemVerilog file: localparam, parameter, members of an enum
  Sv(text, names).run()  value of a constant expression in SystemVerilog, also used for the expressions in the rule files
  py_file(path)          constants at the top level of a Python file
"""
import ast
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Unreadable(Exception):
    """The place exists, but its value cannot be worked out: counts as a failure."""


# ------------------------------------------------------------------------------------------- SystemVerilog
TOKEN = re.compile(r"\s*(?:(\d[\d_]*)?'(s?[bodhBODH])\s*([0-9a-fA-F_xXzZ?]+)|'([01])|(\d[\d_]*\.\d+|\d[\d_]*)|"
                   r"(\$?[A-Za-z_]\w*(?:::\w+)?)|(\*\*|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%<>!~&|^?:(){}\[\],]|'))")
BASE = {"b": 2, "o": 8, "d": 10, "h": 16}
LEVELS = [["||"], ["&&"], ["|"], ["^"], ["&"], ["==", "!="], ["<", "<=", ">", ">="], ["<<", ">>"], ["+", "-"], ["*", "/", "%"], ["**"]]


class V:
    """A number and its width in bits (None: 32 or more, as an int)."""
    def __init__(self, n, w=None, ones=False):
        self.n, self.w, self.ones = n, w, ones          # ones: '1, as wide as it is needed


class Sv:
    """Constant expressions: numbers, names, casts, $clog2, concatenations, bit slices, the usual operators."""
    def __init__(self, text, names=lambda n: None):
        self.text, self.names, self.t, self.i, pos = text, names, [], 0, 0
        text = text.strip()
        while pos < len(text):
            m = TOKEN.match(text, pos)
            if not m or m.end() == pos:
                raise Unreadable(f"cannot read '{text[pos:pos + 20]}'")
            self.t.append(m)
            pos = m.end()

    def peek(self):
        return self.t[self.i][7] if self.i < len(self.t) else None

    def take(self, want=None):
        if self.i >= len(self.t) or (want and self.t[self.i][7] != want):
            raise Unreadable(f"'{want}' expected in '{self.text}'")
        self.i += 1
        return self.t[self.i - 1]

    def run(self):
        v = self.cond()
        if self.i != len(self.t):
            raise Unreadable(f"more than one expression in '{self.text}'")
        return v

    def cond(self):
        c = self.level(0)
        if self.peek() != "?":
            return c
        self.take()
        a = self.cond()
        self.take(":")
        b = self.cond()
        return a if c.n else b

    def level(self, k):
        if k == len(LEVELS):
            return self.unary()
        a = self.level(k + 1)
        while self.peek() in LEVELS[k]:
            op = self.take()[7]
            b = self.level(k + 1)
            x, y = self.fit(a, b)
            w = None if a.w is None or b.w is None else max(a.w, b.w)
            if op in ("/", "%") and not y:
                raise Unreadable(f"division by 0 in '{self.text}'")
            if op == "/":
                n = x / y if isinstance(x, float) or isinstance(y, float) else x // y
            else:
                n = {"||": lambda: int(bool(x) or bool(y)), "&&": lambda: int(bool(x) and bool(y)), "|": lambda: x | y, "^": lambda: x ^ y,
                     "&": lambda: x & y, "==": lambda: int(x == y), "!=": lambda: int(x != y), "<": lambda: int(x < y), "<=": lambda: int(x <= y),
                     ">": lambda: int(x > y), ">=": lambda: int(x >= y), "<<": lambda: x << y, ">>": lambda: x >> y, "+": lambda: x + y,
                     "-": lambda: x - y, "*": lambda: x * y, "%": lambda: x % y, "**": lambda: x ** y}[op]()
            a = V(n, 1 if k in (0, 1, 5, 6) else a.w if op in ("<<", ">>") else w)
        return a

    @staticmethod
    def fit(a, b):
        """'1 takes the width of the other side."""
        x = (1 << b.w) - 1 if a.ones and b.w else a.n
        y = (1 << a.w) - 1 if b.ones and a.w else b.n
        return x, y

    def unary(self):
        op = self.peek()
        if op in ("-", "+", "!", "~", "&", "|", "^"):
            self.take()
            v = self.unary()
            if op == "!":
                return V(int(not v.n), 1)
            if op == "~":
                if v.w is None:
                    raise Unreadable(f"~ without a width in '{self.text}'")
                return V(~v.n & (1 << v.w) - 1, v.w)
            if op == "&":
                return V(int(v.ones or v.w is not None and v.n == (1 << v.w) - 1), 1)
            if op == "|":
                return V(int(v.n != 0), 1)
            if op == "^":
                return V(bin(v.n).count("1") & 1, 1)
            return V(-v.n if op == "-" else v.n, v.w)
        return self.primary()

    def primary(self):
        m = self.take()
        if m[2]:                                            # 4'hA, 'h10
            if re.search("[xXzZ?]", m[3]):
                raise Unreadable(f"unknown bits in '{self.text}'")
            v = V(int(m[3].replace("_", ""), BASE[m[2][-1].lower()]), int(m[1].replace("_", "")) if m[1] else None)
        elif m[4]:                                          # '0, '1
            v = V(int(m[4]), None, m[4] == "1")
        elif m[5]:
            v = V(float(m[5].replace("_", "")) if "." in m[5] else int(m[5].replace("_", "")))
            if self.peek() == "'":                          # 8'(x)
                return self.cast(v.n)
        elif m[6] in ("$clog2", "round"):                   # round only in the conversions of a rule file
            self.take("(")
            n = self.cond().n
            self.take(")")
            return V(round(n) if m[6] == "round" else (n - 1).bit_length() if n > 1 else 0)
        elif m[6]:
            v = self.names(m[6])
            if v is None:
                raise Unreadable(f"{m[6]} is not known in '{self.text}'")
            if not isinstance(v, V):
                v = V(v)
            if self.peek() == "'":                          # W'(x)
                return self.cast(v.n)
        elif m[7] == "(":
            v = self.cond()
            self.take(")")
        elif m[7] == "{":
            return self.join()
        else:
            raise Unreadable(f"unexpected '{m[7]}' in '{self.text}'")
        while self.peek() == "[":                           # d[27:24], d[0]
            self.take()
            hi = lo = self.cond().n
            if self.peek() == ":":
                self.take()
                lo = self.cond().n
            self.take("]")
            v = V(v.n >> lo & (1 << hi - lo + 1) - 1, hi - lo + 1)
        return v

    def cast(self, w):
        self.take("'")
        self.take("(")
        v = self.cond()
        self.take(")")
        if v.ones:
            return V((1 << w) - 1, w)
        return V(int(v.n) & (1 << w) - 1, w)

    def join(self):
        parts = []
        first = self.cond()
        if self.peek() == "{":                              # {8{x}}
            self.take()
            v = self.join()
            self.take("}")
            parts = [v] * first.n
        else:
            parts = [first]
            while self.peek() == ",":
                self.take()
                parts.append(self.cond())
            self.take("}")
        n = w = 0
        for p in parts:
            if p.w is None:
                raise Unreadable(f"a part without a width in '{self.text}'")
            n, w = n << p.w | p.n, w + p.w
        return V(n, w)


def sv_value(text, **names):
    """Value of an expression of a rule file, with the given names."""
    return Sv(text, lambda n: names.get(n)).run().n


def bare(text):
    """Source text without comments and strings; the number of lines stays."""
    keep = lambda m: "\n" * m[0].count("\n") if m[0][0] == "/" else '""'
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', keep, text, flags=re.S)


def split(text, sep=","):
    """Splits at separators that stand in no bracket."""
    out, depth, last = [], 0, 0
    for i, c in enumerate(text):
        depth += (c in "([{") - (c in ")]}")
        if c == sep and depth == 0:
            out.append(text[last:i])
            last = i + 1
    return out + [text[last:]]


class SvFile:
    """Constants of one file. `at` has the line of each; packages that the file imports are looked up in its folder and in rtl/."""
    DECL = re.compile(r"\b(localparam|parameter)\b((?:\s+(?!\w+\s*=)(?:\w+(?:::\w+)?|\[[^\]]*\]))*)\s*(\w+)\s*(\[[^\]]*\]\s*)?=")

    def __init__(self, path):
        self.path = Path(path)
        self.raw = self.path.read_text()
        self.text = bare(self.raw)
        self.expr, self.width, self.at, self.kind, self.done = {}, {}, {}, {}, {}
        self.packages = re.findall(r"\b(\w+)::\*", self.text)
        for m in self.DECL.finditer(self.text):
            if m[4] or re.search(r"\btype\b", m[2]):
                continue                                    # arrays and types are no single numbers
            end, depth = m.end(), 0
            while end < len(self.text):                     # to the ; or the ) or , that ends it
                c = self.text[end]
                if c in "([{":
                    depth += 1
                elif c in ")]}":
                    if depth == 0:
                        break
                    depth -= 1
                elif c == ";" and depth == 0:
                    break
                end += 1
            parts = split(self.text[m.end():end])
            w = re.search(r"\[(.+?):0\]", m[2])
            width = w[1] if w else "0" if re.search(r"\b(logic|bit)\b", m[2]) and "[" not in m[2] else None
            name, line = m[3], self.text.count("\n", 0, m.start(3)) + 1
            self.add(name, parts[0], width, line, m[1])
            for p in parts[1:]:                             # localparam logic [3:0] A = 4'h0, B = 4'h1;
                q = re.match(r"\s*(\w+)\s*=(.*)", p, re.S)
                if not q:
                    break                                   # the next parameter of a list has its own keyword
                self.add(q[1], q[2], width, line, m[1])
        for m in re.finditer(r"\benum\b([^{;]*)\{([^}]*)\}", self.text):
            before, w = None, re.search(r"\[(.+?):0\]", m[1])
            for p in split(m[2]):
                q = re.match(r"\s*(\w+)\s*(?:=(.*))?", p, re.S)
                if q:
                    self.add(q[1], q[2] or (f"{before} + 1" if before else "0"), w[1] if w else None,
                             self.text.count("\n", 0, m.start()) + 1, "enum")
                    before = q[1]

    def add(self, name, expr, width, line, kind):
        if name not in self.expr:
            self.expr[name], self.width[name], self.at[name], self.kind[name] = " ".join(expr.split()), width, line, kind

    def value(self, name, given=None):
        """Number of a constant. `given`: values for parameters in place of their defaults."""
        given = given or {}
        key = (name, tuple(sorted(given.items())))
        if key not in self.done:
            self.done[key] = None
            self.done[key] = self.work(name, given)
        if self.done[key] is None:
            raise Unreadable(f"{name} depends on itself")
        return self.done[key]

    def names(self, given):
        def look(n):
            if n in given:
                return V(given[n])
            if "::" in n:
                p, n = n.split("::")
                return package(p, self.path).typed(n)
            if n in self.expr:
                return self.typed(n, given)
            for p in self.packages:
                f = package(p, self.path)
                if n in f.expr:
                    return f.typed(n)
            return None
        return look

    def typed(self, name, given=None):
        w = self.width.get(name)
        w = Sv(w, self.names(given or {})).run().n + 1 if w is not None else None
        return V(self.value(name, given), w)

    def work(self, name, given):
        if name not in self.expr:
            raise KeyError(name)
        if name in given:
            return given[name]
        v = Sv(self.expr[name], self.names({k: x for k, x in given.items() if k != name})).run()
        if v.ones:
            w = self.width.get(name)
            if w is None:
                raise Unreadable(f"{name} = '1 without a width")
            return (1 << Sv(w, self.names(given)).run().n + 1) - 1
        return v.n


@lru_cache(None)
def sv_file(path):
    return SvFile(path)


@lru_cache(None)
def package(name, near):
    for d in (near.parent, *sorted(p for p in (near.parents[1] if near.parent.name != "rtl" else near.parent).glob("*") if p.is_dir())):
        if (d / f"{name}.sv").exists():
            return sv_file(d / f"{name}.sv")
    raise Unreadable(f"package {name} not found")


# ------------------------------------------------------------------------------------------- Python
class PyFile:
    """Constants at the top level of a file: numbers, tuples, lists, dictionaries, range(), sums of them and of names before."""
    CALLS = {"range": range, "len": len, "round": round, "int": int, "float": float, "min": min, "max": max, "sum": sum, "abs": abs}

    def __init__(self, path):
        self.names, self.at = {}, {}
        for s in ast.parse(Path(path).read_text()).body:
            pairs = []
            if isinstance(s, ast.Assign):
                pairs = [(t, s.value) for t in s.targets]
            elif isinstance(s, ast.AnnAssign) and s.value is not None:
                pairs = [(s.target, s.value)]
            for target, value in pairs:
                try:
                    v = self.work(value)
                except Unreadable:
                    continue
                self.bind(target, v)

    def bind(self, target, v):
        if isinstance(target, ast.Name):
            self.names[target.id], self.at[target.id] = v, target.lineno
        elif isinstance(target, (ast.Tuple, ast.List)):
            try:
                v = list(v)
            except TypeError:
                return
            if len(v) == len(target.elts):
                for t, x in zip(target.elts, v):
                    self.bind(t, x)

    def work(self, n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name) and n.id in self.names:
            return self.names[n.id]
        if isinstance(n, (ast.Tuple, ast.List)):
            return [self.work(e) for e in n.elts]
        if isinstance(n, ast.Dict) and None not in n.keys:
            return {self.key(k): self.work(v) for k, v in zip(n.keys, n.values)}
        if isinstance(n, ast.UnaryOp):
            v = self.work(n.operand)
            if isinstance(n.op, ast.USub) and isinstance(v, (int, float)):
                return -v
        if isinstance(n, ast.BinOp):
            a, b = self.work(n.left), self.work(n.right)
            ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b, ast.FloorDiv: lambda: a // b,
                   ast.Mod: lambda: a % b, ast.Pow: lambda: a ** b, ast.LShift: lambda: a << b, ast.RShift: lambda: a >> b,
                   ast.BitOr: lambda: a | b, ast.BitAnd: lambda: a & b, ast.BitXor: lambda: a ^ b}
            if type(n.op) in ops and all(isinstance(x, (int, float)) for x in (a, b)) and not (isinstance(n.op, (ast.Pow, ast.LShift)) and b > 4096):
                return ops[type(n.op)]()
        if isinstance(n, ast.Subscript):
            v, k = self.work(n.value), self.work(n.slice)
            try:
                return v[k]
            except (KeyError, IndexError, TypeError):
                raise Unreadable("index")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in self.CALLS and not n.keywords:
            try:
                return self.CALLS[n.func.id](*[self.work(a) for a in n.args])
            except (TypeError, ValueError):
                raise Unreadable("call")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "dict" and not n.args:
            out = {}                                        # dict(a=1, b=f(x)): what can be read of it
            for k in n.keywords:
                try:
                    out[k.arg] = self.work(k.value)
                except Unreadable:
                    continue
            return out
        raise Unreadable(ast.dump(n)[:60])

    def key(self, n):
        k = self.work(n)
        return tuple(k) if isinstance(k, list) else k

    def value(self, name):
        """NAME or NAME[key] with a number or a text as key; dots are attributes of nothing and are not read."""
        m = re.fullmatch(r"(\w+)((?:\[[^\]]+\])*)", name)
        if not m or m[1] not in self.names:
            raise KeyError(name)
        v = self.names[m[1]]
        for k in re.findall(r"\[([^\]]+)\]", m[2]):
            k = ast.literal_eval(k)
            try:
                v = v[k]
            except (KeyError, IndexError, TypeError):
                raise KeyError(name)
        return v


@lru_cache(None)
def py_file(path):
    return PyFile(path)
