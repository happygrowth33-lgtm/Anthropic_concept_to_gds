#!/usr/bin/env python3
"""A test that was in one of the versions must be in the merged one. Names of the test functions in every version of every test file (today's and those
of the store that stand in the table) against those of the set. Prints the names that the set does not have, with the copies that have them."""
import ast, sys
from pathlib import Path
import merge
def tests(b):
    try: t = ast.parse(b)
    except SyntaxError: return set()
    return {f.name for f in ast.walk(t) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and any("test" in ast.unparse(d) or "parametrize" in ast.unparse(d) for d in f.decorator_list)}
T, t, bad = merge.survey(), merge.load()["files"], 0
now = {f: {} for f in T if f.startswith("tb/") and Path(f).name.endswith(".py")}
have = {}                                                 # folder: names in the set
for f in now:
    p = merge.REPO / f
    if p.exists(): have.setdefault(str(Path(f).parent), set()).update(tests(p.read_bytes()))
for f in sorted(now):
    v = {}
    for x in t.get(f, {}).get("seen", ()): w, h = x.split(":"); v.setdefault(h, set()).add(w)
    for w, h in T[f].items(): v.setdefault(h, set()).add(w)
    for h, w in v.items():
        if not (merge.STORE / h).exists(): continue
        gone = tests((merge.STORE / h).read_bytes()) - have.get(str(Path(f).parent), set())
        if gone: bad += 1; print(f"{f} ({','.join(sorted(w))} {h[:8]}): {', '.join(sorted(gone))}")
print(sum(map(len, have.values())), "test functions in the set;", bad, "versions of files have a test that it has not")
