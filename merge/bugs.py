#!/usr/bin/env python3
"""Do the texts that the planted bugs change still stand in the merged circuits, exactly once? Nothing runs here.

  python3 bugs.py [folder of tests ...]
Reads the lists of every tb/**/mutate.py as data: only imports, assignments and definitions are carried out, never main()."""
import ast, re, sys, types
from pathlib import Path
R = Path(__file__).resolve().parent / "repo"; sys.dont_write_bytecode = True
FAKE = {"cocotb_tools": (), "cocotb_tools.runner": ("get_runner",), "cocotb_tools.check_results": ("get_results",), "cocotb": ()}


def lists(p):
    for n, names in FAKE.items():
        sys.modules.setdefault(n, types.ModuleType(n))
        for x in names: setattr(sys.modules[n], x, None)
    here = [str(p.parent), str(p.parent.parent)]; sys.path[:0] = here
    for m in ("run", "bench", "host", "ref"): sys.modules.pop(m, None)
    t = ast.parse(p.read_text()); t.body = [n for n in t.body if isinstance(n, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.FunctionDef, ast.ClassDef))]
    m = types.ModuleType("m"); m.__file__ = str(p)
    try: exec(compile(t, str(p), "exec"), m.__dict__)
    finally: del sys.path[:2]
    return {k: v for k, v in m.__dict__.items() if k.isupper() and isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)) and len(v[0]) >= 3 and all(isinstance(x, str) for x in v[0][:2])}


def place(p, f):
    for c in (R / f, p.parent / f, *sorted((R / "rtl").rglob(f)), *sorted((R / "rtl").rglob(f"hbf_wr_{f}.sv")), *sorted((R / "tb").rglob(f))):
        if c.is_file(): return c


def bench(p):
    n = bad = 0
    for k, v in lists(p).items():
        if k in ("SETS",): continue
        for e in v:
            host = k == "DRIVER"; name, file, text = (e[0], "host.py", e[1]) if host else e[:3]
            if not isinstance(text, (str, tuple)): continue
            f = place(p, file)
            if f is None:
                if not file.endswith((".sv", ".py")) and k != "BUGS": continue
                print(f"  {k} {name}: no file {file}"); bad += 1; continue
            for t in text if isinstance(text, tuple) else (text,):
                n += 1; c = f.read_text().count(re.sub("[«»]|<<(?=.*>>)|>>", "", t, flags=re.S) if "«" in t else re.sub(r"(.*)<<(.*)>>(.*)", r"\1\2\3", t, flags=re.S) if "link" in str(p) else t)
                if c != 1: print(f"  {name}: {f.relative_to(R)}: found {c} times: {t[:150]!r}"); bad += 1
    print(f"{p.parent.relative_to(R)}: {n} texts, {bad} not there exactly once"); return bad


if __name__ == "__main__":
    ps = sorted((R / "tb").rglob("mutate.py")); ps = [p for p in ps if not sys.argv[1:] or str(p.parent.relative_to(R)) in sys.argv[1:]]
    tot = 0
    for p in ps:
        try: tot += bench(p)
        except Exception as e: print(f"{p.parent.relative_to(R)}: cannot be read: {type(e).__name__}: {e}"); tot += 1
    sys.exit(bool(tot))
