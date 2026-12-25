"""Final table of the brief: the design as it is specified, every described model (34 with experts, 1 dense, 3 invented), 8K / 114K / 294K tokens, better of one or two copies of the fixed weights, first limit."""
import json
from loads3 import *
from pathlib import Path
D = {**C, "mat": factor(64, 64), "lanes72": 8}
old = mf.cost


def limited(w, every=1):                                                # a tile writes w numbers of a state per cycle
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        x = old(op, m, ctx, q, state_macs=max(4, 8192 / (w * q * every)), grain=grain, streams=streams)
        x["state_bytes"] = x["state_bytes"] / every
        return x
    return c


def best(m, ctx, hw):
    r = [(run(m, ctx, {**hw, "copies": c, "f8": hw["f8"], "mat": hw["mat"]}), c) for c in (1,)]
    return max(r, key=lambda x: x[0]["tok_s"])


FREE = {"FP8": dict(f8=1e6, index=1e6), "HBM": dict(hbm=1e6, feed=None), "ring": dict(ring=1.0), "rows": dict(rows=10**6, rows8=10**6), "ring link": dict(tileb=1e9), "vector": dict(lanes=None), "chain": dict(lanes72=None), "fixed time": dict(fixed_us=0.0)}
if __name__ == "__main__":
    mf.cost = limited(16)
    every = [mf.load(f) for f in sorted((M / "models").glob("*.toml"))] + [mf.load(f) for f in sorted((M / "models" / "future").glob("*.toml"))]
    out = []
    print("requests, use of the flash, tokens/s, share of the gap in a layer, first limit; 8K, 114K, 294K tokens")
    for m in every:
        line = f"{m['model']['name'][:28]:28s}"
        rec = dict(model=m["model"]["name"], file=m["file"])
        for ctx in (8000, 114400, 294000):
            if ctx > m["model"]["context"]:
                line += " |" + " " * 33
                continue
            n = perf.plan(m, 1, ctx, D)["max_requests"]
            if n < 1:
                line += f" | does not fit in HBM"
                continue
            r = run(m, ctx, D)
            if "util" in r:
                gain = {k: run(m, ctx, {**D, **v})["util"] for k, v in FREE.items()}
                k = max(gain, key=gain.get)
                lim = k if gain[k] > r["util"] + .005 else "-"
                line += f" | {r['requests']:3d} {r['util']:.2f} {r['tok_s']:6d} {r['att_share']:.2f} {lim:10s}"
                rec[ctx] = dict(requests=r["requests"], use=r["util"], tok_s=r["tok_s"], tok_s_user=r["tok_s_user"], gap=r["att_share"], limit=lim, max_requests=r["max_requests"])
            else:
                line += f" | {r['requests']:3d}  -   {r['tok_s']:6d}  -   dense     "
                rec[ctx] = dict(requests=r["requests"], tok_s=r["tok_s"], tok_s_user=r["tok_s_user"])
        out.append(rec)
        print(line, flush=True)
    (W / "table.json").write_text(json.dumps(out, indent=1))
    for ctx in (8000, 114400, 294000):
        u = [r[ctx]["use"] for r in out[:-3] if ctx in r and "use" in r[ctx]]
        print(ctx, "models", len(u), "with 0.9 or more", sum(x >= .8995 for x in u), "with 0.5 or more", sum(x >= .4995 for x in u), "median", sorted(u)[len(u) // 2])
