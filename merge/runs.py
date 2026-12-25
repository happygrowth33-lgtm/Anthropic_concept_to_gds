#!/usr/bin/env python3
"""runs.py: the runs of merge/results/runs.tsv as rows (command, date, digests, tests) and what of them counts for the set of today.

A run counts if every circuit and every file of the bench that it read is the same today: `rtl` and `bench` are sha256 (first 12 digits) over the bytes of
these files, taken out of git at the commit of the run. Writes results/runs.json and results/runs.md."""
import ast, hashlib, json, os, re, shlex, subprocess, sys
from pathlib import Path
S = Path("$S"); H = S / "merge"; R = H / "repo"; L = H / "work/lists.json"
git = lambda *a: subprocess.run(["git", "-C", str(R), *a], capture_output=True, check=True).stdout
lists = json.loads(L.read_text()) if L.exists() else {}; trees = {}
def blobs(c):
    if c not in trees: trees[c] = {l.split("\t")[1]: l.split()[2] for l in git("ls-tree", "-r", c).decode().splitlines()}
    return trees[c]
def folder(commit):
    """A checkout of that commit, or the repository itself."""
    for d in [R, *sorted((H / "runs").iterdir())]:
        if subprocess.run(["git", "-C", str(d), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() == commit: return d
    return None
def scripts(d, here):
    """The python files of a bench folder and what they import out of the repository."""
    everything = {}
    for f in [*sorted((d / "tb").rglob("*.py")), *sorted((d / "model").rglob("*.py"))]: everything.setdefault(f.stem, []).append(f)
    todo, seen = sorted((d / here).glob("*.py")), []
    if str(here) == "tb": todo = [f for f in todo]
    while todo:
        f = todo.pop(0)
        if f in seen: continue
        seen.append(f)
        for n in ast.walk(ast.parse(f.read_text())):
            for m in [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []:
                c = everything.get(m.split(".")[-1], []); near = [g for g in c if g.parent == f.parent] or [g for g in c if g.parent in f.parents] or c[:1]
                todo += near
    return [str(f) for f in seen]
def files_of(commit, cmd, env):
    """Circuits and bench files that this command reads at that commit."""
    k = f"{commit} {env} {cmd}"
    if k not in lists:
        d = folder(commit); w = cmd.split()
        if not d: return None
        if w[0].startswith("python") and w[1].endswith("run.py"):
            w = [w[1], *w[2:]]
            if len(w) > 1 and "," in w[1]: w[1] = w[1].split(",")[0]
            p = subprocess.run([str(S / "eda/bin/python3"), str(H / "lintrun.py"), *w], cwd=d, env=os.environ | {"LIST": "1", "PATH": f"{S}/eda/bin:" + os.environ["PATH"]} | dict(x.split("=", 1) for x in shlex.split(env)), capture_output=True, text=True)
            t = p.stdout.split("FILES\n"); out = t[1].split() if len(t) > 1 else []
            if not out: print("no list:", cmd, p.stdout[-300:], p.stderr[-500:], file=sys.stderr); return None
            out += scripts(d, Path(w[0]).parent)
        else:
            here = Path(next(x for x in w if x.endswith((".sh", ".py")))).parent
            if str(here).startswith(str(H)): here = Path("tb/stage")            # my scripts stage_all.sh and work/stage_hbm.sh
            out = subprocess.run([sys.executable, str(H / "closure.py"), *[str(f) for f in sorted((d / here).glob("*.sv"))]], cwd=d, env=os.environ | {"REPO": str(d)}, capture_output=True, text=True).stdout.split() + [str(f) for f in sorted((d / here).iterdir()) if f.is_file()]
        rel = []
        for f in out:
            f = str(f).replace(str(d) + "/", "")
            if f not in rel and Path(f).name not in ("run.py", "mutate.py", "synth.py"): rel.append(f)
        lists[k] = rel; L.write_text(json.dumps(lists))
    return lists[k]
def digest(commit, names):
    b = blobs(commit); h = hashlib.sha256()
    for f in names:
        if f in b: h.update(git("cat-file", "blob", b[f]))
    return h.hexdigest()[:12]
rows = []; head = git("rev-parse", "--short", "HEAD").decode().strip(); now = blobs(head)
for l in (H / "results/runs.tsv").read_text().splitlines():
    n, c, dirty, t0, sec, rc, cmd, env, text = (l.split("\t") + ["", "", ""])[:9]
    log = H / "log" / f"{n}.log"
    if not text and log.exists():                               # the first rows do not have the numbers: out of the log, if it is that run's
        t = log.read_text(errors="replace"); end = re.findall(r"^rc \d+ (\d\d):(\d\d)", t, re.M); start = int(t0[3:5]) * 60 + int(t0[6:])
        if end and 0 <= int(end[-1][0]) * 60 + int(end[-1][1]) - start - int(sec) // 60 <= 2: text = t
    sums = [list(map(int, x)) for x in re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", text)]
    r = dict(name=n, command=(env.strip() + " " + cmd).strip(), date=f"2026-12-{t0.replace('-', ' ')} UTC", commit=c, seconds=int(sec), exit=int(rc), passed=sum(x[1] for x in sums), failed=sum(x[2] for x in sums), skipped=sum(x[3] for x in sums))
    names = files_of(c, cmd, env.strip())
    if names is None: r["state"] = "no list of files"; rows.append(r); continue
    then = blobs(c); rtl = [f for f in names if f.startswith("rtl/")]; other = [f for f in names if not f.startswith("rtl/")]
    r |= dict(rtl=digest(c, rtl), bench=digest(c, other), files=len(rtl))
    r["changed"] = [f for f in names if then.get(f) != now.get(f)]
    r["state"] = "counts" if not r["changed"] else "older"
    rows.append(r)
last = {}
for r in rows: last[r["name"]] = r                              # a name that ran twice: only the last log is there
rows = [r for r in rows if last[r["name"]] is r]
(H / "results/runs.json").write_text(json.dumps(rows, indent=1) + "\n")
say = lambda r: "passed" if not r["exit"] and not r["failed"] else "FAILED"
md = [f"| run | command | state of the set | verdict | tests | time | on the files of the set ({head})? |", "|---|---|---|---|---|---|---|"]
for r in rows:
    md.append(f"| {r['name']} | `{r['command']}` | {r['commit']}, {r['date'][8:19]} | {say(r)} | {r['passed']} passed, {r['failed']} failed" + (f", {r['skipped']} skipped" if r["skipped"] else "") + f" | {r['seconds']} s | " + ("yes, circuits " + r["rtl"] if r["state"] == "counts" else r["state"] + (": " + ", ".join(Path(f).name for f in r["changed"][:6]) + (f" and {len(r['changed']) - 6} more" if len(r["changed"]) > 6 else "") if r.get("changed") else "")) + " |")
(H / "results/runs.md").write_text("\n".join(md) + "\n"); print("\n".join(md))
