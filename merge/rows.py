#!/usr/bin/env python3
"""rows.py: which stored rows of the test benches ran on exactly the files of the set? Looks into the results of every run and copy (mine and those of the
owners), calculates the digest of today the way rules/evidence.py does it, and keeps the rows that fit.

  rows.py            refreshes rulecheck/ (rules and ontology of rules_repo, circuits and benches of the set, newest stored results), collects,
                     writes results/rows/<file>.json (row + "found_in") and results/rows.md (one line per command, tests without a row)
  rows.py --old      only the list of stored results whose circuits have changed: rules/rerun.py --list in rulecheck, into results/old_rows.txt"""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path
S = Path("$S"); H = S / "merge"; C = H / "rulecheck"; R = H / "repo"; M = Path("this repository")
skip = shutil.ignore_patterns("__pycache__", ".git", "sim_build", "*.vcd")
def fresh():
    C.mkdir(exist_ok=True)
    for part, root in (("rules", S / "rules_repo"), ("ontology", S / "rules_repo"), ("wip", S / "rules_repo"), ("flow", M), ("rtl", R), ("tb", R), ("model", S / "rules_repo"), ("third_party", R), ("results", S / "rules_repo")):
        shutil.rmtree(C / part, ignore_errors=True)
        if (root / part).exists(): shutil.copytree(root / part, C / part, ignore=skip, symlinks=True)
    for f in sorted((M / "results").iterdir()):               # the shared folder has the newer rows of the engineers
        g = C / "results" / f.name
        if f.is_file() and (not g.exists() or f.stat().st_mtime > (S / "rules_repo/results" / f.name).stat().st_mtime if (S / "rules_repo/results" / f.name).exists() else True): shutil.copy2(f, g)
def places():
    """Every folder with stored rows, mine first, newest first."""
    out = subprocess.run(f"find {S} -maxdepth 7 ( -path {S}/rules_repo -o -path {C} -o -path {H}/results -o -path {S}/build/rules -o -path {S}/work_soc_arch ) -prune -o -name '*_tests.json' -print".split() if False else
                         ["bash", "-c", f"find {S} -maxdepth 7 \\( -path {S}/rules_repo -o -path {C} -o -path {H}/results -o -path {S}/build/rules -o -path {S}/work_soc_arch \\) -prune -o -name '*_tests*.json' -print"], capture_output=True, text=True).stdout.split()
    return sorted([Path(x) for x in out] + sorted((M / "results").glob("*_tests*.json")), key=lambda p: -p.stat().st_mtime)
def collect():
    sys.path[:0] = [str(C / "ontology"), str(C / "rules")]; sys.dont_write_bytecode = True
    import evidence
    kept, load = {}, evidence.load
    def once(path):
        if path not in kept:
            sys.path.insert(0, str(path.parent)); own = {f.stem for f in path.parent.glob("*.py")}      # a bench imports its neighbours (as_read, cdc)
            for x in own & set(sys.modules): del sys.modules[x]
            m = kept[path] = load(path); sys.path.pop(0)
            for x in own & set(sys.modules): del sys.modules[x]
            if hasattr(m, "digest"):
                d, seen = m.digest, {}
                def fast(files, *a, _d=d, _s=seen):
                    k = tuple(map(str, files)) if isinstance(files, (list, tuple)) else files
                    if k not in _s: _s[k] = _d(files, *a)
                    return _s[k]
                m.digest = fast
        return kept[path]
    evidence.load = once
    def csr(self, m, env, args):                              # the sources depend on MGT=, rules/evidence.py does not know that yet
        m.MGT = next((a[4:] for a in args if a.startswith("MGT=")), "")
        try: return {"sources": m.made_from(args[0])}
        finally: m.MGT = ""
    evidence.Csr.today = csr
    good, near = {}, {}                                       # file: {command: row}; the newest that fits, the newest that does not
    all_places = places(); names = {b.file.name: b for b in evidence.BENCHES}
    for p in all_places:
        name = next((n for n in names if p.name == n or (p.name.endswith("_tests.json") and p.name.split("_")[-3:] == n.split("_")[-3:])), None)
        b = names.get(p.name) or names.get(name)
        if not b: continue
        kept_file, b.file = b.file, p
        try:
            for cmd, path, verdicts, now, row in b.rows():
                box = (good if now else near).setdefault(kept_file.name, {}); o = box.get(cmd)
                mine = dict(row); mine["found_in"] = str(p.parent); known = {re.split(r"[ ,(]", f)[0].split(".")[-1] for f in row["failed"] if "known fault" in f} if isinstance(row.get("failed"), list) else set()
                mine["_tests"] = {f"{path.name}::{t}": "known fault" if t in known else v for t, v in verdicts.items()}
                if o is None or (o.get("found_in") == str(p.parent) and o.get("date") == mine.get("date")):
                    if o is not None: mine["_tests"] = o["_tests"] | mine["_tests"]
                    box[cmd] = mine
        except Exception as e: print(f"{p}: {type(e).__name__}: {e}", file=sys.stderr)
        b.file = kept_file
    return evidence, good, near
if __name__ == "__main__":
    if "--old" not in sys.argv or not C.exists(): fresh()
    if "--old" in sys.argv:
        r = subprocess.run([sys.executable, "rules/rerun.py", "--list"], cwd=C, capture_output=True, text=True); (H / "results/old_rows.txt").write_text(r.stdout + r.stderr); print(r.stdout[-1500:], r.stderr[-1500:]); sys.exit()
    ev, good, near = collect(); out = H / "results/rows"; shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True); md = []
    for b in ev.BENCHES:
        n = b.file.name; g = good.get(n, {}); md += [f"### {n}", ""]
        (out / n).write_text(json.dumps({c: {k: v for k, v in r.items() if k != "_tests"} for c, r in g.items()}, indent=1, ensure_ascii=False) + "\n")
        done = {}
        for c, r in sorted(g.items()):
            t = r["_tests"]; bad = sorted(k for k, v in t.items() if v == "failed"); kn = sorted(k for k, v in t.items() if v == "known fault"); md.append(f"- `{c}`: {len(t) - len(bad) - len(kn)} passed" + (f", FAILED: {', '.join(bad)}" if bad else "") + (f", found their known fault (round two): {', '.join(kn)}" if kn else "") + f"; {r.get('date', 'no date')}; {str(r.get('sources') or r.get('version') or '')[:60]}; {r['found_in'].replace(str(S) + '/', '')}")
            for k, v in t.items(): done[k] = "failed" if "failed" in (v, done.get(k)) else v
        want = {f"{p.name}::{x}" for p in sorted((C / b.dir.relative_to(ev.ROOT)).glob("test_*.py")) for x in ev.tests_in(p)}
        gone = sorted(want - set(done)); md += [f"- tests of this folder without a row on these files: {len(gone)} of {len(want)}" + (f": {', '.join(gone)}" if gone else ""), ""]
    (H / "results/rows.md").write_text("\n".join(md) + "\n"); print("\n".join(md)[:6000])
