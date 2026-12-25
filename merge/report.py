#!/usr/bin/env python3
"""report.py: writes merge/report.md out of table.toml, results/layouts.json, results/old_rows.md, results/runs.md and open.md (written by hand). Prints the counts."""
import collections, difflib, json, sys, time
from pathlib import Path
import merge
H = merge.HERE; t = merge.load()["files"]; old = merge.old_states()
WHO = {"M": "shared", "push": "repository", "dec2": "dec", "ucie": "adapter", "tile4": "tile"}
name = lambda s: ", ".join(WHO.get(x, x) for x in s.split(","))
text = lambda h: (merge.STORE / h).read_text(errors="replace").splitlines()
def lines(h, mine):
    """Lines that stand only in the version h, lines that stand only in the set."""
    d = [l for l in difflib.unified_diff(text(h), mine, lineterm="", n=0) if l[0] in "+-" and not l.startswith(("+++", "---"))]
    return sum(l[0] == "-" for l in d), sum(l[0] == "+" for l in d)
n = collections.Counter(); rows = {}
for f, e in t.items():
    now = [x.split(":") for x in e["seen"] if not x.startswith("old:")]; n["files"] += 1
    if e["from"] == "-": n["left out"] += 1; rows.setdefault("Files that are not in the common set", []).append(f"| {f} | {'; '.join(name(w) for w, _ in now)} | - | {e['why']} |"); continue
    if len({h for _, h in now} | ({e['md5']} if e["from"] == "hand" else set())) < 2:
        n["one version"] += 1; n["one version, only in one copy"] += len(now[0][0].split(",")) == 1 if now else 0; continue
    n["several versions"] += 1
    src = merge.HAND / f if e["from"] == "hand" else merge.STORE / e["md5"]; mine = src.read_text(errors="replace").splitlines(); parts = []; older = True
    for w, h in now:
        if h == e["md5"]: parts.append(f"{name(w)}: **taken**"); continue
        a, b = lines(h, mine); o = h in old.get(f, ()) and "M" not in w.split(","); older &= o
        parts.append(f"{name(w)}: {'older state, ' if o else ''}-{a} +{b}")
    kind = "made of two or more sides" if e["from"] == "hand" else "one side, the others are older states" if older else "one side, which holds what the others have"
    n[kind] += 1; group = "/".join(Path(f).parts[:2]) if len(Path(f).parts) > 2 else Path(f).parts[0]
    rows.setdefault(group, []).append(f"| {f} | {'; '.join(parts)} | {'both, ' if e['from'] == 'hand' else ''}{e['md5'][:8]} {'' if e['from'] == 'hand' else 'from ' + name(e['from'])} | {e['why']} |")
out = [f"# One set of circuits and test benches: what was merged", "", f"Written by `merge/report.py`, {time.strftime('%d December %H:%M', time.gmtime())} UTC, from `merge/table.toml`; the set is `merge/repo` (git, nothing pushed).", ""]
for part in ("open.md", "results/runs.md"):
    p = H / part
    if p.exists(): out += [p.read_text().rstrip(), ""]
out += ["## Counts", "", "| files | number |", "|---|---|"] + [f"| {k} | {n[k]} |" for k in ("files", "one version", "several versions", "one side, the others are older states", "one side, which holds what the others have", "made of two or more sides", "left out")] + [""]
out += ["## Files with more than one version", "", "`-a +b`: a lines of this version do not stand in the set, b lines of the set do not stand in this version. \"older state\": the version is an earlier state of the shared folder or the repository, so nothing of its own is lost.", ""]
for g in sorted(rows): out += [f"### {g}", "", "| file | versions | in the set | decision |", "|---|---|---|---|", *rows[g], ""]
p = H / "results/layouts.json"
if p.exists():
    L = json.loads(p.read_text()); out += ["## Circuit files and the layouts made of them", "", "\"same\": the synthesis reads the same as in the set (comments and assertions do not count). Newest runs first; all runs stand in `results/layouts.md`.", "",
                                         "| file | md5 in the set | layouts of the same circuit | layouts of another state (md5) |", "|---|---|---|---|"]
    for f, e in sorted(L["files"].items()):
        good = [x for k, r in e["runs"].items() if k.split()[0] in ("same", "comment", "used_part_the_same") for x in r]; bad = [f"{x} ({k.split()[1]})" for k, r in e["runs"].items() if k.split()[0] == "other" for x in r]
        if good or bad: out.append(f"| {f} | {e['md5']} | {', '.join(good) or '-'} | {', '.join(bad) or '-'} |")
    out += ["", "Circuit files that no layout has read: " + ", ".join(f"{f} {e['md5']}" for f, e in sorted(L["files"].items()) if not e["runs"]) + ".", ""]
p = H / "results/old_rows.md"
if p.exists(): out += [p.read_text().rstrip(), ""]
(H / "report.md").write_text("\n".join(out) + "\n"); print(dict(n)); print("report.md:", len(out), "lines")
