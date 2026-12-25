"""Does loading the operands slow the matrix products? A tile takes W bytes of operands per cycle and has two banks: a product needs max(load, compute) if products follow each other without pause.
A set of k tiles shares the outputs for 128 tokens. Compute: inputs / 64 cycles per output; load: 128 rows x inputs / W cycles, once for all products of the same numbers.
Products with groups (one matrix per head): a tile loads only the heads it computes."""
from shape import *
C = {**A, "fill": cut}
X = ("q", "q_a", "k", "v", "kv", "beta", "f_a", "index_k", "index_q", "router", "g", "gate", "comp")            # take the residual stream after the first norm
def products(m, o):
    """[(inputs a tile must load if it takes part, 64 inputs x outputs)] for one layer, without the shared experts"""
    share, out = {}, []
    for t in o["matrix"]:
        if t["beside"]:
            continue
        i, n, g = t["i"], t["n"], t["g"]
        for _ in range(int(t["x"])):
            if g > 1:
                out.append((i, i // g, t["o"], g))
            elif i == m["model"]["hidden"] and n in X:
                s = share.setdefault("x" if n != "router" else "r", [i, i, 0, 1])
                s[2] += t["o"]
            else:
                out.append((i, i, t["o"], 1))
    return out + [tuple(s) for s in share.values()]
def cycles(m, o, k, W, split):
    """cycles of one set of k tiles for 128 tokens: ideal, real"""
    ideal = real = 0.0
    for i, per, outs, g in products(m, o):
        comp = per / 64 * outs / k
        load = 128 * (i if g == 1 else per * max(1, g / k)) / W
        if split and load > comp:                                       # the product takes only as many tiles as its load hides behind; other token sets or products use the rest
            real += comp * 1.0
        else:
            real += max(load, comp)
        ideal += comp
    return ideal, real
if __name__ == "__main__":
    rows = []
    for m in models:
        ops, sch, q = mf.expand(m), mf.runs(m), 1 + m["draft"]["tokens"]
        n = max(1, min(128, perf.plan(m, 1, min(114400, m["model"]["context"]), C)["max_requests"]))
        r = perf.plan(m, n, min(114400, m["model"]["context"]), C)
        k = 192 // math.ceil(n * q / 128)
        tot = {}
        for W in (64, 128, 256):
            a = b = 0
            for x in sch:
                i, j = cycles(m, ops[x], k, W, False)
                a, b = a + i, b + j
            tot[W] = b / a if a else 1
        att = sum(perf.mf.cost(ops[x], m, 114400, q, streams=4)["attend_time"] + ops[x].get("s", 0) for x in sch)
        mat = sum(mf.cost(ops[x], m, 114400, q)["matrix"] for x in sch)
        rows.append((tot[64], tot[128], tot[256], m["file"], n * q, k, mat / (mat + att), a / len(sch) / 1e3, r["att_share"] * r["layer_us"], r["util"]))
    print("model, tokens, tiles per 128 tokens | time of the matrix products against ideal with 64, 128, 256 bytes per cycle | their share of the FP8 work, us per layer, gap us, use")
    for x in sorted(rows, reverse=True):
        print(f"{x[3]:22s} {x[4]:5d} {x[5]:4d} | {x[0]:5.2f} {x[1]:5.2f} {x[2]:5.2f} | {x[6]:.2f} {x[7]:6.1f} {x[8]:6.1f} {x[9]:.2f}")
