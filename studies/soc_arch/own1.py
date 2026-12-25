"""Models for which the fixed weights once per die are faster than once per package, with the final data flow.   python own1.py"""
from final2 import *
def all_of(cost, hw):
    mf.cost = cost
    return {c: {m["file"]: run(m, c, hw) for m in models if m["file"] in pick and c <= m["model"]["context"]} for c in ctxs}
pick = ("dots3-note", "deepseek-v4-flash", "glm-5.3-flash", "glm-4.7", "minimax-m4")
a = all_of(final(True), D); b = all_of(final(False), D2)
for k in pick:
    print(f"{k:20s}", "  ".join(f"{c}: {a[c][k]['tok_s']:.0f} -> {b[c][k]['tok_s']:.0f} ({100 * (b[c][k]['tok_s'] / a[c][k]['tok_s'] - 1):+.1f} %)" for c in ctxs if k in a[c]))
