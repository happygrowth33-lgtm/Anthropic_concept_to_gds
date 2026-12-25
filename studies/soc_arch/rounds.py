"""Whole rounds: attention and index jobs run in rounds over the 48 tiles of a half, and a half holds a quarter of the requests. What does the rounding cost?
Attention: C chains (1, 2, 4) per tile, a chain follows one list with 128/C rows = Tc tokens x Hg query heads. The tokens of a request that do not fit into a chain go to further chains of the same list.
The 48 tiles are cut into S equal sets of M tiles (rectangles of the 8 x 6 array); a set holds Ls = M C / Tg lists.
Index: a set of M tiles shares the keys of one request, each tile takes a part of them for all tokens (then the lists are merged)."""
from scratch import *
MS = (1, 2, 3, 4, 6, 8, 12, 16, 24, 48)
def attend_rounds(t, q, Rh, free=False):
    G, Hg = t["kv"], math.ceil(t["heads"] / t["kv"])
    best = None
    for C in (1, 2, 4):
        Tc = 128 // C // Hg
        if not Tc:
            continue
        Tg = math.ceil(q / Tc)
        for M in MS:
            Ls = M * C // Tg
            if Ls and (M * C) % Tg == 0 or Ls == 1:
                r = Rh * G / (48 // M * Ls)
                r = r if free else math.ceil(r)
                if best is None or r < best[0] - 1e-9:
                    best = r, C, M, Tg, Ls
    return best
def scan_rounds(Rh, free=False):
    if free:
        return Rh / 48, 1
    return min((math.ceil(Rh / (48 // M)) / M, M) for M in MS)          # time in units of one tile that scans everything
def rounded(mib=16, waves=4, far=True, on=True):
    inner = with_ram(mib, waves, far)
    memo = {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        inner.n = c.n
        x = inner(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        if op["experts"] and m.get("moe"):
            x["read"] -= 2 * m["moe"]["input"] * q                      # the activations go straight to the engines
        if on:
            Rh = math.ceil(c.n / 4)
            a = 0.0
            for t in op["attend"]:
                n = mf.entries(t["cand"], ctx)
                rounds = attend_rounds(t, q, Rh)[0]
                rows = c.n / 4 * t["heads"] * q
                a += t["heads"] * (t["key"] + t["value"]) * n * rounds * 48 * 128 / rows
            if op["attend"]:
                x["attend_time"] = a
            if op["scan"]:
                f = scan_rounds(Rh)[0] * 48 / (c.n / 4)
                x["scan_fp4"] *= f
                x["scan_fp8"] *= f
        return x
    c.n = 128
    return c
def best_run(m, ctx, hw=D, on=True, **k):
    c = rounded(on=on, **k)
    mf.cost = c
    c.n = 1
    top = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))
    best = None
    for n in ([top] if not on else sorted({n for n in range(max(1, top // 2), top + 1) if n % 4 == 0 or n == top})):
        c.n = n
        old, mf.STEPS["mix"] = mf.STEPS["mix"], MIX * .5
        r = perf.plan(m, n, ctx, hw)
        mf.STEPS["mix"] = MIX
        if best is None or r["tok_s"] > best["tok_s"]:
            best = r
    return best
if __name__ == "__main__":
    mf.cost = passing(0, 0, 0, 0)
    ref = {c: {m["file"]: run(m, c, D) for m in models if c <= m["model"]["context"]} for c in ctxs}
    fluid = {c: {m["file"]: best_run(m, c, on=False) for m in models if c <= m["model"]["context"]} for c in ctxs}
    whole = {c: {m["file"]: best_run(m, c) for m in models if c <= m["model"]["context"]} for c in ctxs}
    print("16 MiB per die, 236 GB/s between the dies: fluid", " ".join(f"{g(fluid[c], ref[c]):+6.1f}" for c in ctxs), "| whole rounds, best number of requests", " ".join(f"{g(whole[c], ref[c]):+6.1f}" for c in ctxs))
    for c in ctxs:
        d = sorted((whole[c][k]["tok_s"] / fluid[c][k]["tok_s"], k) for k in whole[c])
        print(c, ", ".join(f"{k} {100 * a - 100:+.0f} % ({fluid[c][k]['requests']}->{whole[c][k]['requests']}, use {fluid[c][k]['util']:.2f}->{whole[c][k]['util']:.2f})" for a, k in d[:12]))
    for k in show:
        print(k, [(c, whole[c][k]["requests"], round(whole[c][k]["util"], 2)) for c in ctxs if k in whole[c]])
