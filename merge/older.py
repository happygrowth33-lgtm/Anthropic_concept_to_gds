#!/usr/bin/env python3
"""Files whose version in the set is an OLD state of the repository: its text stands in the history of push_new before the newest commit of the file."""
import subprocess, hashlib, tomllib
from pathlib import Path
S = Path("$S"); P = S/"push_new"
t = tomllib.loads((S/"merge/table.toml").read_text())["files"]
md = lambda b: hashlib.md5(b).hexdigest()[:12]
g = lambda *a: subprocess.run(["git","-C",P,*a],capture_output=True).stdout
hist = {}
for line in g("log","--format=@%h %ad","--date=format:%d %H:%M","--raw","--no-renames","--no-abbrev","--","rtl","tb").decode().splitlines():
    if line.startswith("@"): c = line[1:]
    elif line.startswith(":"):
        blob, f = line.split()[3], line.split("\t")[1]; hist.setdefault(f, []).append((c, blob))
bad = []
for f, e in t.items():
    if f not in hist or e["from"] == "-": continue
    v = []
    for c, blob in hist[f]:
        if set(blob) == {"0"}: v.append((c, "gone")); continue
        v.append((c, md(g("cat-file","blob",blob))))
    if e["md5"] != v[0][1] and e["md5"] in [x[1] for x in v[1:]]: bad.append((f, e["from"], e["md5"], v[0]))
for b in bad: print(*b)
print(len(bad), "files of", len(hist), "in the set are older than the repository")
