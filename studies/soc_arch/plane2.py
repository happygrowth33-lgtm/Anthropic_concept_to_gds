"""Load of the second plane (64 bytes per cycle and link) and of the way to the other die, for every model.
The attention tiles of the package compute the outputs of a matrix product once (one copy of the fixed weights per package, a quarter in each half) for all tokens.
A set of tiles holds the same 128 tokens: all their operands run down one line of the mesh, their results come back to the vector tile. Operands FP8, results BF16."""
from shape import *
C = {**A, "fill": cut}
def flows(m, o):
    beside = [t for t in o["matrix"] if t["beside"]]
    main = [t for t in o["matrix"] if not t["beside"]]
    seen, I = set(), 0
    for t in main:                                                      # matrices that take the same numbers share one load: q, k, v, latents of the residual stream
        k = (t["i"], t["n"].split("_")[0] in ("q", "k", "v", "kv", "index", "f", "beta") and t["i"] == m["model"]["hidden"])
        if k[1] and k in seen:
            continue
        seen.add(k)
        I += t["i"] * t["x"]
    O = sum(t["o"] * t["x"] for t in main)
    qs = sum(t["heads"] * t["key"] for t in o["attend"]) + sum(t["heads"] * (2 * t["key"] + t["value"]) for t in o["state"]) + sum(t["heads"] * t["dim"] for t in o["scan"])
    vs = 2 * sum(t["heads"] * t["value"] for t in o["attend"]) + 2 * sum(t["heads"] * t["value"] for t in o["state"])
    return I, 2 * O, qs, vs, sum(t["i"] for t in beside), 2 * sum(t["o"] for t in beside)
if __name__ == "__main__":
    out = []
    for m in models:
        ops, sch, q = mf.expand(m), mf.runs(m), 1 + m["draft"]["tokens"]
        for ctx in (8000, 114400):
            c = min(ctx, m["model"]["context"])
            n = max(1, min(128, perf.plan(m, 1, c, C)["max_requests"]))
            r = perf.plan(m, n, c, C)
            tok = n * q
            f = [flows(m, ops[k]) for k in sch]
            I, O, qs, vs, Ib, Ob = (sum(x[i] for x in f) / sum(ops[k]["experts"] for k in sch) for i in range(6))      # per layer with experts
            layer = r["layer_us"] / r["util"]
            gap = max(20.0, r["att_share"] * r["layer_us"])
            sets = math.ceil(tok / 128)
            per = min(tok, 128)
            # busiest link of a half: operands of the sets that share it. With s sets on 8 columns, ceil(s/8) of them share a column
            down = per * math.ceil(sets / 8) * I / 64 / 1e3 + tok / 32 * qs / 64 / 1e3                                  # us: + the queries of the tokens of this half over 8 columns
            back = tok / 4 * O / 8 / 64 / 1e3 + tok / 32 * vs / 64 / 1e3                                                # us: a quarter of the outputs of all tokens from this half, over 8 columns
            die = tok / 2 * (I + O / 2) / 1e9                           # GB per layer and direction to the other die: operands of its tokens for our tiles, our half of their results
            act = tok * (1 if m["moe"]["act"] == "fp4" else 2) * m["moe"]["input"] / 16 * 9 / 2 / 1e9                    # activations of our tokens for its stacks
            res = tok / 2 * m["moe"]["input"] * 2 * min(2, m["moe"]["choices"]) / 1e9                                    # sums of its two stacks for our tokens, BF16
            out.append((down / gap, back / gap, (die + act) / (gap * 1e-6), res / (layer * 1e-6), m["file"], ctx, tok, gap, layer, I, O, qs, vs))
    print("model, context, tokens, gap us, layer us | numbers per token in, bytes out, queries, results | share of the gap: operands, results | GB/s to the other die in the gap, sums over the layer")
    for x in sorted(out, key=lambda x: -max(x[0], x[1]))[:16]:
        print(f"{x[4]:22s} {x[5]:6d} {x[6]:5d} {x[7]:6.0f} {x[8]:6.0f} | {x[9]:7.0f} {x[10]:7.0f} {x[11]:7.0f} {x[12]:7.0f} | {x[0]:.2f} {x[1]:.2f} | {x[2]:5.0f} {x[3]:4.0f}")
    print("busiest way to the other die")
    for x in sorted(out, key=lambda x: -x[2])[:8]:
        print(f"{x[4]:22s} {x[5]:6d} {x[6]:5d} {x[7]:6.0f} {x[8]:6.0f} | {x[9]:7.0f} {x[10]:7.0f} {x[11]:7.0f} {x[12]:7.0f} | {x[0]:.2f} {x[1]:.2f} | {x[2]:5.0f} {x[3]:4.0f}")
    for x in out:
        if x[4] in ("minimax-m4", "deepseek-v4.1-flash"):
            print(f"{x[4]:22s} {x[5]:6d} {x[6]:5d} {x[7]:6.0f} {x[8]:6.0f} | {x[9]:7.0f} {x[10]:7.0f} {x[11]:7.0f} {x[12]:7.0f} | {x[0]:.2f} {x[1]:.2f} | {x[2]:5.0f} {x[3]:4.0f}")
