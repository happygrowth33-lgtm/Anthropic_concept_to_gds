"""What the way between the two dies costs each model in the final data flow (one copy of the fixed weights per package).   python link1.py"""
from final2 import *
def all_of(cost, hw):
    mf.cost = cost
    return {c: {m["file"]: run(m, c, hw) for m in models if c <= m["model"]["context"]} for c in ctxs}
a = all_of(final(True, far=False), D); b = all_of(final(True), D)
for c in ctxs:
    d = sorted((100 * (b[c][k]["tok_s"] / a[c][k]["tok_s"] - 1), k) for k in a[c])
    print(f"{c:7d} mean {g(b[c], a[c]):+.1f} % |", ", ".join(f"{k} {x:+.1f} %" for x, k in d[:6]))
