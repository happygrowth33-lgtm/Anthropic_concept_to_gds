"""One copy of the fixed weights in the package (operands and results of the matrix products cross between the dies and wait in HBM) against one copy on each die
(nothing of that crosses, but both dies read the weights, HBM holds them twice, and a die cuts its 48 tiles per half for its own tokens only)."""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, "$S/work_soc_models")
import perf3                                                            # perf2 with the weights read once per copy
sys.modules["perf2"] = perf3
from exchange import *
def two(fi, fo, fq, fv):
    inner = passing(fi, fo, fq, fv)
    def c(*a, **k):
        x = inner(*a, **k)
        return x
    return c
own = lambda f: (lambda tok: f(math.ceil(tok / 2)))
def factor2(port, line):                                                # as loads3.factor for the 96 tiles of one die and its own tokens
    memo = {}
    def f(m, o, tok):
        k = max(1, 96 // math.ceil(tok / 2 / 128))
        key = (m["file"], repr(o), k)
        if key not in memo:
            i, r = cyc(m, o, k, port, line, halves=2)
            memo[key] = r / i if i else 1.0
        return memo[key]
    return f
D2 = {**D, "copies": 2, "fill": own(cut), "mat": factor2(64, 64)}
ctxs = (8000, 32000, 114400, 294000)
g = lambda a, b: 100 * math.exp(sum(math.log(a[k]["tok_s"] / b[k]["tok_s"]) for k in b) / len(b)) - 100
show = ("deepseek-v4.1-flash", "minimax-m4", "deepseek-v4-pro", "deepseek-v3.2", "glm-5.4", "glm-5.3-flash", "deepseek-v4-flash")
if __name__ == "__main__":
    def all_of(cost, hw):
        mf.cost = cost
        return {c: {m["file"]: run(m, c, hw) for m in models if c <= m["model"]["context"]} for c in ctxs}
    ref = all_of(passing(0, 0, 0, 0), D)
    cases = {"1 copy, crossing + queries wait in HBM": (passing(2, 1, 2, 0), D), "1 copy, everything through HBM": (passing(4, 2, 2, 2), D),
             "1 per die, queries wait in HBM": (two(0, 0, 2, 0), D2), "1 per die, queries + results": (two(0, 2, 2, 2), D2), "1 per die, queries + operands": (two(2, 0, 2, 0), D2), "1 per die, everything through HBM": (two(2, 2, 2, 2), D2)}
    res = {k: all_of(*v) for k, v in cases.items()}
    print("tokens/s against one copy without any detour, geometric mean at 8K, 32K, 114K, 294K; use of the flash at 8K / 114K of", ", ".join(show))
    for k, r in res.items():
        print(f"{k:45s}", " ".join(f"{g(r[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{r[8000][x]['util']:.2f}/{r[114400][x]['util']:.2f}" for x in show))
    for a, b in (("1 copy, crossing + queries wait in HBM", "1 per die, queries wait in HBM"), ("1 copy, everything through HBM", "1 per die, everything through HBM")):
        best = {c: {k: max(res[a][c][k], res[b][c][k], key=lambda r: r["tok_s"]) for k in res[a][c]} for c in ctxs}
        print("better of the two", a.split(",")[1].strip().ljust(28), " ".join(f"{g(best[c], ref[c]):+6.1f}" for c in ctxs), "| one per die wins for", [sum(res[b][c][k]["tok_s"] > res[a][c][k]["tok_s"] for k in best[c]) for c in ctxs], "of", [len(best[c]) for c in ctxs])
        for c in (8000, 114400, 294000):
            d = sorted(((res[b][c][k]["tok_s"] / res[a][c][k]["tok_s"] - 1) * 100, k) for k in res[a][c])
            print("   one per die against one,", c, ":", ", ".join(f"{k} {x:+.0f}%" for x, k in d[:8]), "...", ", ".join(f"{k} {x:+.0f}%" for x, k in d[-4:]))
