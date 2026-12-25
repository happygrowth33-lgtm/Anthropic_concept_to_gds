"""As rounds.py, but a list may be split: P tiles or chains take a part of its entries each. Every row then gives its result and the weight of its part; the vector tile adds the parts."""
import rounds as R
from rounds import *
def attend_parts(t, q, Rh, pmax=8):
    G, Hg = t["kv"], math.ceil(t["heads"] / t["kv"])
    best = None
    for C in (1, 2, 4):
        Tc = 128 // C // Hg
        if not Tc:
            continue
        Tg = math.ceil(q / Tc)
        for M in MS:
            for P in range(1, pmax + 1):
                Ls = M * C // (Tg * P)
                if not Ls or (Ls > 1 and M * C % (Tg * P)):
                    continue
                r = math.ceil(Rh * G / (48 // M * Ls)) / P
                if best is None or r < best[0] - 1e-9:
                    best = r, C, M, Tg, Ls, P
    return best
if __name__ == "__main__":
    mf.cost = passing(0, 0, 0, 0)
    ref = {c: {m["file"]: run(m, c, D) for m in models if c <= m["model"]["context"]} for c in ctxs}
    fluid = {c: {m["file"]: best_run(m, c, on=False) for m in models if c <= m["model"]["context"]} for c in ctxs}
    for pmax in (1, 2, 4, 8, 16):
        R.attend_rounds = lambda t, q, Rh, free=False: attend_parts(t, q, Rh, pmax)
        whole = {c: {m["file"]: best_run(m, c) for m in models if c <= m["model"]["context"]} for c in ctxs}
        d = sorted((whole[114400][k]["tok_s"] / fluid[114400][k]["tok_s"], k) for k in whole[114400])
        print(f"up to {pmax} parts", " ".join(f"{g(whole[c], ref[c]):+6.1f}" for c in ctxs), "| 114K:", ", ".join(f"{k} {100 * a - 100:+.0f} % ({whole[114400][k]['requests']}, use {fluid[114400][k]['util']:.2f}->{whole[114400][k]['util']:.2f})" for a, k in d[:8]), flush=True)
