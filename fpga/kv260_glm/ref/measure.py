#!/usr/bin/env python3
"""What every difference between our circuits and the original costs, at the true sizes, with SYNTHETIC weights (see synthetic.py).

  python3 measure.py             about an hour on a busy machine; writes measure.json and prints the tables of README.md
  python3 measure.py --quick     small matrices, one case; prints only

Each line changes ONE thing in the float64 original and compares with the original. "ours" are the bit-exact circuits."""
import json
import sys
from pathlib import Path

import glm_moe_ref as G
import numpy as np
import synthetic as Y

VEC, LIMIT = G.VEC, G.LIMIT
silu = lambda g: g / (1 + np.exp(-g))


def expert(x, w, on=(), p=G.points(0, 0, 2)):
    """one expert in float64 with the steps `on` done as our circuits do them"""
    g, u = x @ w[0].T, x @ w[1].T
    if "no limit" not in on: g, u = np.minimum(g, LIMIT), np.clip(u, -LIMIT, LIMIT)
    if "sums" in on:
        g, u = VEC.from_float(g), VEC.from_float(u)
        a = VEC.value(VEC.silu(g)) * VEC.value(u)
    else: a = silu(g) * u
    if "a4" in on: a = G.fp4_values(*G.to_fp4(a, p.o, cut=True), 2.0**-p.o)
    y = a @ w[2].T
    return Y.bf16(y) if "down" in on else y


def torch_like(x, w):
    """one expert of the original in BF16, as the model runs: every intermediate result rounded to BF16. case() adds the weights and the sum"""
    w = [Y.bf16(m) for m in w]
    g, u = Y.bf16(x @ w[0].T), Y.bf16(x @ w[1].T)
    return Y.bf16(Y.bf16(Y.bf16(silu(np.minimum(g, LIMIT))) * np.clip(u, -LIMIT, LIMIT)) @ w[2].T)


def add_bf16(total, part, weight):
    """m:138-139: weights are FP32 numbers, the product is rounded to BF16 and so is every new sum"""
    return Y.bf16(total + Y.bf16(part * np.float32(weight)))


LINES = {"w4": "weights in 4 bits, a scale per 16", "x4": "input x in 4 bits, a scale per 16", "sums": "gate and up rounded to BF16, SiLU from our table",
         "a4": "SiLU(gate) x up in 4 bits", "down": "down results, gate words and the sum in BF16/FP32", "w4 x4 a4": "the three 4-bit steps together, rest exact",
         "no limit": "no limit at +-10", "no 2.5": "gates without the factor 2.5", "no shared": "no shared expert",
         "ours limit": "OURS with a limit, 2.5 in the gate words", "ours today": "OURS today (no limit), 2.5 in the gate words",
         "nvfp4": "published NVFP4 weights (exact values)", "nvfp4 refit": "the same, global scale moved into our scales", "bf16": "the original itself, computed in BF16 (sum too)"}


def case(rms, tokens=8, width=4096, inner=2048, chosen=8, outliers=0, seed=1):
    r = np.random.default_rng([20270102, seed])
    x = Y.inputs(r, tokens, width, outliers)
    score = -np.sort(-1 / (1 + np.exp(-r.normal(size=(tokens, 288)) * 1.5)), 1)[:, :chosen]     # the best of 288 random logits
    weight = score / score.sum(1, keepdims=True) * G.FACTOR
    pick = np.stack([r.permutation(chosen) for _ in range(tokens)])                            # which of the chosen experts stands in which slot
    gate = G.gate_words(weight)
    xq = G.to_fp4(x)
    x4 = G.fp4_values(*xq)
    y = {k: np.zeros_like(x) for k in ("original", *LINES)}
    down = {k: np.zeros((tokens, chosen, width), np.int64) for k in ("today", "limit", "down")}
    shifts, seen = (G.shift_for(40 * rms / np.sqrt(width)), G.shift_for(40 / np.sqrt(inner))), {}  # one setting for all, 40 x the usual size of a weight
    p = None
    draw = lambda: [G.fp8_values(*Y.to_fp8(Y.weights(r, *s))) for s in ((inner, width, rms), (inner, width, rms), (width, inner, 1.0))]
    for e in range(chosen):
        w = draw()
        top = max(np.abs(m).max() / 2688 * 2.0**s for m, s in zip(w, (shifts[0], shifts[0], shifts[1])))
        assert top <= 1, "a weight is too large for the binary points"
        q = [G.to_fp4(m, s) for m, s in zip(w, (shifts[0], shifts[0], shifts[1]))]
        if p is None: p = G.points(*shifts, G.exp_o_for(G.largest_product(xq, np.zeros((tokens, 1), int), lambda _: q, shifts[0]), shifts[1]))   # from the first expert alone
        w4 = [G.fp4_values(*m, 2.0**-s) for m, s in zip(q, (shifts[0], shifts[0], shifts[1]))]
        g = [Y.nvfp4_global(w[0], w[1])] * 2 + [Y.nvfp4_global(w[2])]
        nv = [Y.to_nvfp4(m, k) for m, k in zip(w, g)]
        exact = [G.fp4_values(G.nvfp4_codes(a), b, 1 / k) for (a, b), k in zip(nv, g)]
        moved = [G.fp4_values(G.nvfp4_codes(a), G.refit(b, 2.0**shifts[0] / k), 2.0**-shifts[0]) for (a, b), k in zip(nv[:2], g)] + [exact[2]]
        t, slot = np.nonzero(pick == e)
        f = weight[t, slot, None]
        one = {"original": expert(x, w), "w4": expert(x, w4), "x4": expert(x4, w), "sums": expert(x, w, ("sums",)), "a4": expert(x, w, ("a4",), p),
               "w4 x4 a4": expert(x4, w4, ("a4",), p), "no limit": expert(x, w, ("no limit",)), "nvfp4": expert(x, exact), "nvfp4 refit": expert(x, moved)}
        one["no 2.5"], one["no shared"] = one["original"] / G.FACTOR, one["original"]
        for k, v in one.items(): y[k][t] += v[t] * f
        y["bf16"][t] = add_bf16(y["bf16"][t], torch_like(x, w)[t], f)
        down["down"][t, slot] = VEC.from_float(one["original"][t])
        for k, lim in (("today", None), ("limit", LIMIT)):              # every token for itself: gate 1.0, so the sum is the expert's own result
            s = G.ours(G.Fp4(xq.code[t], xq.scale[t]), np.full((len(t), 1), e), np.full((len(t), 1), 0x3F80), lambda _: q, p, lim, seen if lim is None else None)
            down[k][t, slot] = VEC.from_float(G.fp32(s))
    for k, name in (("today", "ours today"), ("limit", "ours limit"), ("down", "down")):
        y[name] = G.final(np.stack([G.ENG.reduce(gate[i], down[k][i]) for i in range(tokens)]))
    shared = expert(x, draw())
    want, res = y.pop("original"), {}
    for k, v in y.items():
        s = 0 if k == "no shared" else shared
        res[k] = dict(routed=G.error(v, want), block=G.error(v + s, want + shared))
    res["exp_o"] = p.o
    res["limit acts"] = {k: seen[k] / seen["numbers"] for k in ("gate", "up")}
    res["ours limit against the three 4-bit steps"] = dict(routed=G.error(y["ours limit"], y["w4 x4 a4"]))
    return res


def routing(tokens=512, width=4096, count=288, seed=2):
    """router and norm of our circuits against the original, on the same collapsed stream"""
    r = np.random.default_rng([20270102, seed])
    c, gain = Y.bf16(r.normal(size=(tokens, width)) * np.exp(0.5 * r.normal(size=width)) * 0.3), np.exp(0.3 * r.normal(size=width))
    w, bias = Y.weights(r, count, width, 1.5), 0.02 * r.normal(size=count)
    x = G.rms_norm(c, gain)
    pick, weight, _ = G.router(x, w, bias)
    e4, x4 = G.our_norm(c, gain)
    p2, g2 = G.our_router(e4, w, bias)
    full = lambda p, v: np.put_along_axis(z := np.zeros((tokens, count)), p, v, 1) or z
    a, b = full(pick, weight), full(p2, VEC.value(g2) * G.FACTOR)
    same = ((a > 0) == (b > 0)).all(1)
    return {"x of our norm unit, E4M3": G.error(VEC.e4m3_value(e4), x), "x of our norm unit, FP4": G.error(G.fp4_values(*x4), x),
            "tokens with the same 8 experts": float(same.mean()), "choices that differ": float(((a > 0) & (b == 0)).sum() / (8 * tokens)),
            "weights, tokens with the same choice": G.error(b[same], a[same]), "weights, all tokens": G.error(b, a)}


def main():
    if "--quick" in sys.argv: res = {"rms 3, small": case(3.0, 4, 256, 128), "router": routing(64, 512)}
    else:
        res = {}
        for name, rms, out in (("rms 0.05", 0.05, 0), ("rms 1", 1, 0), ("rms 2", 2, 0), ("rms 3", 3, 0), ("rms 5", 5, 0), ("rms 3, 4 large channels", 3, 4)):
            res[name] = case(rms, outliers=out); print(name, json.dumps(res[name]), flush=True)
        res["router"] = routing()
        Path(__file__).with_name("measure.json").write_text(json.dumps(res, indent=1) + "\n")
    cases = [k for k in res if k != "router"]
    for part in ("routed", "block"):
        print(f"\n| {part} | " + " | ".join(cases) + " |\n|---|" + "---|" * len(cases))
        for k, text in LINES.items():
            if (part, k) != ("routed", "no shared"): print(f"| {text} | " + " | ".join(f"{100 * res[c][k][part]:.3g} %" for c in cases) + " |")
    print("| gate sums above 10 / up sums beyond +-10 | " + " | ".join(" / ".join(f"{100 * res[c]['limit acts'][k]:.2g} %" for k in ("gate", "up")) for c in cases) + " |")
    print("\n" + "\n".join(f"| {k} | {v:.4g} |" for k, v in res["router"].items()))


if __name__ == "__main__":
    main()
