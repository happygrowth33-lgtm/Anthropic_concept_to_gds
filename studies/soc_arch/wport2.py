"""Limits that act inside a record, not only on average: writes into a port, words into the vector tiles over row 6."""
import runs_final as R, sys
from play import *
R.BASE.clear()
def run(**k):
    h = {**H, **k}
    return {f"{m['file']}@{c}": R.one(m, c, h, "x") for m in R.ALL for c in (8000, 114400) if c <= m["model"]["context"]}
no = run(wport=256.0, row6=8)
for name, k in (("ports 64 GB/s", dict(wport=64.0, row6=8)), ("row 6: 4 words per cycle", dict(wport=256.0, row6=4)), ("both", dict(wport=64.0, row6=4)), ("ports 64 GB/s, 6 words per cycle", dict(wport=64.0, row6=6))):
    r = run(**k)
    print(f"{name}, against no such limits:", " | ".join(f"{R.mean(r, no, c):+.2f} %" for c in (8000, 114400)))
    d = sorted((100 * r[x]["tok_s"] / no[x]["tok_s"] - 100, x) for x in r)
    print("   ", ", ".join(f"{x} {v:+.1f}" for v, x in d[:12]), flush=True)
