#!/usr/bin/env python3
"""closure.py <file.sv> ...: which files of rtl/ does a set of files need, following the instances? Prints the names that are missing.  No argument: the tree of every module."""
import re, sys
from pathlib import Path
R = Path(__file__).resolve().parent / "repo"
def bare(t): return re.sub(r"//[^\n]*|/\*.*?\*/|\"[^\"\n]*\"", " ", t, flags=re.S)
text = {f: bare(f.read_text()) for f in sorted((R / "rtl").rglob("*.sv")) if f.name != "npu_kit.sv"}
where = {}
for f, t in text.items():
    for m in re.findall(r"^\s*(?:module|package|interface)\s+(?:automatic\s+)?(\w+)", t, re.M): where.setdefault(m, []).append(f)
ALL = "|".join(sorted(where, key=len, reverse=True))
def uses(t): return {m for m in re.findall(rf"\b({ALL})\b(?=\s*(?:#\s*\(|`\w+|\w+\s*(?:\[[^\]]*\]\s*)?\(|::))", t)}
need = {f: {g for m in uses(t) for g in where[m]} - {f} for f, t in text.items()}
def closure(fs):
    seen, todo = set(), list(fs)
    while todo:
        f = todo.pop()
        if f in seen: continue
        seen.add(f); todo += need.get(f, ())
    return seen
if __name__ == "__main__":
    fs = [R / a for a in sys.argv[1:]]
    extra = [R / a for a in sys.argv[1:] if not (R / a).resolve() in text]
    for f in extra: need[f] = {g for m in uses(bare(f.read_text())) for g in where[m]}
    for f in sorted(closure(fs) - set(fs)): print(f.relative_to(R))
    for m, w in where.items():
        if len(w) > 1 and not fs: print("twice:", m, [str(x.relative_to(R)) for x in w])
