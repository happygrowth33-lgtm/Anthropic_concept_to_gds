#!/usr/bin/env python3
"""samefiles.py <copy> <run.py> <arguments>: does the copy of an engineer have the same files as the set for this bench? Then what passed there counts for the set."""
import hashlib, sys
from pathlib import Path
H = Path(__file__).resolve().parent; t = (H / "runs.py").read_text(); exec(compile(t[:t.index("rows = []; head")], "runs.py", "exec"))
copy, cmd = Path(sys.argv[1]), " ".join(["python3", *sys.argv[2:]]); head = git("rev-parse", "--short", "HEAD").decode().strip()
names = files_of(head, cmd, "") or sys.exit("no list"); md = lambda p: hashlib.md5(p.read_bytes()).hexdigest()[:8] if p.exists() else "none"
other = [f"{Path(f).name} {md(R / f)}/{md(copy / f)}" for f in names if md(R / f) != md(copy / f)]
print(f"{cmd[8:]}: {len(names)} files, {len(other)} other" + (": " + ", ".join(other[:9]) if other else ""))
