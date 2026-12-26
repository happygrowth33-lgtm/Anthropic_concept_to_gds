#!/usr/bin/env python3
"""Compares everything that repeats a rule with rules/hbf.toml.

  python rules/check.py                 writes rules/matrix.json and rules/matrix.md, prints what differs and what is missing
  python rules/check.py ID ...          shows every place of these rules, writes nothing
  python rules/check.py --tree DIR      takes rtl/ from another tree, a copy made for the layout for example; writes nothing
  python rules/check.py --spec FILE     also looks whether the cited lines of the specification (text version) speak of the field
  python rules/check.py --strict        old results and holes are failures, too

A rule is one row, the columns are RTL, bench, model, documents, layout and test result. In a cell stands the worst of its places:
  missing      a place that the rule names is not there, or its value cannot be read: a failure, never a pass
  differs      the place says something else, or a test or a bound has failed
  not run      no stored result has the test
  older        the test passed, but on other sources than those of today: no proof
  not stated   nobody repeats the rule there
  ok
Exit code 1 if anything is missing or differs.
"""
import argparse
import json
import math
import re
import subprocess
import sys
import tomllib
import types
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "ontology")]
from evidence import Evidence, load                                     # noqa: E402
from stored import Stored                                                # noqa: E402
from read import ROOT, Sv, SvFile, Unreadable, V, bare, py_file, sv_file, sv_value       # noqa: E402

COLUMNS = ["RTL", "bench", "model", "documents", "layout", "test result"]
ORDER = ["not stated", "ok", "older", "not run", "differs", "missing"]      # the worst is the last
HERE = Path(__file__).resolve().parent
SOURCES = ["hbf.toml", "link.toml", "npu.toml"]
WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
TREE = ROOT


def path_of(name):
    """rtl/ may come from another tree."""
    return (TREE if name.startswith("rtl/") else ROOT) / name


def column(name):
    top = name.split("/")[0]
    if name.startswith("results/"):
        return "layout" if name.startswith("results/layout") else "test result"
    return {"rtl": "RTL", "tb": "bench", "model": "model", "flow": "layout"}.get(top, "documents")


def number(text):
    text = text.replace(",", "").replace("_", "").strip()
    if text.lower() in WORDS:
        return WORDS[text.lower()]
    if re.fullmatch(r"0x[0-9a-fA-F]+", text):
        return int(text, 16)
    return float(text) if "." in text or "e" in text else int(text)


def same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-6)
    return a == b


def show(v):
    if isinstance(v, float):
        return f"{v:.10g}"
    if isinstance(v, int) and v > 0xFFFF:
        return f"{v:,}" if v % 1000 == 0 else f"0x{v:X}"
    return str(v)


# ------------------------------------------------------------------------------------------- the rules
class Rules:
    """All rules of the rule files, registers included, and their cells."""
    def __init__(self, files=None):
        self.rows, self.plan = {}, {}
        for f in files or [HERE / s for s in SOURCES]:
            if not Path(f).exists():
                continue
            d = tomllib.loads(Path(f).read_text())
            self.plan |= d.get("plan", {})
            for r in d.get("rule", []):
                self.add(r, Path(f).stem)
            for r in d.get("register", []):
                r["id"], r["kind"] = "reg_" + r["name"].lower(), "code"
                r["test"] = d.get("every_register" + "_aon" * (r.get("space") == "aon"), []) + r.get("test", [])
                self.add(r, Path(f).stem)
        self.constants = self.plan | {r["id"]: r["value"] for r in self.rows.values() if r["kind"] == "const"}

    def add(self, r, part):
        for k in ("id", "kind", "source", "text"):
            if not r.get(k):
                raise SystemExit(f"{part}: a rule without {k}: {r.get('id', r.get('text'))}")
        if r["id"] in self.rows:
            raise SystemExit(f"{part}: id used twice: {r['id']}")
        r["part"], r["found"] = part, []
        self.rows[r["id"]] = r

    def __iter__(self):
        return iter(self.rows.values())


def note(r, col, state, place, value="", why=""):
    r["found"].append({"column": col, "state": state, "place": place, "value": show(value) if value != "" else "", "note": why})


def cell(r, col):
    return max((f["state"] for f in r["found"] if f["column"] == col), key=ORDER.index, default="not stated")


# ------------------------------------------------------------------------------------------- places
def pick(d, key):
    """One step into a stored result: a key, or a set of conditions for the rows of a list. Raises KeyError."""
    if isinstance(key, dict):
        rows = [x for x in d if fits(x, key)] if isinstance(d, list) else []
        if len(rows) != 1:
            raise KeyError(f"{len(rows)} rows fit {key}")
        return rows[0]
    if isinstance(d, list) and isinstance(key, int) and key < len(d) or isinstance(d, dict) and key in d:
        return d[key]
    raise KeyError(key)


def fits(row, where):
    for k, want in where.items():
        have = row.get(k)
        if isinstance(want, str) and want.startswith("~"):
            if not isinstance(have, str) or not re.fullmatch(want[1:], have):
                return False
        elif have != want:
            return False
    return True


def look(place):
    """'file#NAME', 'file~pattern' -> [(file, line, value)]. Raises KeyError or Unreadable with the reason."""
    m = re.match(r"([^#~]+)([#~])(.*)", place, re.S)
    if not m:
        raise Unreadable("a place needs # or ~")
    name, sign, what = m[1], m[2], m[3]
    files = sorted(p for p in path_of(name).parent.glob(path_of(name).name)) if "*" in name else [path_of(name)]
    out, trouble = [], "no such file"
    for f in files:
        if not f.exists():
            continue
        shown = f.relative_to(TREE if name.startswith("rtl/") else ROOT).as_posix()
        if sign == "~":
            text, trouble = f.read_text(), "no such words"
            for x in re.finditer(what, text, re.M):
                try:
                    out.append((shown, text.count("\n", 0, x.start(1)) + 1, number(x[1])))
                except ValueError:
                    raise Unreadable(f"line {text.count(chr(10), 0, x.start(1)) + 1}: '{x[1]}' is not a number") from None
        else:
            c = sv_file(f) if f.suffix == ".sv" else py_file(f)
            try:
                v = c.value(what)
            except KeyError:
                trouble = f"no {what}"
                if "*" in name:
                    continue
                raise KeyError(trouble)
            out.append((shown, c.at.get(re.split(r"\W", what)[0], 0), v))
    if not out:
        raise KeyError(trouble)
    return out


def compare(r, place, want, bits=None):
    """One place against a value. Notes the result in the row of the rule."""
    optional, place = place.startswith("?"), place.removeprefix("?")
    where, _, expr = place.partition(" => ")
    if m := re.search(r" @(\d+)(?::(\d+))?$", expr or where):
        hi, lo = int(m[1]), int(m[2] or m[1])
        want = want >> lo & (1 << hi - lo + 1) - 1
        where, expr = (where, expr[:m.start()]) if expr else (where[:m.start()], "")
    col = column(where)
    try:
        found = look(where)
    except (KeyError, Unreadable) as e:
        if not optional:
            note(r, col, "missing", where, why=str(e.args[0]))
        return
    for f, line, x in found:
        try:
            v = sv_value(expr, x=x) if expr else x
        except (Unreadable, TypeError) as e:
            note(r, col, "missing", f"{f}:{line}", x, str(e))
            continue
        ok = isinstance(v, (int, float)) and same(v, want)
        note(r, col, "ok" if ok else "differs", f"{f}:{line}", v, "" if ok else f"the rule says {show(want)}" + (f" {r['unit']}" if r.get("unit") else ""))


# ------------------------------------------------------------------------------------------- numbers and codes
def check_const(r, rules):
    for p in r.get("places", []):
        compare(r, p, r["value"])


def check_code(r, rules):
    codes, named = r["codes"], {}
    for p in r.get("place", []):
        col, path = column(p["file"]), path_of(p["file"])
        if not path.exists():
            note(r, col, "missing", p["file"], why="no such file")
            continue
        if "names" in p or "keys" in p:
            c = sv_file(path) if path.suffix == ".sv" else py_file(path)
        used = set()
        for pair in p.get("names", "").split():
            left, right = pair.split("=")
            code, name = re.match(r"\w+", left)[0], re.match(r"\w+", right)[0]
            used.add(name)
            if code not in codes:
                raise SystemExit(f"{r['id']}: no code {code}")
            want = sv_value(left, **{code: codes[code]})
            try:
                v = sv_value(right, **{name: c.value(name)})
            except (KeyError, Unreadable) as e:
                note(r, col, "missing", f"{p['file']}#{name}", why=f"{code}: no such constant" if isinstance(e, KeyError) else str(e))
                continue
            named.setdefault(col, set()).add(code)
            note(r, col, "ok" if v == want else "differs", f"{p['file']}:{c.at.get(name, 0)}", v, f"{code} = {name}" + ("" if v == want else f", the rule says {want}"))
        if "only" in p:
            for name in (n for n in (c.expr if path.suffix == ".sv" else c.names) if re.fullmatch(p["only"], n) and n not in used):
                v = c.value(name)
                if isinstance(v, int):
                    kind = "reserved" if v in r.get("reserved", []) else "vendor" if v in r.get("vendor", []) else "not in the rule"
                    note(r, col, "differs", f"{p['file']}:{c.at[name]}", v, f"{name}: {kind}")
        if "keys" in p:
            try:
                have = set(c.value(p["keys"]))
            except KeyError:
                note(r, col, "missing", f"{p['file']}#{p['keys']}", why="no such table")
                continue
            named.setdefault(col, set()).update(k for k, v in codes.items() if v in have)
            gap = {v for v in codes.values()} ^ have
            note(r, col, "differs" if gap else "ok", f"{p['file']}:{c.at[p['keys']]}", why=f"{p['keys']}: " + (f"only on one side: {sorted(gap)}" if gap else f"{len(have)} codes"))
        for how, whose in (("find", "are"), ("match", "is")):
            if how in p:
                text = path.read_text()
                seen = [(text.count("\n", 0, m.start(1)) + 1, sv_value(m[1])) for m in re.finditer(p[how], text, re.M)]
                if not seen or how == "match" and len(seen) != 1:
                    note(r, col, "missing", p["file"], why=f"{p[whose]}: {len(seen)} places instead of {'one' if how == 'match' else 'some'}")
                for line, v in seen:
                    named.setdefault(col, set()).add(p[whose])
                    ok = v == codes[p[whose]]
                    note(r, col, "ok" if ok else "differs", f"{p['file']}:{line}", v, p[whose] + ("" if ok else f", the rule says {codes[p[whose]]}"))
        if "all" in p:
            text, cut = path.read_text(), (1 << p.get("low", 32)) - 1
            have = {sv_value("{%s}" % m[1]) if "'" in m[1] else int(m[1], 16) for m in re.finditer(p["all"], text, re.M)}
            want = {v & cut for v in codes.values()}
            named.setdefault(col, set()).update(k for k, v in codes.items() if v & cut in have)
            note(r, col, "ok" if have == want else "differs", p["file"], why=f"{len(have)} codes" if have == want else
                 f"only here: {sorted(map(hex, have - want))}, only in the rule: {sorted(map(hex, want - have))}")
    r["gaps"] = [f"{k} has no name in the {col}" for col in ("RTL", "bench") for k in codes if named.get(col) and k not in named[col]]


# ------------------------------------------------------------------------------------------- registers
def allowed(text, width):
    """'0, 7..13' -> {0, 7, ...}"""
    out = set()
    for part in text.split(","):
        a, _, b = part.strip().partition("..")
        out |= set(range(number(a), number(b or a) + 1))
    return out


class Register:
    """Bits of a register as the rule has them."""
    def __init__(self, r, rules):
        self.r, self.words = r, r["bytes"] // 4
        self.reset = self.rw = self.state = self.acts = used = 0
        self.fields = []
        for f in r["fields"]:
            hi, _, lo = f["bits"].partition(":")
            hi, lo = int(hi), int(lo or hi)
            ones = (1 << hi - lo + 1) - 1
            if hi >= 8 * r["bytes"] or used >> lo & ones:
                raise SystemExit(f"{r['id']}: {f['name']} lies outside or on top of another field")
            used |= ones << lo
            if f["reset"] == "state":
                self.state |= ones << lo
                value = None
            else:
                value = f["reset"] if isinstance(f["reset"], int) else sv_value(f["reset"], **rules.constants)
                if value > ones:
                    raise SystemExit(f"{r['id']}: reset value of {f['name']} is too large")
                self.reset |= value << lo
            if f["access"] == "RW":
                self.rw |= ones << lo
            elif f["access"] != "RO":
                self.acts |= ones << lo
            self.fields.append({"hi": hi, "lo": lo, "value": value, "good": allowed(f["allowed"], hi - lo + 1) if "allowed" in f else None} | f)

    def word(self, k, what):
        return getattr(self, what) >> 32 * k & 0xFFFF_FFFF

    def offset(self, k):
        return self.r["offset"] + 4 * k

    def meets(self, k, value):
        """The bits with a known value after a reset."""
        return (value ^ self.word(k, "reset")) & ~self.word(k, "state") & 0xFFFF_FFFF == 0


def tested(regs, word):
    """Which values the circuit takes for the field f: {A_X: function of a word}, from val_ok in hbf_csr_regs."""
    text = regs.text
    parts = {m[1]: m[2] for m in re.finditer(r"assign\s+(\w+_ok)\s*=\s*([^;]+);", text)}
    out = {m[1]: m[2] for m in re.finditer(r"(A_\w+):\s*begin\s+can\s*=[^;]+;\s*val_ok\s*=\s*([^;]+);", text)}
    base = regs.names({})

    def look(value):
        def names(n):
            if n == "d":
                return V(value, 32)
            return Sv(parts[n], names).run() if n in parts else base(n)
        return names
    return bool(Sv(out[word], look(0)).run() is not None) and (lambda v: bool(Sv(out[word], look(v)).run().n)) if word in out else None


def check_mmio(regs, rules):
    """Registers of table 16 and our own against hbf_csr_pkg, hbf_csr_regs, gen_csr.py and the tables of the benches."""
    files = {n: path_of(f"rtl/hbf/{n}") for n in ("hbf_csr_pkg.sv", "hbf_csr_regs.sv", "gen_csr.py")}
    spec, hosts = ROOT / "tb/hbf_csr/spec_regs.py", [ROOT / "tb/hbf_client/host.py", ROOT / "tb/hbf_die/host.py"]
    gone = [str(f) for f in [*files.values(), spec, *hosts] if not f.exists()]
    if gone:
        for g in regs:
            note(g.r, "RTL", "missing", ", ".join(Path(x).name for x in gone), why="no such file")
        return
    pkg, circuit = sv_file(files["hbf_csr_pkg.sv"]), sv_file(files["hbf_csr_regs.sv"])
    reads = {m[1]: m[2] for m in re.finditer(r"\bw\[(A_\w+)\[9:2\]\]\s*=\s*([^;]+);", circuit.text)}
    made = subprocess.run([sys.executable, "-B", str(files["gen_csr.py"]), "--json"], capture_output=True, text=True)
    table = {t["name"]: t for t in json.loads(made.stdout)} if made.returncode == 0 else {}
    m = types.ModuleType("spec_regs")
    m.__file__ = str(spec)
    exec(compile(spec.read_text(), str(spec), "exec"), m.__dict__)
    p = rules.plan
    bench = m.words(pl=p["PL_LG"], lb=p["LB_W"], bk=p["BLK_LG"], zb=p["ZB_LG"])
    known, offsets = set(), set()
    for g in regs:
        r, name = g.r, g.r["name"]
        for k in range(g.words):
            offsets.add(g.offset(k))
            a = f"A_{name}" if g.words == 1 or f"A_{name}_0" not in pkg.expr else f"A_{name}_{k}"
            if k and a == f"A_{name}":
                continue                                                # one name for a row of unused words
            known.add(a)
            at = f"rtl/hbf/hbf_csr_pkg.sv:{pkg.at.get(a, 0)}"
            if a not in pkg.expr:
                note(r, "RTL", "missing", f"rtl/hbf/hbf_csr_pkg.sv#{a}", why="no such register")
                continue
            tail, bad = a[2:], []
            if pkg.value(a) != g.offset(k):
                bad.append(f"offset 0x{pkg.value(a):X} instead of 0x{g.offset(k):X}")
            can = pkg.value(f"W_{tail}") if f"W_{tail}" in pkg.expr else 0
            if can != g.word(k, "rw"):
                bad.append(f"writable bits 0x{can:X} instead of 0x{g.word(k, 'rw'):X}")
            if f"I_{tail}" in pkg.expr:
                if not g.meets(k, pkg.value(f"I_{tail}")):
                    bad.append(f"after a reset 0x{pkg.value(f'I_{tail}'):X} instead of 0x{g.word(k, 'reset'):X}")
            note(r, "RTL", "differs" if bad else "ok", at, "", "; ".join(bad))
            line = f"rtl/hbf/hbf_csr_regs.sv:{circuit.text[:circuit.text.find(f'w[{a}[')].count(chr(10)) + 1}" if a in reads else "rtl/hbf/hbf_csr_regs.sv"
            try:
                v = Sv(reads.get(a, "32'd0"), circuit.names({k: v for k, v in p.items()})).run().n
                if not g.meets(k, v) or g.word(k, "state") and a not in reads:
                    note(r, "RTL", "differs", line, v, f"{a} reads 0x{v:X} instead of 0x{g.word(k, 'reset'):X}")
            except Unreadable:
                if not g.word(k, "state") and not g.word(k, "rw"):
                    note(r, "RTL", "differs", line, "", f"{a} should be constant: {reads[a][:60]}")
            takes = tested(circuit, a)
            for f in (f for f in g.fields if f["access"] == "RW" and f["lo"] // 32 == k):
                lo, width = f["lo"] % 32, f["hi"] - f["lo"] + 1
                rest = g.word(k, "reset") & ~((1 << width) - 1 << lo) | r.get("with", 0)
                tries = range(1 << width) if width <= 8 else (0, 1, (1 << width) - 1)
                good = {v for v in tries if takes is None or takes(rest | v << lo)}
                want = set(tries) if f["good"] is None else f["good"]
                if good != want:
                    note(r, "RTL", "differs", "rtl/hbf/hbf_csr_regs.sv", "", f"{f['name']} takes {ranges(good)} instead of {ranges(want)}")
            b = bench.get(g.offset(k))
            if b is None or not b.there:
                note(r, "bench", "missing", "tb/hbf_csr/spec_regs.py", why=f"0x{g.offset(k):X} is not in the table")
                continue
            bad = []
            if b.mask != g.word(k, "rw"):
                bad.append(f"writable bits 0x{b.mask:X} instead of 0x{g.word(k, 'rw'):X}")
            if b.reset is None and not g.word(k, "state"):
                bad.append("comes from the hardware there")
            elif b.reset is not None and not g.meets(k, b.reset):
                bad.append(f"after a reset 0x{b.reset:X} instead of 0x{g.word(k, 'reset'):X}")
            rule = {(hi, lo): set(good) for hi, lo, good in b.rules}
            for f in (f for f in g.fields if f["access"] == "RW" and f["lo"] // 32 == k):
                every = set(range(1 << min(f["hi"] - f["lo"] + 1, 12)))
                have, want = rule.get((f["hi"] % 32, f["lo"] % 32), every), f["good"] or every
                if have != want:
                    bad.append(f"{f['name']} takes {ranges(have)} instead of {ranges(want)}")
            note(r, "bench", "differs" if bad else "ok", "tb/hbf_csr/spec_regs.py", "", f"0x{g.offset(k):X}" + (": " + "; ".join(bad) if bad else ""))
        t, bad = table.get(name), []
        if t is None:
            note(r, "RTL", "missing", "rtl/hbf/gen_csr.py", why="no such register" if table else "gen_csr.py --json failed")
        else:
            if (t["offset"], t["bytes"]) != (r["offset"], r["bytes"]):
                bad.append(f"0x{t['offset']:X}, {t['bytes']} bytes")
            mine, theirs = {f["name"]: f for f in g.fields}, {f["name"]: f for f in t["fields"]}
            bad += [f"{n} only on one side" for n in sorted(mine.keys() ^ theirs.keys()) if n != "RSVD"]
            for n in mine.keys() & theirs.keys():
                f, x = mine[n], theirs[n]
                if (x["high"], x["low"]) != (f["hi"], f["lo"]):
                    bad.append(f"{n}: bits {x['high']}:{x['low']} instead of {f['bits']}")
                if x["reset"] is not None and x["reset"] != (f["value"] if f["value"] is not None else 0):
                    bad.append(f"{n}: after a reset {x['reset']} instead of {f['value']}")
                if x["access"] != f["access"] and not (f["access"] in ("W1C", "W0C", "W1S", "WO") and x["access"] in ("RW", "W1C", "WO")):
                    bad.append(f"{n}: {x['access']} instead of {f['access']}")
                if x["line"] and f.get("at") and abs(x["line"] - f["at"]) > 3:
                    r.setdefault("gaps", []).append(f"{n}: gen_csr.py names line {x['line']} of the specification, the text stands in line {f['at']}")
            note(r, "RTL", "differs" if bad else "ok", "rtl/hbf/gen_csr.py", "", "; ".join(bad))
        for h in hosts:
            c = py_file(h)
            if name in c.names and isinstance(c.names[name], int) and name not in ("STS", "VPR", "CAP"):
                ok = c.names[name] == r["offset"]
                note(r, "bench", "ok" if ok else "differs", f"{h.relative_to(ROOT).as_posix()}:{c.at[name]}", c.names[name], "" if ok else f"offset instead of 0x{r['offset']:X}")
    last = regs[-1].r
    for a in sorted(n for n in pkg.expr if n.startswith("A_") and n not in known):
        note(last, "RTL", "differs", f"rtl/hbf/hbf_csr_pkg.sv:{pkg.at[a]}", pkg.value(a), f"register {a[2:]} is in no rule")
    for off in sorted(o for o, w in bench.items() if w.there and o not in offsets):
        note(last, "bench", "differs", "tb/hbf_csr/spec_regs.py", off, "a register that is in no rule")


def ranges(values):
    out = []
    for v in sorted(values):
        if out and out[-1][1] == v - 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return ", ".join(f"{a}" if a == b else f"{a}..{b}" for a, b in out) or "nothing"


def check_aon(regs, rules):
    """The always-on registers of table 15 against the read table of hbf_aon and the one of the bench."""
    f, t = path_of("rtl/hbf/hbf_aon.sv"), ROOT / "tb/hbf_die/host.py"
    if not f.exists() or not t.exists():
        for g in regs:
            note(g.r, "RTL", "missing", "rtl/hbf/hbf_aon.sv", why="no such file")
        return
    c, bench = sv_file(f), py_file(t)
    items = {int(m[1], 16): (m[2], c.text.count("\n", 0, m.start()) + 1) for m in re.finditer(r"12'h([0-9A-Fa-f]{3}):\s*rd\s*=\s*([^;]+);", c.text)}
    table, seen = bench.names.get("AON", {}), set()
    for g in regs:
        for k in range(g.words):
            off = g.offset(k)
            seen.add(off)
            expr, line = items.get(off, ("32'd0", 0))
            place = f"rtl/hbf/hbf_aon.sv:{line}" if line else "rtl/hbf/hbf_aon.sv"
            try:
                v = Sv(expr, c.names({})).run()
                v = 0xFFFF_FFFF if v.ones else v.n
                ok = g.meets(k, v) and not (g.word(k, "state") and not line)
                note(g.r, "RTL", "ok" if ok else "differs", place, v, f"0x{off:X}" + ("" if ok else f" reads 0x{v:X} instead of 0x{g.word(k, 'reset'):X}"))
            except Unreadable:
                live = g.word(k, "state") or g.word(k, "rw") or "ch_off" in expr
                note(g.r, "RTL", "ok" if live else "differs", place, "", f"0x{off:X} from the hardware" if live else f"0x{off:X} should be constant")
            if off not in table:
                if g.word(k, "reset") or g.word(k, "rw") or g.word(k, "state"):
                    note(g.r, "bench", "not run", "tb/hbf_die/host.py", why=f"0x{off:X} is not in the table AON")
                continue
            v, can = table[off]
            want = g.r["started"] if "started" in g.r else g.word(k, "reset")
            bad = []
            if v is not None and (v ^ want) & ~g.word(k, "state") & 0xFFFF_FFFF:
                bad.append(f"0x{v:X} instead of 0x{want:X}")
            if can & ~g.word(k, "rw"):
                bad.append(f"writable bits 0x{can:X} instead of 0x{g.word(k, 'rw'):X}")
            left = "" if can == g.word(k, "rw") or bad else ": the bench does not write it"
            note(g.r, "bench", "differs" if bad else "ok", f"tb/hbf_die/host.py:{bench.at['AON']}", "", f"0x{off:X}" + (": " + "; ".join(bad) if bad else left))
    for off in sorted(set(items) - seen):
        note(regs[-1].r, "RTL", "differs", f"rtl/hbf/hbf_aon.sv:{items[off][1]}", off, "a register that is in no rule")
    if not table:
        note(regs[-1].r, "bench", "missing", "tb/hbf_die/host.py#AON", why="no such table")


# ------------------------------------------------------------------------------------------- parameters
def guards(f):
    """Conditions of the `if (...) begin ... $error` that stand outside of always blocks."""
    out = []
    for m in re.finditer(r"\bif\s*\(", f.text):
        end, depth = m.end(), 1
        while depth and end < len(f.text):
            depth += (f.text[end] == "(") - (f.text[end] == ")")
            end += 1
        if re.match(r"\s*begin\s*:\s*\w+\s*\$(error|fatal)\b", f.text[end:]) or re.match(r"\s*\$(error|fatal)\b", f.text[end:]):
            out.append((f.text.count("\n", 0, m.start()) + 1, f.text[m.end():end - 1]))
    return out


def check_range(r, rules):
    others = [sv_file(p) for name in r["modules"] for p in path_of("rtl").rglob(f"{name}.sv")]
    for name in r["modules"]:
        path = path_of(f"rtl/hbf/{name}.sv") if path_of(f"rtl/hbf/{name}.sv").exists() else next(iter(sorted(path_of("rtl").rglob(f"{name}.sv"))), None)
        if path is None:
            note(r, "RTL", "missing", name, why="no such module")
            continue
        f = sv_file(path)
        shown, found = path.relative_to(TREE).as_posix(), guards(f)
        if not found:
            note(r, "RTL", "not stated", shown, why="nothing in the module refuses a wrong size")
            r.setdefault("gaps", []).append(f"{name} takes {brief(r['outside'][0])} without a word")
            continue
        for want, sets in ((False, r["inside"]), (True, r["outside"])):
            for s in sets:
                gone = [k for k in s if k not in f.expr and not any(k in o.expr for o in others)]
                if gone:
                    note(r, "RTL", "missing", shown, why=f"no parameter {gone[0]}")
                    continue
                try:
                    hit = [line for line, cond in found if Sv(cond, f.names(s)).run().n]
                except (Unreadable, KeyError) as e:
                    note(r, "RTL", "missing", shown, why=f"{brief(s)}: {e}")
                    continue
                ok = bool(hit) == want
                note(r, "RTL", "ok" if ok else "differs", f"{shown}:{(hit or [found[0][0]])[0]}", "", f"{brief(s)} is {'refused' if hit else 'taken'}")
    for p in r.get("places", []):
        compare(r, p, r["value"])


def brief(s):
    return ", ".join(f"{k} = {v}" for k, v in s.items())


# ------------------------------------------------------------------------------------------- properties
KEYWORDS = {"b", "d", "h", "inside", "signed", "unsigned"}


def names_in(expr):
    """Identifiers of an expression, without numbers like 4'hA and without the {p} of a port."""
    return set(re.findall(r"(?<![\w'$.])[A-Za-z_]\w*", re.sub(r"\d*'\w+", "", expr.replace("{p}", "0")))) - KEYWORDS


def check_invariant(r, rules):
    files = sorted(p for p in path_of("rtl").rglob("*.sv") if re.search(rf"^\s*module\s+{r['module']}\b", p.read_text(), re.M))
    if not files:
        note(r, "RTL", "missing", r["module"], why="no such module")
        return
    f = sv_file(files[0])
    line = f.text.count("\n", 0, re.search(rf"^\s*module\s+{r['module']}\b", f.text, re.M).start(0)) + 1
    exprs = " ".join(str(r.get(k, "")) for k in ("when", "then", "hold", "keep", "unless", "clock", "reset"))
    known = lambda n: re.search(rf"\b{n}\b", f.text) or any(n in q.expr for q in map(lambda p: package_of(p, f), f.packages) if q)
    gone = [n for n in sorted(names_in(exprs)) if not known(n)]
    place = f"{files[0].relative_to(TREE).as_posix()}:{line}"
    if gone:
        note(r, "RTL", "missing", place, why=f"no signal {', '.join(gone)} in {r['module']}")
    else:
        note(r, "RTL", "ok", place, "", "the signals are there; what the circuit does shows the test")


def package_of(name, f):
    from read import package
    try:
        return package(name, f.path)
    except Unreadable:
        return None


BOUND = {}                                              # what the assertions of rules/gen/hbf_rules_bind.sv have seen, by rule


def bound_results():
    """results/hbf_rules_tests.json, written by rules/run.py: {command: {sources, tests, rules: {id: [seen, broken]}}}."""
    f = ROOT / "results/hbf_rules_tests.json"
    if not f.exists():
        return
    from gen import digest_of                           # the assertions and the circuits they were bound to
    for cmd, row in json.loads(f.read_text()).items():
        for name, (seen, broken) in row["rules"].items():
            BOUND.setdefault(name, []).append((row["sources"] == digest_of(row["files"]), seen, broken, cmd))


# ------------------------------------------------------------------------------------------- stored results
KEPT = []


def stored_results():
    """results/index.toml: on which sources a file was made."""
    if not KEPT:
        KEPT.append(Stored() if (ROOT / "results/index.toml").exists() else None)
    return KEPT[0]


# Records of planted faults that carry a sum of the sources they were made with, and how their bench works it out today
FAULTS = {"results/hbf_read_bugs.json": ("tb/hbf/run.py", lambda m: {"sources": m.digest(m.sources("tb_hbf_rd") + m.scripts("test_hbf_read"))}),
          "results/hbf_top_bugs.json": ("tb/hbf_top/run.py", lambda m: {"sources": m.digest(m.sources() + m.scripts("test_hbf_top")), "rtl": m.circuits()}),
          "results/hbf_csr_bugs.json": ("tb/hbf_csr/mutate.py", lambda m: {"stamp": m.stamp()}),
          "results/ucie_adapter_mutants.json": ("tb/ucie/adapter/run.py", lambda m: m.version())}


def faults_age(file, data, row):
    """("today" | "older" | "unknown", why) of a record of planted faults: a fault that was found in an earlier circuit says nothing about today's."""
    if file == "results/hbf_boot_mutants.json" and "sources" in row:       # here every fault has a sum of its own
        m = load(ROOT / "tb/hbf_boot/run.py")
        top, module = m.SETS["therm" if row["file"] == "hbf_therm.sv" else "boot"]
        now, data = {"sources": m.digest(m.sources(top) + m.scripts(module))}, row
    elif file not in FAULTS:
        return "unknown", "the record does not say on which circuits it was made"
    else:
        path, sums = FAULTS[file]
        now = sums(load(ROOT / path))
    return ("today", "") if {k: data.get(k) for k in now} == now else ("older", "made with earlier circuits or tests")


def check_limit(r, rules):
    if "file" not in r:                                     # only tests can say whether it holds
        return
    col, path = column(r["file"]), ROOT / r["file"]
    if not path.exists():
        note(r, col, "missing", r["file"], why="no such file: nobody has measured it, or the last run failed")
        return
    data, key, stored = json.loads(path.read_text()), r["key"], stored_results()
    rows = [(None, data)]
    if "where" in r:
        rows = [(k, v) for k, v in (data.items() if isinstance(data, dict) else enumerate(data)) if isinstance(v, dict) and fits(v, r["where"])]
        rows = [(k, v) for k, v in rows if not (r.get("without") and v.get(r["without"]))]
        if not rows or len(rows) > 1 and r.get("pick") != "all":
            note(r, col, "missing", r["file"], why=f"{len(rows)} rows fit {r['where']}")
            return
    values = []
    for name, row in rows:
        what = " ".join(str(row[k]) for k in ("block", "variant", "clock_ps") if row.get(k)) if r.get("pick") == "all" and isinstance(row, dict) and "block" in row else \
               name if r.get("pick") == "all" else ""
        try:
            v = row
            for k in [r["rather"]] if isinstance(row, dict) and row.get(r.get("rather")) is not None else key if isinstance(key, list) else [key]:
                v = pick(v, k)
            if r.get("count"):
                v = len(v)
            if v is None:
                raise KeyError(key)
        except (KeyError, TypeError) as e:
            note(r, col, "missing", r["file"], "", f"{what}: " * bool(what) + f"no value {e.args[0]}")
            continue
        low, high = r.get("min"), r.get("max")
        if "equal" in r:
            low = high = row.get(r["equal"]) if isinstance(r["equal"], str) else r["equal"]
            if low is None:
                note(r, col, "missing", r["file"], v, f"no {r['equal']}")
                continue
        ok = (low is None or v >= low) and (high is None or v <= high)
        bound = "none of its own" if low is None and high is None else f"at least {show(low)}" if high is None else f"at most {show(high)}" if low is None else \
            f"{show(low)}" if low == high else f"{show(low)} to {show(high)}"
        age, why = stored.age(r["file"], row if isinstance(row, dict) else None) if stored and r["file"].removeprefix("results/") in stored.files else ("", "")
        if r["id"].startswith("planted_faults"):
            age, why = faults_age(r["file"], data, row)
        if isinstance(row, dict) and row.get("older"):
            age, why = "older", f"{row['older']} more ran on earlier files"
        note(r, col, "differs" if not ok else "older" if age in ("older", "unknown") else "ok", r["file"], v,
             f"{what}, " * bool(what) + f"{'bound' if ok else 'instead of'} {bound} {r.get('unit', '')}".rstrip() + f"; {why}" * (age in ("older", "unknown")))
        values.append(v)
    named = re.compile(r'"(sources|rtl|sha256|digest|stamp)"')                  # beside the rows for the whole file, or in every row that counts
    bare = 0 if isinstance(data, dict) and named.search(json.dumps(list(data))) else sum(not named.search(json.dumps(row)) for _, row in rows)
    if values and bare and col == "test result" and not (stored and r["file"].removeprefix("results/") in stored.files):
        r.setdefault("gaps", []).append(f"{r['file']} does not say on which sources " + ("it was measured" if bare == len(rows) else f"{bare} of its {len(rows)} rows were measured"))
    check_repeated(r, data)
    if values:
        best = min(values) if "min" in r else max(values)
        for p in r.get("quoted", []):
            quote(r, p, best)


def check_repeated(r, data):
    """`line`: a line of a document that repeats several stored values. Every group of the pattern has its row and field in `values`."""
    for q in r.get("line", []):
        name, _, pattern = q["place"].partition("~")
        text, col = path_of(name).read_text() if path_of(name).exists() else "", column(name)
        m = re.search(pattern, text, re.M)
        if not m or len(m.groups()) != len(q["values"]):
            note(r, col, "missing", q["place"][:90], why="no such words" if not m else f"{len(m.groups())} numbers, {len(q['values'])} values")
            continue
        at = f"{name}:{text.count(chr(10), 0, m.start()) + 1}"
        for said, want in zip(m.groups(), q["values"]):
            want = r.get("where", {}) | want
            field = want.pop("key", r["key"])
            try:
                rows = [data] if isinstance(field, list) else [x for x in data if fits(x, want)]
                if len(rows) != 1:
                    raise KeyError(f"{len(rows)} rows fit {want}")
                v = rows[0]
                for k in field if isinstance(field, list) else [field]:
                    v = pick(v, k)
            except (KeyError, TypeError) as e:
                note(r, col, "missing", at, said, str(e.args[0]))
                continue
            ok = abs(number(said) - v) <= 10 ** -len(said.partition(".")[2]) / 2 * 1.0001
            note(r, col, "ok" if ok else "differs", at, number(said), "" if ok else f"{r['file']} has {show(v)}" + f" ({want.get('case') or field})")


def quote(r, place, value):
    """A document or the model repeats a measured value, rounded to the digits that it shows."""
    where, _, expr = place.partition(" => ")
    col = column(where)
    try:
        found = look(where)
    except (KeyError, Unreadable) as e:
        note(r, col, "missing", where, why=str(e.args[0]))
        return
    for f, line, x in found:
        v = sv_value(expr, x=x) if expr else x
        digits = len(str(x).partition(".")[2]) if isinstance(x, float) else 0
        step = 10 ** -digits * (sv_value(expr, x=1) if expr else 1)
        ok = abs(v - value) <= step / 2 * 1.0001
        note(r, col, "ok" if ok else "differs", f"{f}:{line}", v, "" if ok else f"measured {show(value)} {r.get('unit', '')}".rstrip())


# ------------------------------------------------------------------------------------------- all of it
def known_faults(ev):
    """Findings with a list `until`, as long as not every test in it (`test`, or `test in run.py stack` for the runs of one kind) has passed on the
    sources of today. An empty list: nobody has named the test yet."""
    listed = tomllib.loads((HERE / "findings.toml").read_text())["finding"]
    return [x for x in listed if "until" in x and (not x["until"] or any(not ev.passed(t) for t in x["until"]))]


def run(rules, ev):
    known = {i: x for x in known_faults(ev) for i in x["rule"]}
    regs = [Register(r, rules) for r in rules if "fields" in r]
    if regs:
        check_mmio([g for g in regs if g.r.get("space") != "aon"], rules)
        check_aon([g for g in regs if g.r.get("space") == "aon"], rules)
    for g in regs:
        for p in g.r.get("places", []):
            compare(g.r, p, g.reset)
    for r in rules:
        if "fields" not in r:
            {"const": check_const, "code": check_code, "range": check_range, "invariant": check_invariant, "limit": check_limit}[r["kind"]](r, rules)
        for t in r.get("test", []):
            state, why = ev.of(t)
            note(r, "test result", {"failed": "differs"}.get(state, state), t, "", {"failed": "failed: "}.get(state, "") + why)
        for now, seen, broken, cmd in BOUND.get(r["id"], []):
            state = "differs" if broken and now else "not run" if not seen else "ok" if now else "older"
            note(r, "test result", state, "assertion", seen, f"{seen} times, broken {broken} times: {cmd}")
        if x := known.get(r["id"]):
            note(r, "test result", "differs", "rules/findings.toml", "", f"known fault {x['id']}: {x['text']}")
        gaps = r.setdefault("gaps", [])
        if r["kind"] != "limit" and cell(r, "RTL") == "not stated":
            gaps.insert(0, "no place in the RTL is compared")
        if (r["kind"] != "limit" or "file" not in r) and not r.get("test") and r["id"] not in BOUND:
            gaps.insert(0, "no test is named")


def check_lines(rules, path):
    """The cited lines of the specification have to name the field or its bits."""
    lines, bad = path.read_text().splitlines(), []
    for r in rules:
        for f in r.get("fields", []):
            if f.get("at"):
                near = " ".join(lines[max(0, f["at"] - 3):f["at"] + 3]).replace(" ", "")
                if f["bits"].replace(" ", "") not in near and f["name"].lower() not in near.lower():
                    bad.append(f"{r['id']}.{f['name']}: line {f['at']} has neither {f['bits']} nor the name")
    return bad


MARK = {"ok": "ok", "differs": "**differs**", "missing": "**missing**", "older": "older", "not run": "not run", "not stated": "-"}


def table(rules):
    """The matrix for people."""
    rows = list(rules)
    out = ["# Rules against everything that repeats them", "",
           "Written by `rules/check.py`. What the words mean stands at the top of that file, the rules are in `rules/*.toml`.", ""]
    for part in dict.fromkeys(r["part"] for r in rows):
        out += [f"## {part}", "", "| Rule | Kind | Value or meaning | " + " | ".join(c[0].upper() + c[1:] for c in COLUMNS) + " |", "|---" * (3 + len(COLUMNS)) + "|"]
        for r in (r for r in rows if r["part"] == part):
            value = f"{show(r['value'])} {r.get('unit', '')}: " if r["kind"] == "const" else ""
            out.append(f"| `{r['id']}` | {r['kind']} | {value}{r['text']} | ".replace("|| ", "") + " | ".join(MARK[cell(r, c)] for c in COLUMNS) + " |")
        out.append("")
    for title, states in (("What differs", ("differs",)), ("What is missing", ("missing",)), ("Passed on older sources or never run", ("older", "not run"))):
        out += [f"## {title}", ""]
        for r in rows:
            for f in (f for f in r["found"] if f["state"] in states):
                out.append(f"- `{r['id']}` {f['place']}" + (f": {f['value']}" if f["value"] != "" else "") + (f" ({f['note']})" if f["note"] else ""))
        out.append("")
    out += ["## Holes", ""] + [f"- `{r['id']}`: {g}" for r in rows for g in r["gaps"]] + [""]
    out += ["## Questions that nobody has decided", ""] + [f"- `{r['id']}`: {r['open']}" for r in rows if r.get("open")] + [""]
    return "\n".join(out)


def matrix(rules):
    rows = [{"id": r["id"], "part": r["part"], "kind": r["kind"], "source": r["source"], "text": r["text"], "cells": {c: cell(r, c) for c in COLUMNS},
             "places": r["found"], "gaps": r["gaps"]} | {k: r[k] for k in ("value", "unit", "open", "differs", "need", "goal", "metric", "test", "module", "modules") if k in r} for r in rules]
    return {"columns": COLUMNS, "count": {c: dict(Counter(x["cells"][c] for x in rows)) for c in COLUMNS}, "rules": rows}


def main():
    global TREE
    a = argparse.ArgumentParser(description="Compares RTL, benches, models, documents, layout and results with the rules.")
    a.add_argument("ids", nargs="*")
    a.add_argument("--tree", type=Path)
    a.add_argument("--spec", type=Path)
    a.add_argument("--strict", action="store_true")
    o = a.parse_args()
    TREE = o.tree.resolve() if o.tree else ROOT
    rules = Rules()
    unknown = [i for i in o.ids if i not in rules.rows]
    if unknown:
        raise SystemExit(f"no rule {', '.join(unknown)}")
    if not o.tree:
        bound_results()
    ev = Evidence()
    run(rules, ev)
    bad = [(r, f) for r in rules for f in r["found"] if f["state"] in ("differs", "missing") + (("older", "not run") if o.strict else ())]
    for r, f in ((r, f) for r in rules for f in r["found"]) if o.ids else bad:
        if not o.ids or r["id"] in o.ids:
            print(f"{f['state']:8} {r['id']:24} {f['column']:12} {f['place']}" + (f" = {f['value']}" if f["value"] != "" else "") + (f"  ({f['note']})" if f["note"] else ""))
    lines = check_lines(rules, o.spec) if o.spec else []
    for x in lines + ev.trouble:
        print("missing ", x)
    if not o.ids:
        m = matrix(rules)
        for c in COLUMNS:
            print(f"{c:12} " + ", ".join(f"{s} {m['count'][c].get(s, 0)}" for s in ("ok", "differs", "missing", "older", "not run", "not stated")))
        holes = sum(bool(r["gaps"]) for r in rules)
        print(f"{len(rules.rows)} rules, {len(bad)} places differ or are missing, {holes} rules with holes, {sum(bool(r.get('open')) for r in rules)} open questions")
        if not o.tree:
            (HERE / "matrix.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n")
            (HERE / "matrix.md").write_text(table(rules))
        bad += [None] * (o.strict and holes)
    sys.exit(bool(bad or lines or ev.trouble))


if __name__ == "__main__":
    main()
