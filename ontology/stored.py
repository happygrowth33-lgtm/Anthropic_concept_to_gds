"""Stored results and what they are worth: who wrote a file, from which sources, in which units.

results/index.toml has one [[file]] for every result file that a metric or a rule uses:
  command   the line that wrote it. The kind of evidence follows from it: tb/ is a run of the circuit (rtl, with GATES= gate), flow/ a layout,
            model/ a calculation. Nobody types the kind.
  group     the [group.X] with what all files of one bench have in common: `start` (files where the sources begin; modules, packages and imports are
            followed from there), `unit` (of every value that somebody uses), `zero` (keys of a row that have to be 0), `some` (keys that must not be 0),
            `silent` (a row has no verdict of its own: why it can be believed all the same)
  at, commit, digest    written by ontology/index.py and rules/rerun.py, never by hand. digest covers the code of all sources without comments.
  content   digest of the result file itself, written with it: a value that somebody changes later does not count any more
  failed    written by rules/rerun.py when a repeat failed: the old values stay in the file, but none of them counts until a repeat has passed
  writes    only where the command writes under another name than the file has here
  [[file.row]]          the same for single rows of a file that were made at different times: `where` picks them

A value is worth something only as long as the digest is the one of today's files. A row that carries its own `sources` is judged by that,
with the digest that its bench would write today (rules/evidence.py); a layout also has `files`, the circuits that were laid out.
"""
import ast
import hashlib
import io
import json
import math
import re
import subprocess
import tarfile
import tokenize
import tomllib
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "results/index.toml"
PARTS = ("rtl", "tb", "model", "flow", "wip", "third_party")  # includes the link controller RTL
UNITS = {("TFLOPS", "PFLOPS"): 1e-3, ("GB/s", "TB/s"): 1e-3, ("TB/s", "GB/s"): 1e3, ("share", "%"): 100.0, ("MHz", "GHz"): 1e-3, ("mW", "W"): 1e-3, ("per cell", "per million cells"): 1e6}


class Wrong(Exception):
    """The value cannot be used: an error, never a 0 and never a pass."""


# ------------------------------------------------------------------------------------------- sources
def code(text, suffix):
    """The text without comments, so that a better comment does not make a result old."""
    if suffix in (".sv", ".v", ".svh", ".c"):
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        return " ".join(re.sub(r"//[^\n]*", " ", text).split())
    if suffix == ".py":
        lines, tree = text.splitlines(), ast.parse(text)
        for n in ast.walk(tree):                                # docstrings
            body = getattr(n, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                for i in range(body[0].lineno - 1, body[0].end_lineno):
                    lines[i] = ""
        for t in tokenize.generate_tokens(io.StringIO("\n".join(lines) + "\n").readline) if "#" in text else ():
            if t.type == tokenize.COMMENT:
                lines[t.start[0] - 1] = lines[t.start[0] - 1][:t.start[1]]
        return "\n".join(x.rstrip() for x in lines if x.strip())
    return "\n".join(x.rstrip() for x in text.splitlines() if x.strip() and not x.lstrip().startswith("#"))


class Tree:
    """The sources of today, those of a commit, or those of a copy in another folder."""
    def __init__(self, commit=None, root=ROOT):
        self.kept, self.commit, self.root = {}, commit, root
        if commit:
            git = ["git", "-C", str(ROOT)]
            there = subprocess.run([*git, "ls-tree", "--name-only", commit], capture_output=True, text=True, check=True).stdout.split()
            tar = subprocess.run([*git, "archive", commit, *(p for p in PARTS if p in there)], capture_output=True, check=True).stdout
            with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                self.kept = {m.name: t.extractfile(m).read().decode(errors="replace") for m in t if m.isfile() and m.name.split("/")[0] in PARTS and Path(m.name).suffix in (".sv", ".v", ".svh", ".py", ".c", ".sh")}
            self.files = set(self.kept)
        else:
            self.files = {p.relative_to(root).as_posix() for part in PARTS for p in (root / part).rglob("*") if p.suffix in (".sv", ".v", ".svh", ".py", ".c", ".sh")}
        self.closed = {}

    def read(self, path):
        if path not in self.kept:
            self.kept[path] = (self.root / path).read_text()
        return self.kept[path]

    @lru_cache(None)
    def bare(self, path):
        return code(self.read(path), Path(path).suffix)

    @lru_cache(None)
    def owners(self):
        """Name of a module or package -> files that define it."""
        out = {}
        for f in sorted(self.files):
            if f.endswith((".sv", ".v")):
                for n in re.findall(r"\b(?:module|package|interface)\s+(?:automatic\s+)?(\w+)", self.bare(f)):
                    out.setdefault(n, []).append(f)
        return out

    def sources(self, start):
        """All files that the ones in `start` need. A name that several files define is taken from the nearest one."""
        near = {str(Path(s).parent) for s in start}
        wip = any(s.startswith("wip/") for s in start)

        def best(files):
            return min(files, key=lambda f: (str(Path(f).parent) not in near, f.startswith("wip/") and not wip, not f.startswith("rtl/"), f))
        todo, seen = list(start), set()
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            if f not in self.files:
                raise Wrong(f"source {f} is not there")
            seen.add(f)
            text = self.bare(f)
            if f.endswith((".sv", ".v", ".svh")):
                for n in set(re.findall(r"\b[A-Za-z_]\w*\b", text)) & self.owners().keys():
                    todo.append(best(self.owners()[n]))
            elif f.endswith(".py"):
                for n in re.findall(r"^\s*(?:from|import)\s+([\w., ]+)", text, re.M):
                    for name in re.split(r"[,\s]+", n):
                        here = Path(f).parent
                        todo += [p for p in {(d / f"{name}.py").as_posix() for d in (here, *here.parents)} if p in self.files][:1]
        return sorted(seen)

    def digest(self, start):
        key = tuple(start)
        if key not in self.closed:
            self.closed[key] = self.sum(self.sources(start))
        return self.closed[key]

    def sum(self, files):
        """Of exactly these files."""
        h = hashlib.sha256()
        for f in sorted(files):
            if f not in self.files:
                raise Wrong(f"source {f} is not there")
            h.update(f"{f}\0{self.bare(f)}\0".encode())
        return h.hexdigest()[:12]


# ------------------------------------------------------------------------------------------- calculator
def calc(expr, names):
    """Numbers, names and + - * / ( ) floor ceil round min max. Raises Wrong for anything else."""
    import operator as op
    does = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow}

    def work(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.Name):
            v = names.get(n.id)
            if type(v) not in (int, float):
                raise Wrong(f"no number called {n.id}")
            return v
        if isinstance(n, ast.BinOp) and type(n.op) in does:
            return does[type(n.op)](work(n.left), work(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -work(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("floor", "ceil", "round", "min", "max"):
            return {"floor": math.floor, "ceil": math.ceil, "round": round, "min": min, "max": max}[n.func.id](*map(work, n.args))
        raise Wrong(f"cannot calculate {expr}")
    try:
        return work(ast.parse(str(expr), mode="eval").body)
    except (SyntaxError, ZeroDivisionError, OverflowError) as e:
        raise Wrong(f"{expr}: {e}") from None


def names_in(expr):
    return [n.id for n in ast.walk(ast.parse(expr, mode="eval")) if isinstance(n, ast.Name)]


# ------------------------------------------------------------------------------------------- what a row says against itself
ZERO = re.compile(r"(wrong|bad|lost|broken|failed|errors?|mismatch(es)?|violations|route_drc)", re.I)
SOME = {"results", "bytes_checked", "compared", "checked"}
FAIL = re.compile(r"fail|error|stopped|wrong|timeout", re.I)


def faults(row, zero=(), some=()):
    """Reasons why this row proves nothing, whatever its value is. A layout has to hold its values in every corner: a slower clock does not help there."""
    out = [f"{k} is not in the row" for k in (*zero, *some) if k not in row]
    for k, v in row.items():
        if ZERO.fullmatch(k) or k in zero:
            if v not in (0, "", [], {}, False) or v is None:
                out.append(f"{k} = {str(v)[:60]}")
        elif (k in SOME or k in some) and isinstance(v, (int, float)) and not v > 0:
            out.append(f"{k} = {v}: nothing was compared")
        elif k in ("exact", "complete", "ok") and not v:
            out.append(f"{k} = {str(v).lower()}")
        elif k in ("verdict", "state", "status") and isinstance(v, str) and FAIL.search(v) or k == "test" and str(v).lower() not in ("passed", "pass", "ok", "through"):
            out.append(f"{k} = {v}")
        elif re.match(r"hold(?!_(in|out|thru|reg)_)", k):
            v = v if (inner := row.get(k.replace("hold_wns", "hold_reg_wns"))) is None else inner       # between registers; the other one also counts the assumed delay at the pins
            if v is None or v < 0:
                out.append(f"{k} = {v}")
    return out


def signed(row):
    """The digest of its sources that a row carries itself, if it does. `source` is a sum in some files and a sentence in others."""
    row = row if isinstance(row, dict) else {}
    return row.get("sources") or (row["source"] if re.fullmatch(r"[0-9a-f]{8,}", str(row.get("source"))) else None)


def bad_tests(d, name=""):
    """Names of the failed tests in a file of verdicts, whatever its form."""
    if isinstance(d, list):
        return [x for i, v in enumerate(d) for x in bad_tests(v, name or str(i))]
    if not isinstance(d, dict):
        return []
    out = [name or "?"] if isinstance(d.get("verdict"), str) and FAIL.search(d["verdict"]) else []
    if isinstance(d.get("failed"), (list, int)) and d["failed"]:
        out += [f"{name}: {x}" for x in d["failed"]] if isinstance(d["failed"], list) else [name]
    return out + [x for k, v in d.items() for x in bad_tests(v, k)]


# ------------------------------------------------------------------------------------------- the index
class Stored:
    def __init__(self, root=ROOT, tree=None):
        index = root / INDEX.relative_to(ROOT)
        d = tomllib.loads(index.read_text())
        self.root, self.groups, self.files, self.now, self.data, self.known = root, d["group"], {}, tree or Tree(), {}, {}
        for f in d["file"]:
            if f["name"] in self.files:
                raise SystemExit(f"{index}: {f['name']} stands there twice")
            if f["group"] not in self.groups:
                raise SystemExit(f"{index}: no group {f['group']}")
            self.files[f["name"]] = self.groups[f["group"]] | f

    def entry(self, file):
        e = self.files.get(file.removeprefix("results/"))
        if e is None:
            raise Wrong(f"{file} is not in results/index.toml: nobody knows what wrote it")
        return e

    def load(self, file):
        path = self.root / file
        if file not in self.data:
            if not path.exists():
                raise Wrong(f"{file} is not there")
            try:
                self.data[file] = json.loads(path.read_text())
            except ValueError as e:
                raise Wrong(f"{file} cannot be read: {e}") from None
        return self.data[file]

    def rows(self, file, where, at=()):
        """All rows that fit, at least one. `at` are the keys that lead to them; a text that begins with ~ is a pattern."""
        rows = self.load(file)
        above = lambda d: {k: d[k] for k in ("sources", "source", "test", "verdict", "failed") if k in d}      # what a whole run says holds for each of its rows  # noqa: E731
        for k in at:
            if not isinstance(rows, dict) or k not in rows:
                raise Wrong(f"{file}: {k} is not there")
            rows = rows[k]
        rows = rows if isinstance(rows, list) else [rows] if at and "entry" not in where else \
            [above(rows) | v | {"entry": k} if isinstance(v, dict) else {"entry": k, "value": v} for k, v in rows.items()]
        fits = lambda have, want: bool(re.fullmatch(want[1:], str(have))) if isinstance(want, str) and want.startswith("~") else have == want
        got = [r for r in rows if isinstance(r, dict) and all(fits(r.get(k), v) for k, v in where.items())]
        if not got:
            raise Wrong(f"{file}: no rows fit {where}")
        return got

    def row(self, file, where, at=()):
        """The one row that fits."""
        got = self.rows(file, where, at)
        if len(got) != 1:
            raise Wrong(f"{file}: {len(got)} rows fit {where}")
        return got[0]

    def basis(self, file):
        e = self.entry(file)
        c = e.get("command", "")
        for sign, kind in ((r"GATES?=", "gate"), (r"\btb/", "rtl"), (r"\bflow/", "layout"), (r"\bmodel/", "model")):
            if re.search(sign, c):
                return kind
        raise Wrong(f"results/index.toml: the command of {e['name']} does not say what kind of result it is")

    def command(self, file, row):
        """The line that wrote this row."""
        e = self.entry(file)
        return row.get("command") or next((r["command"] for r in e.get("row", []) if r.get("command") and all(row.get(k) == v for k, v in r["where"].items())), e["command"])

    def unit(self, file, key):
        u = self.entry(file).get("unit", {}).get(key)
        if u is None:
            raise Wrong(f"results/index.toml: no unit for {key} of {Path(file).name}")
        return u

    def value(self, file, row, field, unit, names, times=()):
        """`field` is a key of the row or a formula of keys, `times` names of constants from the rules. The unit follows from the index."""
        keys = names_in(field)
        if re.search(r"(?<![\w.])\d", field) or not keys:
            raise Wrong(f"{field}: a number has no place in a field")
        for k in keys:
            v = row.get(k)
            if type(v) not in (int, float) or not math.isfinite(v):
                raise Wrong(f"{Path(file).name}: {k} is {'not in the row' if k not in row else str(v).lower() if v is not None else 'empty'}")
        v, units = calc(field, row), [u for u in (self.unit(file, k) for k in keys) if u != "1"]
        for t in times:
            if t not in names:
                raise Wrong(f"no constant {t} in the rules")
            v *= names[t][0]
            each = f" per {t.removesuffix('s')}"            # GB/s per channel x channels = GB/s
            if any(u.endswith(each) for u in units):
                units = [u.removesuffix(each) for u in units]
            elif names[t][1]:
                units.append(names[t][1])
            else:
                raise Wrong(f"{field} is not a value{each}")
        if len(units) > 1:
            raise Wrong(f"{field}: {' and '.join(units)} do not go together")
        have = units[0] if units else "share"
        if have != unit:
            if (have, unit) not in UNITS and not (have == "share" and unit == ""):
                raise Wrong(f"{Path(file).name}: {field} is in {have}, the metric in {unit or 'no unit'}")
            v *= UNITS.get((have, unit), 1)
        if not math.isfinite(v):
            raise Wrong(f"{field} is not a number")
        return round(v, 4)

    def content(self, file):
        if file not in self.known:
            self.known[file] = hashlib.sha256((self.root / file).read_bytes()).hexdigest()[:12]
        return self.known[file]

    def age(self, file, row=None):
        """("today" | "older" | "unknown", why)"""
        e = self.entry(file)
        for r in e.get("row", []):
            if row is not None and all(row.get(k) == v for k, v in r["where"].items()):
                e = e | r
        if e.get("lost"):
            return "unknown", e["lost"]
        if mine := signed(row):
            if row.get("files"):                        # a layout names all circuits that it was made from (flow/collect.py)
                try:
                    now = self.now.sum(row["files"])
                except Wrong as x:
                    now = str(x)                        # a circuit that is gone or has another name: older
            else:
                from evidence import row_digest         # the bench has a way of its own to calculate it
                now = row_digest(self.command(file, row), row.get("model", ""))
            if not now:
                return "unknown", "nobody knows how the digest of this row was calculated"
            return ("today", row.get("date", "")) if mine == now else ("older", f"{row.get('date', 'an earlier run')}, the sources have changed since")
        try:
            now = self.now.digest(e["start"]) if e.get("start") else None
        except Wrong as x:
            return "unknown", str(x)
        mine = e.get("digest")
        if mine and e.get("content") and e["content"] != self.content(f"results/{e['name']}"):
            return "unknown", "the file was changed after the run that results/index.toml describes"
        if not mine or not now:
            return "unknown", "nobody wrote down on which sources it ran"
        when = f"{e['at'][:16].replace('T', ' ')} UTC" if e.get("at") else "an earlier run"
        return ("today", when) if mine == now else ("older", f"{when}, the sources have changed since")

    def faults(self, file, row):
        e = self.entry(file)
        failed = [r["failed"] for r in (e, *e.get("row", [])) if r.get("failed") and all(row.get(k) == v for k, v in r.get("where", {}).items())]
        return failed + faults(row, e.get("zero", ()), e.get("some", ()))
