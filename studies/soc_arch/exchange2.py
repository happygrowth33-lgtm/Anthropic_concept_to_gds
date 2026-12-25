"""Which intermediate results may wait in HBM? One copy of the fixed weights in the package (operands and results cross between the dies) against two (nothing crosses). Best of both for every model."""
from exchange import *
opt = {                                                                 # (fI, fO, fq, fv, copies)
    "1 copy, only what crosses waits in HBM": (2, 1, 0, 0, 1),
    "1 copy, crossing + queries": (2, 1, 2, 0, 1),
    "1 copy, crossing + queries + own operands": (4, 1, 2, 0, 1),
    "1 copy, crossing + queries + own results": (2, 2, 2, 0, 1),
    "1 copy, crossing + queries + own results + attention results": (2, 2, 2, 2, 1),
    "1 copy, everything": (4, 2, 2, 2, 1),
    "2 copies, nothing": (0, 0, 0, 0, 2),
    "2 copies, queries": (0, 0, 2, 0, 2),
    "2 copies, queries + results": (0, 2, 2, 2, 2),
    "2 copies, everything": (2, 2, 2, 2, 2),
}
ctxs = (8000, 32000, 114400, 294000)
res = {}
for name, f in opt.items():
    mf.cost = passing(*f[:4])
    for ctx in ctxs:
        res[name, ctx] = {m["file"]: run(m, ctx, {**D, "copies": f[4]}) for m in models if ctx <= m["model"]["context"]}
mf.cost = passing(0, 0, 0, 0)
ref = {ctx: {m["file"]: run(m, ctx, D) for m in models if ctx <= m["model"]["context"]} for ctx in ctxs}
g = lambda a, b: 100 * math.exp(sum(math.log(a[k]["tok_s"] / b[k]["tok_s"]) for k in b) / len(b)) - 100
show = ("deepseek-v4.1-flash", "minimax-m4", "deepseek-v4-pro", "deepseek-v3.2", "glm-5.4", "glm-5.3-flash", "deepseek-v4-flash")
print("tokens/s against one copy without any detour, geometric mean at 8K, 32K, 114K, 294K; then the use of the flash at 8K / 114K of some models:", ", ".join(show))
for name in opt:
    print(f"{name:62s}", " ".join(f"{g(res[name, c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{res[name, 8000][k]['util']:.2f}/{res[name, 114400][k]['util']:.2f}" for k in show))
for a, b in (("1 copy, crossing + queries", "2 copies, queries"), ("1 copy, everything", "2 copies, everything"), ("1 copy, crossing + queries + own results + attention results", "2 copies, queries + results")):
    best = {c: {k: max(res[a, c][k], res[b, c][k], key=lambda r: r["tok_s"]) for k in res[a, c]} for c in ctxs}
    print(f"better of '{a}' and '{b}'"[:120].ljust(120), " ".join(f"{g(best[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{best[8000][k]['util']:.2f}/{best[114400][k]['util']:.2f}" for k in show),
          "| two copies win for", [sum(res[b, c][k]["tok_s"] > res[a, c][k]["tok_s"] for k in best[c]) for c in ctxs], "of", [len(best[c]) for c in ctxs])
