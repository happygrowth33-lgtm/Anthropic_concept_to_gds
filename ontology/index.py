#!/usr/bin/env python3
"""Keeps results/index.toml: which command wrote a result, when, and the digest of the sources it ran on.

  python ontology/index.py               state of every result: made from today's sources, or what has changed since; files that nobody has listed
  python ontology/index.py history       fills in `commit` and `digest` where they are missing, from the commit that brought the file

A result is repeated with rules/rerun.py, which writes date and digest, too. There is no way to write a digest without a run or a commit, and a commit
counts only if it did not change the sources, too. Benches that write `sources` into their rows need nothing of this.
"""
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from stored import INDEX, ROOT, Stored, Tree, Wrong

git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


def put(name, values, where=None):
    """Writes lines into the entry of a file, or of its rows that fit `where`, and leaves the rest of the list as it is. A value None takes a line out."""
    parts = re.split(r"(?m)^(?=\[)", INDEX.read_text())
    i = next(k for k, p in enumerate(parts) if p.startswith("[[file]]") and f'name = "{name}"\n' in p)
    if where:
        end = next((k for k in range(i + 1, len(parts)) if not parts[k].startswith("[[file.row]]")), len(parts))
        there = next((k for k in range(i + 1, end) if tomllib.loads(parts[k])["file"]["row"][0]["where"] == where), None)
        if there is None:
            parts[end - 1] = parts[end - 1].rstrip("\n") + "\n\n"
            parts.insert(end, "[[file.row]]\nwhere = { " + ", ".join(f"{k} = {line(v)}" for k, v in where.items()) + " }\n\n")
            there = end
        i = there
    body, tail = re.fullmatch(r"(.*?)(\n*)", parts[i], re.S).groups()
    for k, v in values.items():
        body = re.sub(rf"(?m)^{k} = .*\n?", "", body).rstrip("\n") + (f"\n{k} = {line(v)}" if v is not None else "")
    parts[i] = body + (tail or "\n")
    INDEX.write_text("".join(parts))


def line(v):
    return json.dumps(v, ensure_ascii=False)


def from_history():
    trees = {}
    s = Stored()
    for name, e in s.files.items():
        for r in e.get("row", [e]):
            if r.get("digest") or not e.get("start", r.get("start")) or not (ROOT / "results" / name).exists():
                continue
            c = r.get("commit") if r is not e else ("" if git("status", "--porcelain", f"results/{name}") else git("log", "-1", "--format=%h", "--", f"results/{name}"))
            if not c:
                print(f"{name}{' ' + str(r['where']) if r is not e else ''}: in no commit as it is now, needs a run")
                continue
            try:
                d = trees.setdefault(c, Tree(c)).digest(r.get("start", e.get("start")))
            except Wrong as x:
                print(f"{name}: {x} in {c}")
                continue
            if d == s.now.digest(r.get("start", e.get("start"))) and moved(c, r.get("start", e.get("start"))):
                print(f"{name}: {c} brought it together with changed sources, nobody knows on which of them it ran: needs a run")
                continue
            put(name, {"at": git("log", "-1", "--format=%cI", c)[:16], "commit": c, "digest": d}, r.get("where"))
    for name, e in Stored().files.items():          # the file itself, if it is still as the commit has it
        c = e.get("commit") or next((r["commit"] for r in e.get("row", []) if r.get("commit")), None)
        if c and not e.get("content") and git("rev-parse", f"{c}:results/{name}") == git("hash-object", f"results/{name}"):
            put(name, {"content": s.content(f"results/{name}")})


def moved(commit, start):
    """The commit changed these sources."""
    try:
        return Tree(f"{commit}^").digest(start) != Tree(commit).digest(start)
    except (Wrong, subprocess.CalledProcessError):
        return True


def changed(tree, commit, start):
    """Which sources are not the same as in that commit."""
    old = Tree(commit)
    now, then = set(tree.sources(start)), set(old.sources(start))
    return sorted(f for f in now | then if f not in now or f not in then or tree.bare(f) != old.bare(f))


def show():
    s, count = Stored(), {}
    for name, e in s.files.items():
        for r in e.get("row", [None]):
            state, why = s.age(name, r["where"] if r else None)
            if not (ROOT / "results" / name).exists():
                state, why = "missing", "no such file"
            count[state] = count.get(state, 0) + 1
            if state != "today":
                m, what = (e | (r or {})), ""
                if state == "older" and m.get("commit"):
                    try:
                        what = ": " + ", ".join(changed(s.now, m["commit"], m["start"]))
                    except (Wrong, subprocess.CalledProcessError):
                        pass
                print(f"{state:8} {name}{' ' + ' '.join(map(str, r['where'].values())) if r else ''}  ({why}){what}")
    listed = set(s.files)
    rest = sorted(p.name for p in (ROOT / "results").glob("*.json") if p.name not in listed)
    print(", ".join(f"{v} {k}" for k, v in count.items()) + f"; {len(rest)} files that no metric uses are not in the list")


if __name__ == "__main__":
    from_history() if sys.argv[1:] == ["history"] else show()
