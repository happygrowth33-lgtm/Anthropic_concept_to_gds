"""What the width of the way from a node to its HBM controller costs: writes of the network into a port at 28.4 (264 wires), 56.9 (520 wires) and 256 GB/s (no limit)."""
import runs_final as R, json
from play import *
R.BASE.clear()
res = {}
for w in (256.0, 56.9, 42.7, 28.4):
    h = {**H, "wport": w}
    res[w] = {f"{m['file']}@{c}": R.one(m, c, h, "x") for m in R.ALL for c in (8000, 114400) if c <= m["model"]["context"]}
for w in (56.9, 42.7, 28.4):
    print(f"{w} GB/s against no limit:", " | ".join(f"{R.mean(res[w], res[256.0], c):+.2f} %" for c in (8000, 114400)))
    d = sorted((100 * res[w][k]["tok_s"] / res[256.0][k]["tok_s"] - 100, k) for k in res[w])
    print("   ", ", ".join(f"{k} {x:+.1f}" for x, k in d[:14]))
