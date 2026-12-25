#!/usr/bin/env python3
"""unused.py: circuits that nobody instantiates, and planted bugs in a file that the bench does not simulate (they could never be found)."""
import sys; sys.argv = sys.argv[:1]
import bugs, closure as c
from pathlib import Path
R = c.R; tb = {f: c.bare(f.read_text()) for f in sorted((R / "tb").rglob("*.sv"))}; used = {}
for f, t in {**c.text, **tb}.items():
    for m in c.uses(t): used.setdefault(m, set()).add(f)
dead = {f for f in c.text if not any(used.get(m, set()) - {f} for m, w in c.where.items() if f in w)}
for f in sorted(dead): print("nobody uses", f.relative_to(R), [m for m, w in c.where.items() if f in w])
for p in sorted((R / "tb").rglob("mutate.py")):
    for k, v in bugs.lists(p).items():
        for e in v:
            if len(e) > 2 and isinstance(e[2], (str, tuple)):
                f = bugs.place(p, e[1])
                if f in dead: print(f"{p.parent.relative_to(R)}: planted in a file that nobody uses: {e[1]}: {e[0]}")
