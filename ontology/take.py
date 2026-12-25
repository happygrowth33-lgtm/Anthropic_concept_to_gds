#!/usr/bin/env python3
"""Brings what other people wrote down about findings and requirements into the repository, in one form and without paths of their machine.

  python ontology/take.py --answers DIR              DIR/*.json: lists of {id, state, where, test, why}      -> rules/answers.json
  python ontology/take.py --clauses FILE ...         lists of {id, statement, spec_line, verdict, tests, results, why, missing_test} -> rules/clauses.json,
                                                     and the names of the statements into every [[need]] of ontology/hbf_requirements.toml.
                                                     Only files *_checked.json: a trace that nobody has checked is not taken
                          --spec FILE                the specification as text, to find the section of a line

A test becomes a link only if a bench has it, a result only if results/ has the row. What stands only in somebody's working copy, a log for example, is
kept under `absent`: it proves nothing here. From then on every link is checked by build.py, and one that breaks is an error.
"""
import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "rules"))
from evidence import stored, tests_in           # noqa: E402

TESTS = {}                                      # name of a test -> files that have it
for p in sorted((ROOT / "tb").rglob("test_*.py")):
    for n in tests_in(p):
        TESTS.setdefault(n, []).append(p.relative_to(ROOT).as_posix())


def clean(text):
    """Without the folders in front of rtl/, tb/ and so on."""
    text = re.sub(r"(?<![\w/])(?:/|lay/rtl_\w+/|[\w.$-]+/)[\w./$-]*?(?=(?:rtl|tb|docs|model|ontology|results|flow|gds)/)", "", str(text or ""))
    text = re.sub(r"(?<![\w/])/(?:tmp|home|root)/\S*", "(own folder)", text)
    return re.sub(r"\s+", " ", text).strip()


def tests(text):
    """'tb/hbf_csr route/late, early (new)' -> ['tb/hbf_csr/test_route.py::late', 'tb/hbf_csr/test_route.py::early']"""
    out, near = [], [p for m in re.findall(r"tb/[\w/]+", text) for p in (m, m.rpartition("/")[0]) if "/" in p]
    listed = False
    for m in re.finditer(r"\w+", text):
        w, before = m[0], text[max(0, m.start() - 12):m.start()]
        if not ("_" in w or re.search(r"(/|\.py(:\d+)? )$", before) or listed and re.search(r"(, |, and |\) )$", before)):
            listed = listed and w == "new"
            continue
        name = next((n for n in (w, f"test_{w}") if n in TESTS), None)
        mine = [f for f in TESTS.get(name, []) if any(f.startswith(n + "/") or f == n + ".py" for n in near)]
        listed = bool(mine)
        out += [f"{f}::{name}" for f in mine if f"{f}::{name}" not in out]
    return out


def answers(folder):
    out = {}
    for f in sorted(Path(folder).glob("*.json")):
        for r in json.loads(f.read_text()):
            where = [w for w in re.findall(r"(?:rtl|tb|model|flow|ontology|docs)/[\w./-]+(?::\d+)?", clean(r.get("where")))]
            out.setdefault(r["id"], []).append({"by": f.stem, "state": r["state"], "where": where, "tests": tests(clean(r.get("test"))), "test": clean(r.get("test")), "why": clean(r.get("why"))})
    return dict(sorted(out.items(), key=lambda x: [int(n) if n.isdigit() else n for n in re.findall(r"\d+|[a-z]", x[0])]))


def headings(spec):
    """Line -> number of the section it stands in. Items of a list have one number and no point inside: only a chapter without sections looks like that."""
    lines, at, out = Path(spec).read_text().splitlines(), (0,), []
    tops = {int(m[1]) for x in lines for m in [re.match(r"\s*(\d{1,2})\.\d{1,2}\.\s+[A-Z]", x)] if m}
    for x in lines:
        m = re.match(r"(\s*)(\d{1,2}(?:\.\d{1,2}){0,4})\.\s+[A-Z]", x)
        if m and "...." not in x:
            new = tuple(map(int, m[2].split(".")))
            if new > at and (len(new) > 1 and new[0] <= at[0] + 2 or len(new) == 1 and len(m[1]) < 2 and new[0] == at[0] + 1 and len(x) < 70 and not re.search(r"[.,;]$", x)):
                at = new
        out.append(".".join(map(str, at)))
    return out


def functions(path):
    return {n.name for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} if path.suffix == ".py" else set()


def places(entries):
    """What a trace names as tests: tests of a bench, places of a check (a line of a reference model, a rule in a bench), and what is not here."""
    named, checks, absent = [], [], []
    for t in map(clean, entries):
        got = tests(t)
        m = re.match(r"([\w/.]+\.(?:py|sv)):(\d+)\s*(\w*)", t)
        there = m and (ROOT / m[1]).exists() and int(m[2]) <= len((ROOT / m[1]).read_text().splitlines())
        if not got and there and not Path(m[1]).name.startswith("test_") and len(TESTS.get(m[3], [])) == 1:
            got = [f"{TESTS[m[3]][0]}::{m[3]}"]                     # a line of a model that a test of another bench uses
        named += got
        if there and (not Path(m[1]).name.startswith("test_") or not got and (m[3] in functions(ROOT / m[1]) or not re.fullmatch(r"\w+", t.partition(" ")[2] or "-"))):
            checks.append(f"{m[1]}:{m[2]}")
        elif not got:
            absent.append(t)
    return [list(dict.fromkeys(x)) for x in (named, checks, absent)]


def clauses(files, spec):
    section, out = headings(spec) if spec else [], []
    for f in files:
        d = json.loads(Path(f).read_text())
        for r in d if isinstance(d, list) else d.values():
            line = r.get("spec_line") or 0
            named, checks, absent = places(r.get("tests", []))
            rows = []
            for x in r.get("results", []):
                file, _, key = x.partition("#")
                key = re.sub(r"\s+\(.*\)$", "", key)
                if file.endswith(".json") and stored(Path(file).name, key) is not None:
                    rows.append(f"{Path(file).name}#{key}")
                else:
                    absent.append(clean(f"{Path(file.split(' ')[0]).name}#{key}" if key else Path(file.split(" ")[0]).name))
            out.append({"id": r["id"], "need": r["id"], "text": clean(r["statement"]), "line": line, "section": section[line - 1] if section and line else "", "verdict": r["verdict"],
                        "tests": named, "checks": checks, "rows": list(dict.fromkeys(rows)), "absent": list(dict.fromkeys(absent)), "why": clean(r.get("why")), "missing_test": clean(r.get("missing_test"))})
    out.sort(key=lambda c: (c["line"], c["id"], c["text"]))
    seen = Counter()
    for c in out:                               # the lists name the group of ontology/hbf_requirements.toml; every sentence needs a name of its own
        c["id"] = f"{c['need']}_{c['line']}"
        seen[c["id"]] += 1
        if seen[c["id"]] > 1:
            c["id"] += f"_{seen[c['id']]}"
    return out


def into_needs(got):
    """Every [[need]] lists its statements, so that none of them can get lost without a word."""
    path = ROOT / "ontology/hbf_requirements.toml"
    parts, left = re.split(r"(?m)^(?=\[\[need\]\]$)", path.read_text()), {}
    for c in got:
        left.setdefault(c["need"], []).append(c["id"])
    for i, part in enumerate(parts):
        if m := re.search(r'(?m)^id = "(\w+)"', part):
            mine = left.pop(m[1], [])
            part = re.sub(r"(?m)^statements = \[.*\]\n", "", part)
            body = re.match(r"\[\[need\]\]\n(?:\w+ = .*\n)+", part)[0]
            parts[i] = body + (f"statements = {json.dumps(mine)}\n" if mine else "") + part[len(body):]
    if left:
        sys.exit(f"ontology/hbf_requirements.toml has no {', '.join(left)}: nothing written")
    path.write_text("".join(parts))


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--answers")
    a.add_argument("--clauses", nargs="*")
    a.add_argument("--spec")
    a.add_argument("-v", "--verbose", action="store_true")
    o = a.parse_args()
    if bad := [f for f in o.clauses or [] if not f.endswith("_checked.json")]:
        sys.exit(f"{', '.join(Path(f).name for f in bad)}: only lists that a second reader has checked")
    for name, got in (("answers", o.answers and answers(o.answers)), ("clauses", o.clauses and clauses(o.clauses, o.spec))):
        if got:
            (ROOT / f"rules/{name}.json").write_text(json.dumps(got, ensure_ascii=False, indent=1) + "\n")
            print(f"rules/{name}.json: {len(got)}")
    if o.clauses and got:
        into_needs(got)
        gone = Counter(a for c in got for a in c["absent"])
        print(f"{sum(bool(c['absent']) for c in got)} statements name something that is not in the repository: {len([a for a in gone if '.py' in a or '.sv' in a])} tests, "
              f"{len([a for a in gone if '.log' in a])} logs, {len([a for a in gone if '.json' in a])} stored rows")
        for a, n in gone.most_common() if o.verbose else ():
            print(f"  {n:3} {a}")


if __name__ == "__main__":
    main()
