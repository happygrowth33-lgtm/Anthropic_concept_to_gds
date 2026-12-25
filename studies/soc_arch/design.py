"""The design of the brief in the performance model, with whole rounds.
Attention and index jobs: the 48 tiles of a half are cut into rectangles of gx x gy tiles; a rectangle (or a part of a tile) takes one slot n; list = n div P, part = n mod P.
A half holds a quarter of the requests; the number of requests may be a little lower than what HBM holds if whole rounds are faster then."""
from scratch import *
SIZES = sorted({a * b for a in (1, 2, 4, 8) for b in (1, 2, 3, 6)})
def attend_slots(t, q, Rh, pmax=16):
    G, Hg = t["kv"], math.ceil(t["heads"] / t["kv"])
    best = None
    for C in (1, 2, 4):
        Tc = 128 // C // Hg                                             # tokens of a chain
        if not Tc:
            continue
        Tg = math.ceil(q / Tc)                                          # chains that share a list
        N = 48 * (C // Tg) if Tg <= C else 48 // next(s for s in SIZES if s * C >= Tg)
        for P in range(1, pmax + 1):
            r = math.ceil(Rh * G * P / N) / P
            if best is None or r < best[0] - 1e-9:
                best = r, C, Tg, N, P
    return best
def scan_slots(t, q, Rh, pmax=16):
    T = max(1, min(q, 512 // (t["heads"] * math.ceil(t["dim"] / 64))))
    Tg = math.ceil(q / T)
    return min((math.ceil(Rh * Tg * P / 48) / P, P, Tg) for P in range(1, pmax + 1))
def design(mib=16, waves=4, far=True, whole=True):
    inner, memo = with_ram(mib, waves, far), {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        inner.n = c.n
        x = inner(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        if op["experts"] and m.get("moe"):
            x["read"] -= 2 * m["moe"]["input"] * q                      # the activations go straight to the engines
        if not whole:
            return x
        Rh, a = math.ceil(c.n / 4), 0.0
        for t in op["attend"]:
            k = (t["heads"], t["kv"], q, Rh)
            if k not in memo:
                memo[k] = attend_slots(t, q, Rh)[0]
            a += (t["key"] * math.ceil(t["value"] / 512) + t["value"]) * mf.entries(t["cand"], ctx) * memo[k] * 48 * 128 / (c.n / 4 * q)
        if op["attend"]:
            x["attend_time"] = a
        for t in op["scan"]:
            k = ("s", t["heads"], t["dim"], q, Rh)
            if k not in memo:
                r, _, Tg = scan_slots(t, q, Rh)
                memo[k] = r * 48 / (c.n / 4 * Tg)                       # a slot holds 1 / Tg of the tokens
            x["scan_fp4"] *= memo[k]
            x["scan_fp8"] *= memo[k]
        return x
    c.n = 128
    return c
def best_run(m, ctx, hw=D, **k):
    c = design(**k)
    mf.cost = c
    old, mf.STEPS["mix"] = mf.STEPS["mix"], MIX * .5
    c.n = 1
    top = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))
    ns = {top} | {n for n in range(max(1, int(top * .8)), top + 1) if n % (8 if top > 64 else 4) == 0}
    best = None
    for n in sorted(ns):
        c.n = n
        r = perf.plan(m, n, ctx, hw)
        if best is None or r["tok_s"] > best["tok_s"]:
            best = r
    mf.STEPS["mix"] = MIX
    return best
if __name__ == "__main__":
    import json
    FREE = {"FP8": dict(f8=1e6, index=1e6), "HBM": dict(hbm=1e6, feed=None), "ring": dict(ring=1.0), "rows": dict(rows=10**6, rows8=10**6), "ring link": dict(tileb=1e9), "vector": dict(lanes=None), "chain": dict(lanes72=None), "fixed time": dict(fixed_us=0.0)}
    every = [mf.load(f) for f in sorted((M / "models").glob("*.toml"))] + [mf.load(f) for f in sorted((M / "models" / "future").glob("*.toml"))]
    out = []
    print("requests, use of the flash, tokens/s, share of the gap in a layer, first limit; 8K, 114K, 294K tokens")
    for m in every:
        line, rec = f"{m['model']['name'][:28]:28s}", dict(model=m["model"]["name"], file=m["file"])
        for ctx in (8000, 114400, 294000):
            if ctx > m["model"]["context"]:
                line += " |" + " " * 33
                continue
            r = best_run(m, ctx)
            if "util" in r:
                gain = {}
                for k, v in FREE.items():
                    c = design()
                    mf.cost = c
                    c.n = r["requests"]
                    mf.STEPS["mix"] = MIX * .5
                    gain[k] = perf.plan(m, r["requests"], ctx, {**D, **v})["util"]
                    mf.STEPS["mix"] = MIX
                c = design(far=False)
                mf.cost, c.n = c, r["requests"]
                gain["other die"] = perf.plan(m, r["requests"], ctx, D)["util"]
                k = max(gain, key=gain.get)
                lim = k if gain[k] > r["util"] + .005 else "-"
                line += f" | {r['requests']:3d} {r['util']:.2f} {r['tok_s']:6d} {r['att_share']:.2f} {lim:10s}"
                rec[ctx] = dict(requests=r["requests"], use=r["util"], tok_s=r["tok_s"], tok_s_user=r["tok_s_user"], gap=r["att_share"], limit=lim, max_requests=r["max_requests"])
            else:
                line += f" | {r['requests']:3d}  -   {r['tok_s']:6d}  -   dense     "
                rec[ctx] = dict(requests=r["requests"], tok_s=r["tok_s"], tok_s_user=r["tok_s_user"])
        out.append(rec)
        print(line, flush=True)
    (W / "table3.json").write_text(json.dumps(out, indent=1))
    for ctx in (8000, 114400, 294000):
        u = [r[ctx]["use"] for r in out[:-3] if ctx in r and "use" in r[ctx]]
        print(ctx, "models", len(u), "with 0.9 or more", sum(x >= .8995 for x in u), "with 0.5 or more", sum(x >= .4995 for x in u), "median", sorted(u)[len(u) // 2])
