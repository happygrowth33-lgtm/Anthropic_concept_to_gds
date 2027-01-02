#!/usr/bin/env python3
"""The binary point exp_o and the two checks of single experts, with SYNTHETIC weights of other kinds and sizes (2,048 x 1,024, 6 tokens, 8 experts).

  python3 measure_exp_o.py [case ..]     cases 1 to 11, all of them about 15 minutes on a busy machine; prints only

Per case: error of our circuits (with the limit) and of the formats alone, distance between the two, factors of the experts; with exp_o = 2 and with the chosen one.
Then two misread experts: gate and up of expert 3 exchanged, and its down matrix taken from expert 4."""
import sys

import glm_moe_ref as G
import numpy as np
import synthetic as Y

T, D, H, K = 6, 2048, 1024, 8
CASES = {1: (3, 8, 0, .25), 2: (1, 8, 0, .25), 3: (.3, 8, 0, .25), 4: (.1, 8, 0, .25), 5: (.05, 8, 0, .25), 6: (.03, 8, 0, .25), 7: (3, 3, 0, .25), 8: (3, 3, 4, .25),
         9: (1, 3, 20, 1.), 10: (10, 8, 0, .25), 11: (.005, 8, 0, .25)}     # size of the sums, degrees of freedom of the weights, large channels, spread of the rows


def case(seed, rms, df, large, spread):
    r = np.random.Generator(np.random.MT19937(seed))
    x = Y.inputs(r, T, D, large)

    def draw(o, i, size):
        w = r.standard_t(df, (o, i)) * np.exp(spread * r.normal(size=(o, 1)))
        return w * size / np.sqrt((w * w).mean() * i)
    w = [[draw(H, D, rms), draw(H, D, rms), draw(D, H, 1.)] for _ in range(K)]
    sg, sd = (G.shift_for(max(np.abs(m).max() for v in w for m in part(v))) for part in (lambda v: v[:2], lambda v: v[2:]))
    q, xq = [[G.to_fp4(m, (sg, sg, sd)[j]) for j, m in enumerate(v)] for v in w], G.to_fp4(x)
    pick, weight = np.stack([r.permutation(K) for _ in range(T)]), r.dirichlet(np.full(K, 8.), T) * 2.5
    if seed % 2: weight = r.dirichlet(np.full(K, 1.), T) * 2.5              # very unequal weights
    want, top = G.experts(x, pick, weight, lambda e: w[e]), G.largest_product(xq, pick, lambda e: q[e], sg)
    print(f"{seed}: sums of size {rms}, t{df}, {large} large channels, rows {spread}, largest product {top:.3g}")
    for o in (2, G.exp_o_for(top, sd)):
        p = G.points(sg, sd, o)
        parts = G.formats_alone(x, pick, weight, lambda e: q[e], p)
        alone, ours = parts.sum(1), G.final(G.ours(xq, pick, G.gate_words(weight), lambda e: q[e], p, G.LIMIT))
        f = G.expert_factors(pick, parts, want)[1]
        print(f"   exp_o {o:2d}: ours {G.error(ours, want):.1%}, formats alone {G.error(alone, want):.1%}, between them {G.error(ours, alone):.2%}, factors {f.min():.3f} to {f.max():.3f}")
    for name, bad in (("gate and up exchanged", [q[3][1], q[3][0], q[3][2]]), ("down of another expert", [*q[3][:2], q[4][2]])):
        parts = G.formats_alone(x, pick, weight, lambda e: bad if e == 3 else q[e], p)
        print(f"   {name} in one expert: formats alone {G.error(parts.sum(1), want):.0%}, its factor {G.expert_factors(pick, parts, want)[1][3]:.2f}", flush=True)


if __name__ == "__main__":
    for k in [int(a) for a in sys.argv[1:]] or CASES: case(k, *CASES[k])
